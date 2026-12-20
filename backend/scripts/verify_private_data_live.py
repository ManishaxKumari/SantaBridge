"""Live AWS smoke test for the private profile/address/privacy repository.

Uses uniquely tagged synthetic records in SantaBridgeCore and
SantaBridgePrivate. It checks every target key is unused before writing and
cleans up only keys created by this run. It never prints private values.
"""

import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.dynamodb import create_dynamodb_resource
from app.repositories.private_repository import DynamoDBPrivateRepository


def main() -> None:
    settings = get_settings()
    if settings.storage_backend != "dynamodb" or settings.dynamodb_endpoint_url:
        raise SystemExit("Set STORAGE_BACKEND=dynamodb and remove DYNAMODB_ENDPOINT_URL for live AWS.")
    resource = create_dynamodb_resource(settings)
    private = resource.Table(settings.dynamodb_private_table_name)
    core = resource.Table(settings.dynamodb_table_name)
    private.load()
    core.load()

    suffix = uuid4().hex
    subject = f"private-smoke-{suffix}"
    event_id = f"evt_private_smoke_{suffix}"
    giver_id = f"par_private_smoke_giver_{suffix}"
    recipient_id = f"par_private_smoke_recipient_{suffix}"
    address_id = None
    user_pk = f"USER#{subject}"
    event_pk = f"EVENT#{event_id}"
    private_keys = [
        {"PK": user_pk, "SK": "PROFILE"},
        {"PK": user_pk, "SK": f"EVENT#{event_id}#PRIVACY"},
    ]
    core_keys = [
        {"PK": event_pk, "SK": "META"},
        {"PK": event_pk, "SK": f"MEMBER#{giver_id}"},
        {"PK": event_pk, "SK": f"MEMBER#{recipient_id}"},
        {"PK": f"PARTICIPANT#{recipient_id}", "SK": "MEMBERSHIP"},
        {"PK": event_pk, "SK": "DRAW#0000000001"},
        {"PK": event_pk, "SK": f"DRAW#0000000001#GIVER#{giver_id}"},
    ]

    def require_empty(table, keys: list[dict[str, str]]) -> None:
        for key in keys:
            if table.get_item(Key=key, ConsistentRead=True).get("Item"):
                raise RuntimeError("A supposedly unique smoke-test key already exists; refusing to overwrite it.")

    require_empty(private, private_keys)
    require_empty(core, core_keys)
    repo = DynamoDBPrivateRepository(private, core)
    created_core: list[dict[str, str]] = []
    created_private: list[dict[str, str]] = []
    try:
        repo.save_profile(subject, "SantaBridge Smoke User", "+919900000000")
        created_private.append(private_keys[0])
        address = repo.create_address(subject, {
            "label": "Smoke test", "recipient_name": "SantaBridge Smoke User",
            "address_lines": ["Synthetic address for verification"], "city": "Kolkata",
            "state": "West Bengal", "postal_code": "700001", "country_code": "IN",
            "is_default": True,
        })
        address_id = str(address["address_id"])
        address_key = {"PK": user_pk, "SK": f"ADDRESS#{address_id}"}
        created_private.append(address_key)
        repo.save_privacy(subject, event_id, 0, True, True, address_id, int(address["version"]))
        created_private.append(private_keys[1])

        core_rows = [
            {"PK": event_pk, "SK": "META", "entity_type": "EVENT", "status": "revealed", "draw_version": 1},
            {"PK": event_pk, "SK": f"MEMBER#{giver_id}", "entity_type": "PARTICIPANT", "participant_id": giver_id, "event_id": event_id, "user_id": f"giver-sub-{suffix}", "display_name": "Smoke Giver", "status": "active"},
            {"PK": event_pk, "SK": f"MEMBER#{recipient_id}", "entity_type": "PARTICIPANT", "participant_id": recipient_id, "event_id": event_id, "user_id": subject, "display_name": "SantaBridge Smoke User", "status": "active"},
            {"PK": f"PARTICIPANT#{recipient_id}", "SK": "MEMBERSHIP", "entity_type": "PARTICIPANT_LOOKUP", "event_id": event_id, "participant_id": recipient_id, "user_id": subject},
            {"PK": event_pk, "SK": "DRAW#0000000001", "entity_type": "DRAW", "state": "revealed", "draw_version": 1, "participant_count": 2},
            {"PK": event_pk, "SK": f"DRAW#0000000001#GIVER#{giver_id}", "entity_type": "ASSIGNMENT", "draw_version": 1, "giver_id": giver_id, "recipient_id": recipient_id},
        ]
        for key, item in zip(core_keys, core_rows):
            core.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
            created_core.append(key)

        restarted = DynamoDBPrivateRepository(private, core)
        assert restarted.get_profile(subject)["onboarding_complete"] is True
        assert restarted.list_addresses(subject)[0]["address_id"] == address_id
        assert restarted.get_privacy(subject, event_id)["share_address"] is True
        authorized = restarted.get_authorized_delivery_address(
            event_id, 1, giver_id, recipient_id, subject, address_id, int(address["version"])
        )
        assert authorized and authorized["city"] == "Kolkata"
        core.update_item(
            Key=core_keys[0], UpdateExpression="SET draw_version = :new",
            ConditionExpression="draw_version = :old",
            ExpressionAttributeValues={":new": 2, ":old": 1},
        )
        stale = restarted.get_authorized_delivery_address(
            event_id, 1, giver_id, recipient_id, subject, address_id, int(address["version"])
        )
        assert stale is None
        print("PASS: Private profile/address/consent persisted across repository instances.")
        print("PASS: latest revealed assignment authorized the current giver and rejected stale draw version.")
    finally:
        for key in created_private:
            private.delete_item(Key=key)
        for key in created_core:
            core.delete_item(Key=key)
    print("CLEAN: removed only uniquely tagged records created by this smoke run.")


if __name__ == "__main__":
    main()
