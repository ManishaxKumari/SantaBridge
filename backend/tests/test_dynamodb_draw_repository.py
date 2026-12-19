from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

from app.repositories.draw_repository import (
    DynamoDBDrawRepository,
    DrawVersionConflictError,
    StoredDraw,
    StoredWithdrawal,
)
from app.repositories.event_repository import DynamoDBEventRepository
from app.repositories.participant_repository import DynamoDBParticipantRepository
from app.schemas.draws import RecoveryResponse
from app.schemas.events import EventResponse
from app.schemas.participants import ParticipantResponse
from app.schemas.settings import PreferencesUpdateRequest, RestrictionsUpdateRequest
from app.repositories.settings_repository import InMemorySettingsRepository
from app.services.draw_service import DrawPersistenceError, DrawService
from app.services.settings_service import SettingsService


@pytest.fixture
def table():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        value = resource.create_table(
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
        value.wait_until_exists()
        yield value


def add_event_and_members(table, *, event_id="evt_draw", count=3):
    now = datetime.now(timezone.utc)
    event = EventResponse(
        event_id=event_id,
        name="Persistent draw test",
        organizer_id="organizer",
        budget={"amount": "20.00", "currency": "INR"},
        join_deadline=now + timedelta(days=1),
        wishlist_deadline=now + timedelta(days=2),
        created_at=now,
        active_participant_count=0,
    )
    events = DynamoDBEventRepository(table)
    events.add(event)
    participants = DynamoDBParticipantRepository(table)
    ids = []
    for index in range(count):
        participant_id = f"p{index}"
        ids.append(participant_id)
        participants.add(
            ParticipantResponse(
                participant_id=participant_id,
                event_id=event_id,
                display_name=f"Person {index}",
                status="active",
                joined_at=now,
            ),
            f"user{index}",
        )
    return ids


def make_draw(event_id, version, ids, *, revealed=False):
    assignment = {giver: ids[(index + 1) % len(ids)] for index, giver in enumerate(ids)}
    return StoredDraw(
        event_id=event_id,
        draw_version=version,
        participant_ids=tuple(ids),
        forbidden_pairs=((ids[0], ids[1]),) if len(ids) > 3 else (),
        assignment=assignment,
        generated_at=datetime.now(timezone.utc),
        revealed=revealed,
    )


def test_stage_publish_retrieve_restart_reveal_and_history(table):
    ids = add_event_and_members(table)
    events = DynamoDBEventRepository(table)
    draw = make_draw("evt_draw", 1, ids)
    first_repo = DynamoDBDrawRepository(table)
    first_repo.save(draw)
    # Staged data is intentionally unavailable to normal repository readers.
    assert first_repo.get("evt_draw", 1) is None
    assert first_repo.publish_draw(draw, expected_version=0) is True

    restarted_repo = DynamoDBDrawRepository(table)
    loaded = restarted_repo.get("evt_draw", 1)
    assert loaded is not None
    assert loaded.assignment == draw.assignment
    assert loaded.participant_ids == draw.participant_ids
    assert events.get("evt_draw").draw_version == 1
    assert events.get("evt_draw").status == "drawn"
    assert restarted_repo.get_assignment("evt_draw", 1, ids[0]) == draw.assignment[ids[0]]
    assert [version.draw_version for version in restarted_repo.list_history("evt_draw")] == [1]

    assert restarted_repo.set_revealed("evt_draw", 1, True) is True
    assert DynamoDBDrawRepository(table).get("evt_draw", 1).revealed is True
    assert events.get("evt_draw").status == "revealed"


def test_recovery_publication_preserves_history_and_withdrawal_idempotency(table):
    ids = add_event_and_members(table)
    events = DynamoDBEventRepository(table)
    draws = DynamoDBDrawRepository(table)
    old = make_draw("evt_draw", 1, ids)
    draws.save(old)
    assert draws.publish_draw(old, expected_version=0)
    assert draws.set_revealed("evt_draw", 1, True)

    remaining = ids[:2]
    replacement = make_draw("evt_draw", 2, remaining, revealed=True)
    draws.save(replacement)
    response = RecoveryResponse(
        event_id="evt_draw",
        participant_id=ids[2],
        scenario="already_revealed",
        previous_draw_version=1,
        draw_version=2,
        superseded_draw_version=1,
        active_participant_ids=remaining,
        active_participant_count=2,
        preserved_assignment_count=0,
        changed_assignment_count=2,
        changed_assignment_participant_ids=remaining,
        affected_participant_ids=ids,
        notification_recipient_ids=ids,
        previous_assignments_were_revealed=True,
        previously_disclosed_assignments_cannot_be_undone=True,
    )
    assert draws.publish_recovery(
        replacement,
        expected_version=1,
        expected_status="revealed",
        participant_id=ids[2],
        withdrawal=StoredWithdrawal("evt_draw", ids[2], "user2", 1, response),
    )

    restarted = DynamoDBDrawRepository(table)
    assert restarted.get("evt_draw", 1).superseded_by_version == 2
    assert restarted.get("evt_draw", 1).revealed is True
    assert restarted.get("evt_draw", 2).assignment == replacement.assignment
    assert restarted.get_withdrawal("evt_draw", ids[2]).response == response
    assert events.get("evt_draw").draw_version == 2
    assert events.get("evt_draw").active_participant_count == 2
    assert events.get("evt_draw").status == "revealed"
    assert [version.draw_version for version in restarted.list_history("evt_draw")] == [1, 2]
    assert DynamoDBParticipantRepository(table).get_by_user("evt_draw", "user2").status == "withdrawn"


def test_staging_write_failure_is_not_readable_or_publishable(table, monkeypatch):
    ids = add_event_and_members(table)
    repo = DynamoDBDrawRepository(table)
    draw = make_draw("evt_draw", 1, ids)
    original = table.put_item
    calls = 0

    def fail_assignment(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("simulated assignment write failure")
        return original(**kwargs)

    monkeypatch.setattr(table, "put_item", fail_assignment)
    with pytest.raises(RuntimeError, match="simulated"):
        repo.save(draw)
    monkeypatch.setattr(table, "put_item", original)
    assert repo.get("evt_draw", 1) is None
    assert repo.publish_draw(draw, expected_version=0) is False
    assert DynamoDBEventRepository(table).get("evt_draw").draw_version == 0
    assert repo.cleanup_stale_staging("evt_draw", 1) is True
    assert repo.get("evt_draw", 1) is None


def test_two_publish_attempts_cannot_publish_same_version_twice(table):
    ids = add_event_and_members(table)
    repo = DynamoDBDrawRepository(table)
    draw = make_draw("evt_draw", 1, ids)
    repo.save(draw)
    with pytest.raises(DrawVersionConflictError):
        repo.save(draw)
    assert repo.publish_draw(draw, expected_version=0) is True
    assert repo.publish_draw(draw, expected_version=0) is False


def test_draw_service_recovery_and_own_assignment_survive_repository_restart(table, monkeypatch):
    ids = add_event_and_members(table, count=4)
    events = DynamoDBEventRepository(table)
    participants = DynamoDBParticipantRepository(table)
    first_draws = DynamoDBDrawRepository(table)
    settings = InMemorySettingsRepository()
    settings_service = SettingsService(events, participants, settings)
    settings_service.set_restrictions(
        "evt_draw",
        RestrictionsUpdateRequest(
            user_id="user0",
            forbidden_giver_ids=[],
            forbidden_recipient_ids=[ids[1]],
        ),
    )
    settings_service.set_preferences(
        "evt_draw",
        PreferencesUpdateRequest(user_id="user1", preferred_giver_ids=[ids[0]]),
    )
    service = DrawService(events, participants, settings, first_draws)

    generated = service.generate_draw("evt_draw", "organizer", 0)
    assert generated.draw_version == 1
    assert service.reveal_draw("evt_draw", "organizer", 1, 1).status == "revealed"
    result = service.withdraw_after_draw("evt_draw", "user3", 1)
    assert result.draw_version == 2
    assert DynamoDBEventRepository(table).get("evt_draw").draw_version == 2
    assert DynamoDBParticipantRepository(table).get_by_user("evt_draw", "user3").status == "withdrawn"

    restarted_draw_repository = DynamoDBDrawRepository(table)
    monkeypatch.setattr(
        restarted_draw_repository,
        "_read_assignments",
        lambda *_: pytest.fail("own-assignment retrieval must not load the full mapping"),
    )
    restarted_service = DrawService(
        DynamoDBEventRepository(table),
        DynamoDBParticipantRepository(table),
        # Simulate a process restart: settings have not been made persistent,
        # so recovery must use the immutable inputs captured with draw v1.
        InMemorySettingsRepository(),
        restarted_draw_repository,
    )
    assignment = restarted_service.get_my_assignment("evt_draw", "user0")
    assert assignment.draw_version == 2
    recovered_map = DynamoDBDrawRepository(table).get("evt_draw", 2).assignment
    assert recovered_map[ids[0]] != ids[1]
    assert assignment.recipient.participant_id in ids[:3]
    assert restarted_service.withdraw_after_draw("evt_draw", "user3", 1) == result
    assert [draw.draw_version for draw in DynamoDBDrawRepository(table).list_history("evt_draw")] == [1, 2]


def test_failed_publication_leaves_event_pointer_and_version_unpublished(table):
    ids = add_event_and_members(table)
    repo = DynamoDBDrawRepository(table)
    draw = make_draw("evt_draw", 1, ids)
    repo.save(draw)
    assert repo.publish_draw(draw, expected_version=9) is False
    assert DynamoDBEventRepository(table).get("evt_draw").draw_version == 0
    assert repo.get("evt_draw", 1) is None


def test_roster_change_during_staging_prevents_publication(table):
    ids = add_event_and_members(table)
    events = DynamoDBEventRepository(table)
    participants = DynamoDBParticipantRepository(table)
    expected_revision = events.get_participant_revision("evt_draw")
    draw = make_draw("evt_draw", 1, ids)
    repo = DynamoDBDrawRepository(table)
    repo.save(draw)
    now = datetime.now(timezone.utc)
    participants.add(
        ParticipantResponse(
            participant_id="late-joiner",
            event_id="evt_draw",
            display_name="Late joiner",
            status="active",
            joined_at=now,
        ),
        "late-user",
    )

    assert not repo.publish_draw(
        draw,
        expected_version=0,
        expected_participant_revision=expected_revision,
    )
    assert events.get("evt_draw").status == "open"
    assert events.get("evt_draw").draw_version == 0
    assert events.get_participant_revision("evt_draw") == expected_revision + 1


def test_service_cleans_failed_stage_so_same_version_can_be_retried(table, monkeypatch):
    add_event_and_members(table)
    events = DynamoDBEventRepository(table)
    participants = DynamoDBParticipantRepository(table)
    draws = DynamoDBDrawRepository(table)
    service = DrawService(events, participants, InMemorySettingsRepository(), draws)
    original_put = table.put_item
    failed = False

    def fail_one_assignment(**kwargs):
        nonlocal failed
        if kwargs.get("Item", {}).get("entity_type") == "ASSIGNMENT" and not failed:
            failed = True
            raise RuntimeError("temporary assignment write failure")
        return original_put(**kwargs)

    monkeypatch.setattr(table, "put_item", fail_one_assignment)
    with pytest.raises(DrawPersistenceError):
        service.generate_draw("evt_draw", "organizer", 0)
    assert draws.get("evt_draw", 1) is None
    assert events.get("evt_draw").draw_version == 0

    monkeypatch.setattr(table, "put_item", original_put)
    assert service.generate_draw("evt_draw", "organizer", 0).draw_version == 1


def test_failed_recovery_publication_keeps_old_draw_and_membership_current(table):
    ids = add_event_and_members(table)
    events = DynamoDBEventRepository(table)
    participants = DynamoDBParticipantRepository(table)
    repo = DynamoDBDrawRepository(table)
    previous = make_draw("evt_draw", 1, ids)
    repo.save(previous)
    assert repo.publish_draw(previous, expected_version=0)
    assert repo.set_revealed("evt_draw", 1, True)
    replacement = make_draw("evt_draw", 2, ids[:2], revealed=True)
    repo.save(replacement)
    response = RecoveryResponse(
        event_id="evt_draw",
        participant_id=ids[2],
        scenario="already_revealed",
        previous_draw_version=1,
        draw_version=2,
        superseded_draw_version=1,
        active_participant_ids=ids[:2],
        active_participant_count=2,
        preserved_assignment_count=0,
        changed_assignment_count=2,
        changed_assignment_participant_ids=ids[:2],
        affected_participant_ids=ids,
        notification_recipient_ids=ids,
        previous_assignments_were_revealed=True,
        previously_disclosed_assignments_cannot_be_undone=True,
    )
    withdrawal = StoredWithdrawal("evt_draw", ids[2], "user2", 1, response)

    assert not repo.publish_recovery(
        replacement,
        expected_version=0,  # stale expected version forces a transaction conflict
        expected_status="revealed",
        participant_id=ids[2],
        withdrawal=withdrawal,
    )
    assert events.get("evt_draw").draw_version == 1
    assert events.get("evt_draw").status == "revealed"
    assert participants.get_by_user("evt_draw", "user2").status == "active"
    assert repo.get("evt_draw", 1).superseded_by_version is None
    assert repo.get("evt_draw", 2) is None
    assert repo.get_withdrawal("evt_draw", ids[2]) is None


def test_competing_recovery_publications_allow_only_one_commit(table):
    ids = add_event_and_members(table)
    repo_one = DynamoDBDrawRepository(table)
    previous = make_draw("evt_draw", 1, ids)
    repo_one.save(previous)
    assert repo_one.publish_draw(previous, expected_version=0)
    assert repo_one.set_revealed("evt_draw", 1, True)
    replacement = make_draw("evt_draw", 2, ids[:2], revealed=True)
    repo_one.save(replacement)
    response = RecoveryResponse(
        event_id="evt_draw",
        participant_id=ids[2],
        scenario="already_revealed",
        previous_draw_version=1,
        draw_version=2,
        superseded_draw_version=1,
        active_participant_ids=ids[:2],
        active_participant_count=2,
        preserved_assignment_count=0,
        changed_assignment_count=2,
        changed_assignment_participant_ids=ids[:2],
        affected_participant_ids=ids,
        notification_recipient_ids=ids,
        previous_assignments_were_revealed=True,
        previously_disclosed_assignments_cannot_be_undone=True,
    )
    withdrawal = StoredWithdrawal("evt_draw", ids[2], "user2", 1, response)

    first = DynamoDBDrawRepository(table).publish_recovery(
        replacement,
        expected_version=1,
        expected_status="revealed",
        participant_id=ids[2],
        withdrawal=withdrawal,
    )
    second = DynamoDBDrawRepository(table).publish_recovery(
        replacement,
        expected_version=1,
        expected_status="revealed",
        participant_id=ids[2],
        withdrawal=withdrawal,
    )
    assert sorted([first, second]) == [False, True]
    assert DynamoDBEventRepository(table).get("evt_draw").draw_version == 2
    assert DynamoDBParticipantRepository(table).get_by_user("evt_draw", "user2").status == "withdrawn"
    assert [item.draw_version for item in DynamoDBDrawRepository(table).list_history("evt_draw")] == [1, 2]


def test_staging_assignment_count_can_exceed_dynamodb_transaction_limit(table):
    ids = [f"participant-{index:03d}" for index in range(105)]
    # A minimal event row is sufficient for the guarded publication operation.
    now = datetime.now(timezone.utc)
    DynamoDBEventRepository(table).add(
        EventResponse(
            event_id="evt_large",
            name="Large draw",
            organizer_id="organizer",
            budget={"amount": "20.00", "currency": "INR"},
            join_deadline=now + timedelta(days=1),
            wishlist_deadline=now + timedelta(days=2),
            created_at=now,
            active_participant_count=len(ids),
        )
    )
    draw = make_draw("evt_large", 1, ids)
    repo = DynamoDBDrawRepository(table)
    repo.save(draw)
    assert repo.publish_draw(draw, expected_version=0)
    assert len(DynamoDBDrawRepository(table).get("evt_large", 1).assignment) == 105
