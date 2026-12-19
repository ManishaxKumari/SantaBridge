"""Run a short create/read/join/withdraw check against the configured AWS table.

Test records use random IDs and are removed in a finally block. Run from
``backend/`` after configuring ``AWS_PROFILE``, ``AWS_REGION``, and
``DYNAMODB_TABLE_NAME``.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boto3

from app.repositories.event_repository import DynamoDBEventRepository
from app.repositories.participant_repository import DynamoDBParticipantRepository
from app.repositories.draw_repository import (
    DynamoDBDrawRepository,
    StoredDraw,
    StoredWithdrawal,
)
from app.repositories.settings_repository import DynamoDBSettingsRepository
from app.repositories.wishlist_repository import DynamoDBWishlistRepository
from app.schemas.draws import RecoveryResponse
from app.schemas.events import EventResponse
from app.schemas.participants import ParticipantResponse
from app.schemas.settings import PreferencesResponse, RestrictionsResponse
from app.schemas.wishlists import GiftDiscoveryResponse, WishlistItemResponse, WishlistResponse


def main() -> None:
    profile = os.getenv("AWS_PROFILE")
    region = os.getenv("AWS_REGION", "ap-south-1")
    table_name = os.getenv("DYNAMODB_TABLE_NAME", "SantaBridgeCore")
    table = boto3.Session(profile_name=profile, region_name=region).resource(
        "dynamodb"
    ).Table(table_name)

    suffix = uuid4().hex
    event_id = f"evt_verify_{suffix}"
    draw_event_id = f"evt_draw_verify_{suffix}"
    participant_id = f"par_verify_{suffix}"
    user_id = f"verify-user-{suffix}"
    now = datetime.now(timezone.utc)
    event = EventResponse(
        event_id=event_id,
        name="Temporary DynamoDB adapter verification",
        organizer_id="verification-script",
        budget={"amount": "1.00", "currency": "INR"},
        join_deadline=now + timedelta(days=1),
        wishlist_deadline=now + timedelta(days=2),
        created_at=now,
        active_participant_count=0,
    )
    participant = ParticipantResponse(
        participant_id=participant_id,
        event_id=event_id,
        display_name="Temporary verification participant",
        status="active",
        joined_at=now,
    )

    events = DynamoDBEventRepository(table)
    participants = DynamoDBParticipantRepository(table)
    draws = DynamoDBDrawRepository(table)
    try:
        events.add(event)
        if DynamoDBEventRepository(table).get(event_id) is None:
            raise RuntimeError("Event was not readable after writing it.")

        participants.add(participant, user_id)
        if DynamoDBParticipantRepository(table).get_by_user(event_id, user_id) != participant:
            raise RuntimeError("Participant was not readable after joining.")
        if DynamoDBParticipantRepository(table).list_by_event(event_id) != [participant]:
            raise RuntimeError("Participant roster did not contain the new member.")
        if events.get(event_id).active_participant_count != 1:
            raise RuntimeError("Active participant count was not incremented.")

        updated = DynamoDBParticipantRepository(table).set_status(
            participant_id, "withdrawn"
        )
        if updated is None or updated.status != "withdrawn":
            raise RuntimeError("Participant withdrawal status was not saved.")
        if DynamoDBEventRepository(table).get(event_id).active_participant_count != 0:
            raise RuntimeError("Active participant count was not decremented.")

        draw_event = event.model_copy(update={
            "event_id": draw_event_id,
            "name": "Temporary draw persistence verification",
            "active_participant_count": 0,
        })
        events.add(draw_event)
        draw_members = []
        for index in range(3):
            member_id = f"par_draw_verify_{suffix}_{index}"
            draw_members.append(member_id)
            participants.add(
                ParticipantResponse(
                    participant_id=member_id,
                    event_id=draw_event_id,
                    display_name=f"Temporary draw participant {index}",
                    status="active",
                    joined_at=now,
                ),
                f"draw-verify-user-{suffix}-{index}",
            )
        wishlists = DynamoDBWishlistRepository(table)
        settings = DynamoDBSettingsRepository(table)
        wishlist = WishlistResponse(
            event_id=draw_event_id,
            participant_id=draw_members[0],
            submitted=True,
            items=[WishlistItemResponse(
                item_id=f"wli_verify_{suffix}",
                product_name="Temporary verification item",
                description="Temporary description",
                estimated_price="123.45",
                currency="INR",
                amazon_search_url="https://www.amazon.in/s?k=temporary+verification+item",
            )],
            updated_at=now,
            discovery=GiftDiscoveryResponse(
                amazon_search_url="https://www.amazon.in/s?k=gift+ideas",
                search_query="gift ideas",
            ),
        )
        wishlists.save(wishlist, f"draw-verify-user-{suffix}-0")
        preferences = PreferencesResponse(
            event_id=draw_event_id,
            participant_id=draw_members[0],
            preferred_giver_ids=[draw_members[2]],
            updated_at=now,
        )
        restrictions = RestrictionsResponse(
            event_id=draw_event_id,
            participant_id=draw_members[0],
            forbidden_giver_ids=[],
            forbidden_recipient_ids=[draw_members[2]],
            updated_at=now,
        )
        second_restrictions = RestrictionsResponse(
            event_id=draw_event_id,
            participant_id=draw_members[1],
            forbidden_giver_ids=[draw_members[2]],
            forbidden_recipient_ids=[],
            updated_at=now,
        )
        settings.save_preferences(preferences)
        settings.save_restrictions(restrictions)
        settings.save_restrictions(second_restrictions)
        if DynamoDBWishlistRepository(table).get_for_user(
            draw_event_id, f"draw-verify-user-{suffix}-0"
        ) != wishlist:
            raise RuntimeError("Wishlist did not survive repository reinitialization.")
        settings_after_restart = DynamoDBSettingsRepository(table)
        if settings_after_restart.get_preferences(draw_event_id, draw_members[0]) != preferences:
            raise RuntimeError("Preferences did not survive repository reinitialization.")
        if settings_after_restart.get_restrictions(draw_event_id, draw_members[0]) != restrictions:
            raise RuntimeError("Restrictions did not survive repository reinitialization.")
        if settings_after_restart.get_restrictions(draw_event_id, draw_members[1]) != second_restrictions:
            raise RuntimeError("Second participant restrictions were not isolated.")
        initial_assignment = {
            draw_members[0]: draw_members[1],
            draw_members[1]: draw_members[2],
            draw_members[2]: draw_members[0],
        }
        initial = StoredDraw(
            event_id=draw_event_id,
            draw_version=1,
            participant_ids=tuple(draw_members),
            forbidden_pairs=(),
            assignment=initial_assignment,
            generated_at=now,
        )
        draws.save(initial)
        if not draws.publish_draw(initial, expected_version=0):
            raise RuntimeError("Staged draw version was not published.")
        restarted_draws = DynamoDBDrawRepository(table)
        if restarted_draws.get(draw_event_id, 1).assignment != initial_assignment:
            raise RuntimeError("Published assignments did not survive repository reinitialization.")
        if not restarted_draws.set_revealed(draw_event_id, 1, True):
            raise RuntimeError("Draw reveal state was not persisted.")

        active_after = draw_members[:2]
        replacement_assignment = {
            active_after[0]: active_after[1],
            active_after[1]: active_after[0],
        }
        replacement = StoredDraw(
            event_id=draw_event_id,
            draw_version=2,
            participant_ids=tuple(active_after),
            forbidden_pairs=(),
            assignment=replacement_assignment,
            generated_at=now,
            revealed=True,
        )
        draws.save(replacement)
        recovery_response = RecoveryResponse(
            event_id=draw_event_id,
            participant_id=draw_members[2],
            scenario="already_revealed",
            previous_draw_version=1,
            draw_version=2,
            superseded_draw_version=1,
            active_participant_ids=active_after,
            active_participant_count=2,
            preserved_assignment_count=0,
            changed_assignment_count=2,
            changed_assignment_participant_ids=active_after,
            affected_participant_ids=draw_members,
            notification_recipient_ids=draw_members,
            previous_assignments_were_revealed=True,
            previously_disclosed_assignments_cannot_be_undone=True,
        )
        withdrawal = StoredWithdrawal(
            draw_event_id, draw_members[2], f"draw-verify-user-{suffix}-2", 1,
            recovery_response,
        )
        def publish_recovery():
            return DynamoDBDrawRepository(table).publish_recovery(
                replacement,
                expected_version=1,
                expected_status="revealed",
                participant_id=draw_members[2],
                withdrawal=withdrawal,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: publish_recovery(), range(2)))
        if sorted(outcomes) != [False, True]:
            raise RuntimeError("Recovery version was not atomically published.")
        restarted_draws = DynamoDBDrawRepository(table)
        history = restarted_draws.list_history(draw_event_id)
        if [version.draw_version for version in history] != [1, 2]:
            raise RuntimeError("Draw history was not preserved after recovery.")
        if history[0].superseded_by_version != 2 or not history[1].revealed:
            raise RuntimeError("Draw status or superseded version was not persisted.")
        if events.get(draw_event_id).active_participant_count != 2:
            raise RuntimeError("Recovery did not persist the active participant count.")

        print(
            "AWS DynamoDB adapter verification passed: event, participant, "
            "wishlist, preference/restriction persistence, staged draw publication, restart retrieval, reveal, "
            "version history, competing recovery publication, and active counts."
        )
    finally:
        for cleanup_event_id in (event_id, draw_event_id):
            response = table.query(
                KeyConditionExpression="PK = :pk",
                ExpressionAttributeValues={":pk": f"EVENT#{cleanup_event_id}"},
                ConsistentRead=True,
            )
            with table.batch_writer() as batch:
                for item in response.get("Items", []):
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
            while response.get("LastEvaluatedKey"):
                response = table.query(
                    KeyConditionExpression="PK = :pk",
                    ExpressionAttributeValues={":pk": f"EVENT#{cleanup_event_id}"},
                    ConsistentRead=True,
                    ExclusiveStartKey=response["LastEvaluatedKey"],
                )
                with table.batch_writer() as batch:
                    for item in response.get("Items", []):
                        batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
        for draw_member_id in locals().get("draw_members", []):
            table.delete_item(
                Key={"PK": f"PARTICIPANT#{draw_member_id}", "SK": "MEMBERSHIP"}
            )
        table.delete_item(
            Key={"PK": f"PARTICIPANT#{participant_id}", "SK": "MEMBERSHIP"}
        )


if __name__ == "__main__":
    main()
