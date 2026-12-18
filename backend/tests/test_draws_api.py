from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_current_user_id,
    get_draw_repository,
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
)
from app.main import app
from app.repositories.draw_repository import InMemoryDrawRepository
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
            "name": "Draw test event",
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
        json={"user_id": user_id, "display_name": user_id.title()},
    )
    assert response.status_code == 201
    return response.json()["participant_id"]


def draw(client, event_id, version=0):
    return client.post(
        f"/api/v1/events/{event_id}/draws",
        json={"expected_draw_version": version},
    )


def test_successful_draw_persists_internal_assignment_and_returns_metadata_only(stores):
    client, values = stores
    event_id = create_event(client)
    join(client, event_id, "anirban")
    join(client, event_id, "rahul")

    response = draw(client, event_id)

    assert response.status_code == 201
    body = response.json()
    assert body["event_id"] == event_id
    assert body["draw_version"] == 1
    assert body["status"] == "drawn"
    assert body["participant_count"] == 2
    assert body["reveal_eligible"] is True
    assert set(body) == {
        "event_id", "draw_version", "status", "participant_count",
        "reveal_eligible", "generated_at",
    }
    saved = values["draws"].get(event_id, 1)
    assert saved is not None
    assert len(saved.assignment) == 2
    event = values["events"].get(event_id)
    assert (event.status, event.draw_version) == ("drawn", 1)


def test_impossible_matching_returns_structured_422_without_persisting(stores):
    client, values = stores
    event_id = create_event(client)
    first = join(client, event_id, "first")
    second = join(client, event_id, "second")
    url = f"/api/v1/events/{event_id}/participants/me/restrictions"
    assert client.put(
        url,
        json={"user_id": "first", "forbidden_giver_ids": [], "forbidden_recipient_ids": [second]},
    ).status_code == 200
    assert client.put(
        url,
        json={"user_id": "second", "forbidden_giver_ids": [], "forbidden_recipient_ids": [first]},
    ).status_code == 200

    response = draw(client, event_id)

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "matching_failed"
    assert values["draws"].get(event_id, 1) is None
    assert values["events"].get(event_id).draw_version == 0
    assert values["events"].get(event_id).status == "open"


def test_insufficient_active_participants_returns_409(stores):
    client, _ = stores
    event_id = create_event(client)
    join(client, event_id, "only-one")

    response = draw(client, event_id)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "insufficient_participants"


def test_draw_rejects_invalid_event_state(stores):
    client, values = stores
    event_id = create_event(client)
    join(client, event_id, "one")
    join(client, event_id, "two")
    event = values["events"].get(event_id)
    values["events"].add(event.model_copy(update={"status": "closed"}))

    response = draw(client, event_id)

    assert response.status_code == 409
    assert values["events"].get(event_id).draw_version == 0


def test_hard_restriction_is_applied_to_generated_draw(stores):
    client, values = stores
    event_id = create_event(client)
    owner = join(client, event_id, "owner")
    target = join(client, event_id, "target")
    join(client, event_id, "third")
    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/restrictions",
        json={
            "user_id": "owner",
            "forbidden_giver_ids": [],
            "forbidden_recipient_ids": [target],
        },
    )
    assert response.status_code == 200

    assert draw(client, event_id).status_code == 201
    assignment = values["draws"].get(event_id, 1).assignment

    assert assignment[owner] != target


def test_soft_preference_is_included_in_generated_draw(stores):
    client, values = stores
    event_id = create_event(client)
    receiver = join(client, event_id, "receiver")
    preferred_giver = join(client, event_id, "giver")
    join(client, event_id, "third")
    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/preferences",
        json={"user_id": "receiver", "preferred_giver_ids": [preferred_giver]},
    )
    assert response.status_code == 200

    assert draw(client, event_id).status_code == 201
    assignment = values["draws"].get(event_id, 1).assignment

    assert assignment[preferred_giver] == receiver


def test_draw_version_is_checked_and_incremented(stores):
    client, values = stores
    event_id = create_event(client)
    join(client, event_id, "one")
    join(client, event_id, "two")

    stale = draw(client, event_id, version=1)
    assert stale.status_code == 409
    assert values["events"].get(event_id).draw_version == 0

    created = draw(client, event_id, version=0)
    assert created.status_code == 201
    assert created.json()["draw_version"] == 1
    repeated = draw(client, event_id, version=1)
    assert repeated.status_code == 409
    assert values["events"].get(event_id).draw_version == 1


def test_only_organizer_can_generate_draw(stores):
    client, _ = stores
    event_id = create_event(client)
    join(client, event_id, "one")
    join(client, event_id, "two")
    app.dependency_overrides[get_current_user_id] = lambda: "participant-user"

    response = draw(client, event_id)

    assert response.status_code == 403
