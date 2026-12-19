from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_draw_repository,
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
)
from app.main import app
from app.repositories.draw_repository import InMemoryDrawRepository, StoredDraw
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.settings_repository import InMemorySettingsRepository


@pytest.fixture
def stores():
    values = {
        "events": InMemoryEventRepository(),
        "participants": InMemoryParticipantRepository(),
        "settings": InMemorySettingsRepository(),
        "draws": InMemoryDrawRepository(),
    }
    app.dependency_overrides[get_event_repository] = lambda: values["events"]
    app.dependency_overrides[get_participant_repository] = lambda: values["participants"]
    app.dependency_overrides[get_settings_repository] = lambda: values["settings"]
    app.dependency_overrides[get_draw_repository] = lambda: values["draws"]
    with TestClient(app) as client:
        yield client, values
    app.dependency_overrides.clear()


def create_event(client):
    now = datetime.now(timezone.utc)
    response = client.post(
        "/api/v1/events",
        json={
            "name": "Recovery test event",
            "budget": {"amount": "30.00", "currency": "INR"},
            "join_deadline": (now + timedelta(days=1)).isoformat(),
            "wishlist_deadline": (now + timedelta(days=2)).isoformat(),
        },
    )
    assert response.status_code == 201
    return response.json()["event_id"]


def join(client, event_id, user_id):
    response = client.post(
        f"/api/v1/events/{event_id}/join",
        json={"user_id": user_id, "display_name": f"Name {user_id}"},
    )
    assert response.status_code == 201
    return response.json()["participant_id"]


def setup_draw(client, users=("a", "b", "c", "d")):
    event_id = create_event(client)
    participant_ids = {user_id: join(client, event_id, user_id) for user_id in users}
    response = client.post(
        f"/api/v1/events/{event_id}/draws",
        json={"expected_draw_version": 0},
    )
    assert response.status_code == 201
    return event_id, participant_ids


def reveal(client, event_id):
    return client.post(
        f"/api/v1/events/{event_id}/draws/1/reveal",
        json={"expected_draw_version": 1},
    )


def withdraw(client, event_id, user_id, version=1):
    return client.post(
        f"/api/v1/events/{event_id}/participants/me/withdraw",
        json={"user_id": user_id, "expected_draw_version": version},
    )


def test_unrevealed_withdrawal_creates_new_draw_and_supersedes_old_version(stores):
    client, values = stores
    event_id, participants = setup_draw(client)
    old_draw = values["draws"].get(event_id, 1)
    original_assignment = dict(old_draw.assignment)

    response = withdraw(client, event_id, "d")

    assert response.status_code == 200
    body = response.json()
    assert body["scenario"] == "drawn_unrevealed"
    assert body["previous_draw_version"] == 1
    assert body["draw_version"] == 2
    assert body["superseded_draw_version"] == 1
    assert body["previous_assignments_were_revealed"] is False
    assert body["previously_disclosed_assignments_cannot_be_undone"] is False
    assert values["events"].get(event_id).status == "drawn"
    assert values["events"].get(event_id).draw_version == 2
    assert values["participants"].get_by_user(event_id, "d").status == "withdrawn"
    assert values["draws"].get(event_id, 1).assignment == original_assignment
    assert values["draws"].get(event_id, 1).superseded_by_version == 2
    new_draw = values["draws"].get(event_id, 2)
    assert new_draw is not None and not new_draw.revealed
    assert participants["d"] not in new_draw.assignment
    assert participants["d"] not in new_draw.assignment.values()


def test_revealed_withdrawal_uses_minimum_change_and_keeps_event_revealed(stores):
    client, values = stores
    event_id, participants = setup_draw(client)
    generated = values["draws"].get(event_id, 1)
    cycle = {
        participants["a"]: participants["b"],
        participants["b"]: participants["c"],
        participants["c"]: participants["d"],
        participants["d"]: participants["a"],
    }
    values["draws"].delete(event_id, 1)
    values["draws"].save(
        StoredDraw(
            event_id=event_id,
            draw_version=1,
            participant_ids=generated.participant_ids,
            forbidden_pairs=generated.forbidden_pairs,
            assignment=cycle,
            generated_at=generated.generated_at,
        )
    )
    assert reveal(client, event_id).status_code == 200
    old_assignment = dict(cycle)

    response = withdraw(client, event_id, "d")

    assert response.status_code == 200
    body = response.json()
    assert body["scenario"] == "already_revealed"
    assert body["previous_assignments_were_revealed"] is True
    assert body["previously_disclosed_assignments_cannot_be_undone"] is True
    assert values["events"].get(event_id).status == "revealed"
    assert values["events"].get(event_id).draw_version == 2
    assert values["draws"].get(event_id, 1).revealed is True
    assert values["draws"].get(event_id, 1).superseded_by_version == 2
    updated = values["draws"].get(event_id, 2)
    assert updated.revealed is True
    assert participants["d"] not in updated.assignment
    assert participants["d"] not in updated.assignment.values()
    assert body["preserved_assignment_count"] == 2
    assert body["changed_assignment_count"] == 1
    assert body["changed_assignment_participant_ids"] == [
        participant_id
        for participant_id, old_recipient in old_assignment.items()
        if participant_id != participants["d"]
        and updated.assignment[participant_id] != old_recipient
    ]


def test_post_reveal_assignment_retrieval_uses_new_version_and_withdrawn_user_is_denied(stores):
    client, values = stores
    event_id, participants = setup_draw(client)
    assert reveal(client, event_id).status_code == 200
    response = withdraw(client, event_id, "d")
    assert response.status_code == 200

    withdrawn_lookup = client.get(
        f"/api/v1/events/{event_id}/assignments/me", params={"user_id": "d"}
    )
    active_lookup = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "a", "draw_version": 1},
    )

    assert withdrawn_lookup.status_code == 403
    assert active_lookup.status_code == 200
    assert active_lookup.json()["draw_version"] == 2
    assert active_lookup.json()["recipient"]["participant_id"] == values["draws"].get(
        event_id, 2
    ).assignment[participants["a"]]


def test_withdrawal_respects_existing_hard_restriction(stores):
    client, values = stores
    event_id = create_event(client)
    participants = {user_id: join(client, event_id, user_id) for user_id in ("a", "b", "c", "d")}
    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/restrictions",
        json={
            "user_id": "a",
            "forbidden_giver_ids": [],
            "forbidden_recipient_ids": [participants["b"]],
        },
    )
    assert response.status_code == 200
    assert client.post(
        f"/api/v1/events/{event_id}/draws", json={"expected_draw_version": 0}
    ).status_code == 201
    assert reveal(client, event_id).status_code == 200

    result = withdraw(client, event_id, "d")

    assert result.status_code == 200
    assignment = values["draws"].get(event_id, 2).assignment
    assert assignment[participants["a"]] != participants["b"]


def test_unrevealed_recovery_considers_soft_preferences(stores):
    client, values = stores
    event_id = create_event(client)
    participants = {user_id: join(client, event_id, user_id) for user_id in ("a", "b", "c", "d")}
    pref = client.put(
        f"/api/v1/events/{event_id}/participants/me/preferences",
        json={"user_id": "a", "preferred_giver_ids": [participants["b"]]},
    )
    assert pref.status_code == 200
    assert client.post(
        f"/api/v1/events/{event_id}/draws", json={"expected_draw_version": 0}
    ).status_code == 201

    response = withdraw(client, event_id, "d")

    assert response.status_code == 200
    assignment = values["draws"].get(event_id, 2).assignment
    assert assignment[participants["b"]] == participants["a"]


def test_impossible_recovery_is_structured_and_leaves_state_unchanged(stores):
    client, values = stores
    event_id = create_event(client)
    participants = {user_id: join(client, event_id, user_id) for user_id in ("a", "b", "c", "d")}
    restricted = client.put(
        f"/api/v1/events/{event_id}/participants/me/restrictions",
        json={
            "user_id": "a",
            "forbidden_giver_ids": [],
            "forbidden_recipient_ids": [participants["b"], participants["c"]],
        },
    )
    assert restricted.status_code == 200
    assert client.post(
        f"/api/v1/events/{event_id}/draws", json={"expected_draw_version": 0}
    ).status_code == 201
    previous = values["draws"].get(event_id, 1)

    response = withdraw(client, event_id, "d")

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "recovery_impossible"
    assert values["events"].get(event_id).draw_version == 1
    assert values["events"].get(event_id).status == "drawn"
    assert values["participants"].get_by_user(event_id, "d").status == "active"
    assert values["draws"].get(event_id, 1).superseded_by_version is None
    assert values["draws"].get(event_id, 1).assignment == previous.assignment


def test_insufficient_remaining_participants_returns_structured_error(stores):
    client, values = stores
    event_id, _ = setup_draw(client, users=("a", "b"))

    response = withdraw(client, event_id, "b")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "insufficient_participants"
    assert values["participants"].get_by_user(event_id, "b").status == "active"
    assert values["events"].get(event_id).draw_version == 1


def test_repeated_withdrawal_is_idempotent_and_does_not_create_another_version(stores):
    client, values = stores
    event_id, _ = setup_draw(client)

    first = withdraw(client, event_id, "d")
    repeated = withdraw(client, event_id, "d")

    assert first.status_code == repeated.status_code == 200
    assert repeated.json() == first.json()
    assert values["events"].get(event_id).draw_version == 2
    assert values["events"].get(event_id).active_participant_count == 3
    assert values["draws"].get(event_id, 3) is None


def test_stale_recovery_request_does_not_change_draw(stores):
    client, values = stores
    event_id, _ = setup_draw(client)

    response = withdraw(client, event_id, "d", version=0)

    assert response.status_code == 409
    assert values["events"].get(event_id).draw_version == 1
    assert values["participants"].get_by_user(event_id, "d").status == "active"


def test_recovery_response_contains_only_safe_metadata(stores):
    client, _ = stores
    event_id, _ = setup_draw(client)
    assert reveal(client, event_id).status_code == 200

    response = withdraw(client, event_id, "d")

    assert response.status_code == 200
    body = response.json()
    assert "assignment" not in body
    assert "new_assignment" not in body
    assert "recipient" not in body
    assert "Name d" not in response.text
    assert all(isinstance(value, str) for value in body["notification_recipient_ids"])
