from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.api.dependencies import get_event_repository, get_invitation_repository, get_participant_repository
from app.core.config import get_settings
from app.main import app
from app.repositories.event_repository import (
    DynamoDBEventRepository,
)
from app.repositories.participant_repository import (
    DuplicateMembershipError,
    DynamoDBParticipantRepository,
    ParticipantRepositoryConflictError,
)
from app.repositories.invitation_repository import DynamoDBInvitationRepository
from app.repositories.rate_limit_repository import DynamoDBRateLimitRepository, RateLimitExceededError
from conftest import create_test_invitation
from scripts.backfill_user_event_indexes import backfill
from app.schemas.events import EventResponse
from app.schemas.participants import ParticipantResponse


@pytest.fixture
def dynamodb_repositories():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-east-1")
        table = resource.create_table(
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
        table.wait_until_exists()
        yield table


def make_event(event_id="evt_test"):
    now = datetime.now(timezone.utc)
    return EventResponse(
        event_id=event_id,
        name="Dynamo test event",
        organizer_id="organizer-1",
        budget={"amount": "35.50", "currency": "INR"},
        join_deadline=now + timedelta(days=2),
        wishlist_deadline=now + timedelta(days=4),
        created_at=now,
        active_participant_count=0,
    )


def make_participant(event_id="evt_test", participant_id="par_test", name="Alex"):
    return ParticipantResponse(
        participant_id=participant_id,
        event_id=event_id,
        display_name=name,
        status="active",
        joined_at=datetime.now(timezone.utc),
    )


def test_event_create_retrieval_and_new_repository_instance(dynamodb_repositories):
    first = DynamoDBEventRepository(dynamodb_repositories)
    event = make_event()
    first.add(event)

    second = DynamoDBEventRepository(dynamodb_repositories)
    assert second.get(event.event_id) == event
    assert second.get("evt_missing") is None


def test_event_repository_lists_organizer_owned_events(dynamodb_repositories):
    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event("evt_owned"))
    assert [item.event_id for item in DynamoDBEventRepository(dynamodb_repositories).list_by_organizer("organizer-1")] == ["evt_owned"]
    assert DynamoDBEventRepository(dynamodb_repositories).list_by_organizer("someone-else") == []


def test_event_status_and_version_transitions_are_conditional(dynamodb_repositories):
    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event())

    drawn = events.transition_to_drawn("evt_test", 0)
    assert drawn is not None
    assert (drawn.status, drawn.draw_version) == ("drawn", 1)
    assert events.transition_to_drawn("evt_test", 0) is None

    revealed = events.transition_to_revealed("evt_test", 1)
    assert revealed is not None
    assert revealed.status == "revealed"
    recovered = events.advance_after_recovery("evt_test", 1, "revealed")
    assert recovered is not None
    assert (recovered.status, recovered.draw_version) == ("revealed", 2)


def test_event_count_update_and_missing_event(dynamodb_repositories):
    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event())
    updated = events.set_active_participant_count("evt_test", 4)
    assert updated is not None
    assert updated.active_participant_count == 4
    assert events.set_active_participant_count("evt_missing", 0) is None


def test_participant_join_list_and_lookup_survive_new_repository_instance(
    dynamodb_repositories,
):
    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event())
    first = DynamoDBParticipantRepository(dynamodb_repositories)
    participant = make_participant()
    first.add(participant, "user-1")

    second = DynamoDBParticipantRepository(dynamodb_repositories)
    assert second.get_by_user("evt_test", "user-1") == participant
    assert second.list_by_event("evt_test") == [participant]
    membership = second.list_by_user("user-1")
    assert len(membership) == 1
    assert membership[0]["participant_id"] == participant.participant_id
    assert DynamoDBEventRepository(dynamodb_repositories).get(
        "evt_test"
    ).active_participant_count == 1


def test_duplicate_event_membership_is_conditionally_rejected(dynamodb_repositories):
    DynamoDBEventRepository(dynamodb_repositories).add(make_event())
    participants = DynamoDBParticipantRepository(dynamodb_repositories)
    participants.add(make_participant(), "user-1")

    with pytest.raises(DuplicateMembershipError):
        participants.add(make_participant("evt_test", "par_second"), "user-1")

    assert len(participants.list_by_event("evt_test")) == 1
    assert DynamoDBEventRepository(dynamodb_repositories).get(
        "evt_test"
    ).active_participant_count == 1


def test_one_user_can_join_multiple_events(dynamodb_repositories):
    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event("evt_one"))
    events.add(make_event("evt_two"))
    participants = DynamoDBParticipantRepository(dynamodb_repositories)
    first = make_participant("evt_one", "par_one", "Alex")
    second = make_participant("evt_two", "par_two", "Alex")
    participants.add(first, "user-shared")
    participants.add(second, "user-shared")

    assert participants.get_by_user("evt_one", "user-shared") == first
    assert participants.get_by_user("evt_two", "user-shared") == second
    assert participants.list_by_event("evt_one") == [first]
    assert participants.list_by_event("evt_two") == [second]


def test_participant_withdrawal_persists_status_and_decrements_event_count(
    dynamodb_repositories,
):
    DynamoDBEventRepository(dynamodb_repositories).add(make_event())
    first = DynamoDBParticipantRepository(dynamodb_repositories)
    participant = make_participant()
    first.add(participant, "user-1")

    withdrawn = first.set_status(participant.participant_id, "withdrawn")
    assert withdrawn is not None
    assert withdrawn.status == "withdrawn"

    second = DynamoDBParticipantRepository(dynamodb_repositories)
    assert second.get_by_user("evt_test", "user-1").status == "withdrawn"
    assert second.list_by_event("evt_test")[0].status == "withdrawn"
    assert second.list_by_user("user-1")[0]["status"] == "withdrawn"
    assert DynamoDBEventRepository(dynamodb_repositories).get(
        "evt_test"
    ).active_participant_count == 0
    stored = dynamodb_repositories.get_item(
        Key={"PK": "EVENT#evt_test", "SK": "MEMBER#par_test"},
        ConsistentRead=True,
    )["Item"]
    assert stored["withdrawn_at"]
    assert stored["updated_at"]
    # A retry is idempotent and must not decrement the count a second time.
    assert first.set_status(participant.participant_id, "withdrawn") == withdrawn
    assert DynamoDBEventRepository(dynamodb_repositories).get(
        "evt_test"
    ).active_participant_count == 0

    reactivated = first.set_status(participant.participant_id, "active")
    assert reactivated is not None and reactivated.status == "active"
    stored = dynamodb_repositories.get_item(
        Key={"PK": "EVENT#evt_test", "SK": "MEMBER#par_test"},
        ConsistentRead=True,
    )["Item"]
    assert "withdrawn_at" not in stored
    assert DynamoDBEventRepository(dynamodb_repositories).get(
        "evt_test"
    ).active_participant_count == 1


def test_invitation_digest_lookup_creation_and_revocation(dynamodb_repositories):
    import hashlib

    repo = DynamoDBInvitationRepository(dynamodb_repositories)
    raw_code = "secret-invitation-code-with-enough-entropy-123456"
    digest = hashlib.sha256(raw_code.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    record = {
        "invitation_id": "inv_test",
        "event_id": "evt_test",
        "code_digest": digest,
        "created_by": "organizer",
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=2)).isoformat(),
        "expires_at_epoch": Decimal(str((now + timedelta(hours=2)).timestamp())),
        "revoked": False,
    }
    repo.create(record)
    assert repo.get_by_digest(digest)["event_id"] == "evt_test"
    assert repo.get_by_digest(raw_code) is None
    summaries = repo.list_for_event("evt_test")
    assert len(summaries) == 1
    assert summaries[0]["invitation_id"] == "inv_test"
    assert "code_digest" not in summaries[0]
    assert digest not in repr(summaries)
    stored = dynamodb_repositories.get_item(
        Key={"PK": f"INVITE#{digest}", "SK": "META"}, ConsistentRead=True
    )["Item"]
    assert raw_code not in repr(stored)
    assert repo.revoke("evt_test", "inv_test") is True
    assert repo.get_by_digest(digest)["revoked"] is True
    assert repo.revoke("evt_test", "inv_test") is False


def test_revoked_invitation_cannot_commit_membership_or_increment_count(dynamodb_repositories):
    import hashlib

    events = DynamoDBEventRepository(dynamodb_repositories)
    events.add(make_event())
    invitations = DynamoDBInvitationRepository(dynamodb_repositories)
    participants = DynamoDBParticipantRepository(dynamodb_repositories)
    code_digest = hashlib.sha256(b"revoked-code-for-dynamodb-test").hexdigest()
    now = datetime.now(timezone.utc)
    invitations.create({
        "invitation_id": "inv_revoked",
        "event_id": "evt_test",
        "code_digest": code_digest,
        "created_by": "organizer-1",
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
        "expires_at_epoch": Decimal(str((now + timedelta(hours=1)).timestamp())),
        "revoked": False,
    })
    assert invitations.revoke("evt_test", "inv_revoked") is True

    with pytest.raises(ParticipantRepositoryConflictError):
        participants.add(make_participant(), "user-1", invitation_digest=code_digest)

    assert participants.list_by_event("evt_test") == []
    assert participants.list_by_user("user-1") == []
    assert events.get("evt_test").active_participant_count == 0


def test_dynamodb_invitation_rate_limit_is_atomic_and_windowed(dynamodb_repositories):
    limiter = DynamoDBRateLimitRepository(dynamodb_repositories)
    for _ in range(3):
        limiter.consume("invitation:resolve:subject", limit=3, window_seconds=60, now_epoch=120)
    with pytest.raises(RateLimitExceededError):
        limiter.consume("invitation:resolve:subject", limit=3, window_seconds=60, now_epoch=121)
    limiter.consume("invitation:resolve:subject", limit=3, window_seconds=60, now_epoch=180)


def test_backfill_is_dry_run_then_idempotently_adds_old_indexes(dynamodb_repositories):
    now = datetime.now(timezone.utc)
    DynamoDBEventRepository(dynamodb_repositories).add(make_event("evt_legacy"))
    # Simulate an event written before organizer indexes were added.
    dynamodb_repositories.delete_item(Key={"PK": "USER#organizer-1", "SK": "OWNED#evt_legacy"})
    # Simulate an old membership with no USER#.../EVENT#... companion row.
    dynamodb_repositories.put_item(Item={
        "PK": "EVENT#evt_legacy", "SK": "MEMBER#par_legacy",
        "entity_type": "PARTICIPANT", "event_id": "evt_legacy",
        "participant_id": "par_legacy", "user_id": "legacy-user",
        "display_name": "Legacy", "status": "active", "joined_at": now.isoformat(),
    })

    dry_run = backfill(dynamodb_repositories, apply=False)
    assert dry_run["missing"] == 2
    assert dry_run["created"] == 0
    assert dynamodb_repositories.get_item(
        Key={"PK": "USER#legacy-user", "SK": "EVENT#evt_legacy"}
    ).get("Item") is None

    applied = backfill(dynamodb_repositories, apply=True)
    assert applied["created"] == 2
    assert DynamoDBParticipantRepository(dynamodb_repositories).list_by_user("legacy-user")[0]["participant_id"] == "par_legacy"
    assert DynamoDBEventRepository(dynamodb_repositories).list_by_organizer("organizer-1")[0].event_id == "evt_legacy"
    rerun = backfill(dynamodb_repositories, apply=True)
    assert rerun["missing"] == 0


def test_missing_participant_and_join_without_event(dynamodb_repositories):
    participants = DynamoDBParticipantRepository(dynamodb_repositories)
    assert participants.get_by_user("evt_missing", "user-1") is None
    assert participants.list_by_event("evt_missing") == []
    assert participants.set_status("par_missing", "withdrawn") is None

    with pytest.raises(ParticipantRepositoryConflictError):
        participants.add(make_participant(event_id="evt_missing"), "user-1")


def test_environment_configuration_selects_dynamodb_repositories(
    dynamodb_repositories, monkeypatch
):
    from app.api import dependencies

    monkeypatch.setenv("STORAGE_BACKEND", "dynamodb")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setenv("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", "SantaBridgeCore")
    get_settings.cache_clear()
    observed_settings = {}

    class FakeResource:
        def Table(self, name):
            observed_settings["table_name"] = name
            return dynamodb_repositories

    def fake_resource(settings):
        observed_settings["region"] = settings.aws_region
        observed_settings["endpoint"] = settings.dynamodb_endpoint_url
        return FakeResource()

    monkeypatch.setattr(dependencies, "create_dynamodb_resource", fake_resource)
    try:
        event_repository, participant_repository = (
            dependencies._build_event_and_participant_repositories()
        )
        assert isinstance(event_repository, DynamoDBEventRepository)
        assert isinstance(participant_repository, DynamoDBParticipantRepository)
        assert observed_settings == {
            "region": "us-west-2",
            "endpoint": "http://localhost:8001",
            "table_name": "SantaBridgeCore",
        }
    finally:
        get_settings.cache_clear()


def test_event_and_participant_api_contract_with_dynamodb_repositories(
    dynamodb_repositories,
):
    events = DynamoDBEventRepository(dynamodb_repositories)
    participants = DynamoDBParticipantRepository(dynamodb_repositories)
    invitations = DynamoDBInvitationRepository(dynamodb_repositories)
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_invitation_repository] = lambda: invitations
    now = datetime.now(timezone.utc)
    payload = {
        "name": "API Dynamo event",
        "budget": {"amount": "25.00", "currency": "INR"},
        "join_deadline": (now + timedelta(days=2)).isoformat(),
        "wishlist_deadline": (now + timedelta(days=4)).isoformat(),
    }
    try:
        with TestClient(app) as client:
            created = client.post("/api/v1/events", json=payload)
            assert created.status_code == 201
            event_id = created.json()["event_id"]
            code = create_test_invitation(client, event_id)
            joined = client.post(
                f"/api/v1/events/{event_id}/join",
                params={"user_id": "user-api"},
                json={"code": code, "display_name": "Casey"},
            )
            assert joined.status_code == 201
            assert joined.json()["display_name"] == "Casey"
            assert client.get(
                f"/api/v1/events/{event_id}/participants"
            ).json()["items"][0]["participant_id"] == joined.json()["participant_id"]
            assert client.get(f"/api/v1/events/{event_id}").json()[
                "active_participant_count"
            ] == 1
            mine = client.get("/api/v1/events/me", params={"user_id": "user-api"})
            assert mine.status_code == 200
            assert len(mine.json()["items"]) == 1
            assert mine.json()["items"][0]["participant_id"] == joined.json()["participant_id"]
            withdrawn = client.post(
                f"/api/v1/events/{event_id}/participants/me/withdraw",
                json={"user_id": "user-api"},
            )
            assert withdrawn.status_code == 200
            assert withdrawn.json()["status"] == "withdrawn"
            assert client.get(f"/api/v1/events/{event_id}").json()[
                "active_participant_count"
            ] == 0
    finally:
        app.dependency_overrides.clear()
