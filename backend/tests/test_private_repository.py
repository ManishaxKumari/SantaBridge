from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

from app.repositories.private_repository import (
    AddressInUseError,
    DynamoDBPrivateRepository,
    PrivateRepositoryNotFoundError,
    PrivateRepositoryConflictError,
)


@pytest.fixture
def private_repository():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        core = resource.create_table(
            TableName="SantaBridgeCore",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        private = resource.create_table(
            TableName="SantaBridgePrivate",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        core.wait_until_exists()
        private.wait_until_exists()
        yield DynamoDBPrivateRepository(private, core), core, private


def address_fields(label="Home", city="Kolkata", default=True):
    return {
        "label": label,
        "recipient_name": "Asha Banerjee",
        "address_lines": ["10 Example Road"],
        "city": city,
        "state": "West Bengal",
        "postal_code": "700001",
        "country_code": "IN",
        "is_default": default,
    }


def test_profile_address_privacy_persist_after_repository_restart(private_repository):
    repo, core, table = private_repository
    repo.save_profile("sub-a", "Asha", "+919876543210")
    created = repo.create_address("sub-a", address_fields())
    assert created["version"] == 1
    repo.save_privacy("sub-a", "evt-a", 0, True, True, created["address_id"], 1)

    restarted = DynamoDBPrivateRepository(table, core)
    assert restarted.get_profile("sub-a")["onboarding_complete"] is True
    assert restarted.list_addresses("sub-a") == [created]
    assert restarted.get_privacy("sub-a", "evt-a")["share_phone"] is True
    assert restarted.get_profile("sub-b") is None
    assert restarted.list_addresses("sub-b") == []

    updated = restarted.update_address(
        "sub-a", created["address_id"], 1, address_fields(city="Delhi")
    )
    assert updated["version"] == 2
    privacy = restarted.get_privacy("sub-a", "evt-a")
    assert privacy["share_address"] is True
    assert privacy["consent_address_version"] == 1
    with pytest.raises(AddressInUseError):
        restarted.delete_address("sub-a", created["address_id"])
    # The repository keeps old consent but the service treats its stale address
    # version as disabled. Explicit revocation releases the address for deletion.
    restarted.save_privacy("sub-a", "evt-a", 1, False, False, None, None)
    assert restarted.delete_address("sub-a", created["address_id"]) is True


def test_concurrent_or_stale_profile_privacy_updates_are_rejected(private_repository):
    repo, _, _ = private_repository
    repo.save_profile("sub-a", "Asha", "+919876543210")
    address = repo.create_address("sub-a", address_fields())
    repo.save_privacy("sub-a", "evt-a", 0, True, True, address["address_id"], 1)
    with pytest.raises(PrivateRepositoryConflictError):
        repo.save_privacy("sub-a", "evt-a", 0, False, False, None, None)
    changed = repo.update_address("sub-a", address["address_id"], 1, address_fields(city="Pune"))
    assert changed["version"] == 2
    # Updating is allowed, but the old address-version consent is no longer effective.
    assert repo.get_privacy("sub-a", "evt-a")["consent_address_version"] == 1


def test_transactional_delivery_snapshot_requires_current_revealed_assignment(private_repository):
    repo, core, _ = private_repository
    repo.save_profile("recipient-sub", "Recipient", "+919876500000")
    address = repo.create_address("recipient-sub", address_fields())
    repo.save_privacy("recipient-sub", "evt-1", 0, False, True, address["address_id"], 1)

    now = datetime.now(timezone.utc)
    core.put_item(Item={
        "PK": "EVENT#evt-1", "SK": "META", "entity_type": "EVENT",
        "status": "revealed", "draw_version": 4,
    })
    core.put_item(Item={
        "PK": "EVENT#evt-1", "SK": "MEMBER#giver", "entity_type": "PARTICIPANT",
        "participant_id": "giver", "event_id": "evt-1", "user_id": "giver-sub",
        "display_name": "Giver", "status": "active", "joined_at": now.isoformat(),
    })
    core.put_item(Item={
        "PK": "EVENT#evt-1", "SK": "MEMBER#recipient", "entity_type": "PARTICIPANT",
        "participant_id": "recipient", "event_id": "evt-1", "user_id": "recipient-sub",
        "display_name": "Recipient", "status": "active", "joined_at": now.isoformat(),
    })
    core.put_item(Item={
        "PK": "PARTICIPANT#recipient", "SK": "MEMBERSHIP", "entity_type": "PARTICIPANT_LOOKUP",
        "event_id": "evt-1", "participant_id": "recipient", "user_id": "recipient-sub",
    })
    draw_sk = "DRAW#0000000004"
    core.put_item(Item={
        "PK": "EVENT#evt-1", "SK": draw_sk, "entity_type": "DRAW",
        "state": "revealed", "draw_version": 4, "participant_count": 2,
    })
    core.put_item(Item={
        "PK": "EVENT#evt-1", "SK": f"{draw_sk}#GIVER#giver", "entity_type": "ASSIGNMENT",
        "draw_version": 4, "giver_id": "giver", "recipient_id": "recipient",
    })

    result = repo.get_authorized_delivery_address(
        "evt-1", 4, "giver", "recipient", "recipient-sub",
        address["address_id"], 1,
    )
    assert result and result["city"] == "Kolkata"

    core.update_item(
        Key={"PK": "EVENT#evt-1", "SK": "META"},
        UpdateExpression="SET draw_version = :version",
        ExpressionAttributeValues={":version": 5},
    )
    assert repo.get_authorized_delivery_address(
        "evt-1", 4, "giver", "recipient", "recipient-sub",
        address["address_id"], 1,
    ) is None


def test_default_address_is_unique_and_address_owner_is_enforced(private_repository):
    repo, _, _ = private_repository
    repo.save_profile("sub-a", "Asha", "+919876543210")
    first = repo.create_address("sub-a", address_fields())
    second = repo.create_address("sub-a", address_fields("Work", "Delhi", True))
    addresses = repo.list_addresses("sub-a")
    assert [item["address_id"] for item in addresses if item["is_default"]] == [second["address_id"]]
    with pytest.raises(PrivateRepositoryNotFoundError):
        repo.update_address("sub-b", first["address_id"], 1, address_fields(city="Pune"))
