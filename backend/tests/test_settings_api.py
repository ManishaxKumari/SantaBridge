from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
)
from app.main import app
from app.matching import generate_assignment, validate_assignment
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.settings_repository import InMemorySettingsRepository


@pytest.fixture
def client():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    settings = InMemorySettingsRepository()
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_settings_repository] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def create_event(client, status="open"):
    now = datetime.now(timezone.utc)
    response = client.post(
        "/api/v1/events",
        json={
            "name": "Settings test event",
            "budget": {"amount": "30.00", "currency": "INR"},
            "join_deadline": (now + timedelta(days=1)).isoformat(),
            "wishlist_deadline": (now + timedelta(days=2)).isoformat(),
        },
    )
    assert response.status_code == 201
    event_id = response.json()["event_id"]
    if status != "open":
        repository = app.dependency_overrides[get_event_repository]()
        repository.add(repository.get(event_id).model_copy(update={"status": status}))
    return event_id


def join(client, event_id, user_id):
    response = client.post(
        f"/api/v1/events/{event_id}/join",
        json={"user_id": user_id, "display_name": user_id.title()},
    )
    assert response.status_code == 201
    return response.json()["participant_id"]


def test_preference_create_and_retrieval_are_private_to_participant(client):
    event_id = create_event(client)
    anirban = join(client, event_id, "anirban")
    rahul = join(client, event_id, "rahul")
    url = f"/api/v1/events/{event_id}/participants/me/preferences"

    saved = client.put(url, json={"user_id": "anirban", "preferred_giver_ids": [rahul]})
    read = client.get(url, params={"user_id": "anirban"})

    assert saved.status_code == 200
    assert saved.json()["participant_id"] == anirban
    assert saved.json()["preferred_giver_ids"] == [rahul]
    assert read.json() == saved.json()
    assert "user_id" not in read.json()
    assert client.get(url, params={"user_id": "rahul"}).json()["preferred_giver_ids"] == []


def test_preference_update_replaces_previous_values(client):
    event_id = create_event(client)
    join(client, event_id, "owner")
    giver_a = join(client, event_id, "giver-a")
    giver_b = join(client, event_id, "giver-b")
    url = f"/api/v1/events/{event_id}/participants/me/preferences"
    client.put(url, json={"user_id": "owner", "preferred_giver_ids": [giver_a]})

    response = client.put(url, json={"user_id": "owner", "preferred_giver_ids": [giver_b]})

    assert response.status_code == 200
    assert response.json()["preferred_giver_ids"] == [giver_b]


def test_restriction_update_and_retrieval(client):
    event_id = create_event(client)
    owner = join(client, event_id, "owner")
    forbidden_giver = join(client, event_id, "forbidden-giver")
    forbidden_recipient = join(client, event_id, "forbidden-recipient")
    url = f"/api/v1/events/{event_id}/participants/me/restrictions"
    payload = {
        "user_id": "owner",
        "forbidden_giver_ids": [forbidden_giver],
        "forbidden_recipient_ids": [forbidden_recipient],
    }

    saved = client.put(url, json=payload)
    read = client.get(url, params={"user_id": "owner"})

    assert saved.status_code == 200
    assert saved.json()["participant_id"] == owner
    assert read.json()["forbidden_giver_ids"] == [forbidden_giver]
    assert read.json()["forbidden_recipient_ids"] == [forbidden_recipient]


def test_restrictions_translate_to_giver_recipient_direction(client):
    event_id = create_event(client)
    anirban = join(client, event_id, "anirban")
    rahul = join(client, event_id, "rahul")
    manisha = join(client, event_id, "manisha")
    client.put(
        f"/api/v1/events/{event_id}/participants/me/restrictions",
        json={
            "user_id": "anirban",
            "forbidden_giver_ids": [rahul],
            "forbidden_recipient_ids": [manisha],
        },
    )

    service = app.dependency_overrides[get_settings_repository]()
    # Verify the persisted direction through the same service contract consumed by draw orchestration.
    from app.services.settings_service import SettingsService

    settings_service = SettingsService(
        app.dependency_overrides[get_event_repository](),
        app.dependency_overrides[get_participant_repository](),
        service,
    )
    forbidden, _ = settings_service.matching_inputs(event_id)

    assert (rahul, anirban) in forbidden
    assert (anirban, manisha) in forbidden


def test_soft_preference_never_reenables_forbidden_edge():
    people = ["anirban", "rahul", "manisha"]
    forbidden = [("rahul", "anirban")]
    assignment = generate_assignment(
        people,
        forbidden,
        preferred_givers={"anirban": ["rahul"]},
    )

    validate_assignment(people, assignment, forbidden)
    assert assignment["rahul"] != "anirban"


def test_unknown_event_returns_404(client):
    response = client.put(
        "/api/v1/events/missing/participants/me/preferences",
        json={"user_id": "owner", "preferred_giver_ids": []},
    )
    assert response.status_code == 404


def test_closed_event_rejects_settings_changes(client):
    event_id = create_event(client)
    join(client, event_id, "owner")
    repository = app.dependency_overrides[get_event_repository]()
    event = repository.get(event_id)
    repository.add(event.model_copy(update={"status": "closed"}))

    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/restrictions",
        json={"user_id": "owner", "forbidden_giver_ids": [], "forbidden_recipient_ids": []},
    )
    assert response.status_code == 409


def test_withdrawn_participant_cannot_manage_settings(client):
    event_id = create_event(client)
    join(client, event_id, "owner")
    client.post(
        f"/api/v1/events/{event_id}/participants/me/withdraw",
        json={"user_id": "owner"},
    )

    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/preferences",
        json={"user_id": "owner", "preferred_giver_ids": []},
    )
    assert response.status_code == 403


def test_cross_event_participant_reference_is_rejected(client):
    event_a = create_event(client)
    join(client, event_a, "owner")
    foreign_participant = join(client, event_a, "foreign")
    event_b = create_event(client)
    join(client, event_b, "owner")

    response = client.put(
        f"/api/v1/events/{event_b}/participants/me/preferences",
        json={"user_id": "owner", "preferred_giver_ids": [foreign_participant]},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "path,payload",
    [
        ("preferences", {"user_id": "owner", "preferred_giver_ids": ["p1", "p1"]}),
        ("restrictions", {"user_id": "owner", "forbidden_giver_ids": ["p1", "p1"], "forbidden_recipient_ids": []}),
    ],
)
def test_duplicate_referenced_participants_are_rejected(client, path, payload):
    event_id = create_event(client)
    join(client, event_id, "owner")
    join(client, event_id, "p1")

    response = client.put(f"/api/v1/events/{event_id}/participants/me/{path}", json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize(
    "path,payload",
    [
        ("preferences", {"user_id": "owner", "preferred_giver_ids": ["owner-id"]}),
        ("restrictions", {"user_id": "owner", "forbidden_giver_ids": ["owner-id"], "forbidden_recipient_ids": []}),
    ],
)
def test_self_references_are_rejected(client, path, payload):
    event_id = create_event(client)
    owner_id = join(client, event_id, "owner")
    payload[path == "preferences" and "preferred_giver_ids" or "forbidden_giver_ids"] = [owner_id]

    response = client.put(f"/api/v1/events/{event_id}/participants/me/{path}", json=payload)
    assert response.status_code == 422


def test_invalid_user_cannot_read_another_participants_settings(client):
    event_id = create_event(client)
    join(client, event_id, "owner")
    join(client, event_id, "other")

    response = client.get(
        f"/api/v1/events/{event_id}/participants/me/preferences",
        params={"user_id": "unrecognized"},
    )
    assert response.status_code == 403


def test_withdrawn_referenced_participant_is_rejected(client):
    event_id = create_event(client)
    join(client, event_id, "owner")
    withdrawn_id = join(client, event_id, "other")
    client.post(
        f"/api/v1/events/{event_id}/participants/me/withdraw",
        json={"user_id": "other"},
    )

    response = client.put(
        f"/api/v1/events/{event_id}/participants/me/preferences",
        json={"user_id": "owner", "preferred_giver_ids": [withdrawn_id]},
    )
    assert response.status_code == 422
