from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_event_repository, get_participant_repository
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository


@pytest.fixture
def client():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def event_payload(join_deadline=None):
    now = datetime.now(timezone.utc)
    return {
        "name": "Participant test event",
        "budget": {"amount": "25.00", "currency": "USD"},
        "join_deadline": (join_deadline or now + timedelta(days=2)).isoformat(),
        "wishlist_deadline": (now + timedelta(days=4)).isoformat(),
    }


def create_event(client, payload=None):
    response = client.post("/api/v1/events", json=payload or event_payload())
    assert response.status_code == 201
    return response.json()


def join_payload(user_id="user-1", display_name="Alex"):
    return {"user_id": user_id, "display_name": display_name}


def test_successful_join_creates_participant_and_updates_active_count(client):
    event = create_event(client)

    response = client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["participant_id"].startswith("par_")
    assert body["event_id"] == event["event_id"]
    assert body["display_name"] == "Alex"
    assert body["status"] == "active"
    assert "user_id" not in body
    assert client.get(f"/api/v1/events/{event['event_id']}").json()["active_participant_count"] == 1


def test_joining_nonexistent_event_returns_404(client):
    response = client.post("/api/v1/events/evt_missing/join", json=join_payload())
    assert response.status_code == 404


def test_joining_closed_event_returns_409(client):
    event = create_event(client)
    repository = app.dependency_overrides[get_event_repository]()
    current = repository.get(event["event_id"])
    repository.add(current.model_copy(update={"status": "closed"}))

    response = client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())

    assert response.status_code == 409


def test_joining_after_deadline_returns_410(client):
    event = create_event(client, event_payload(datetime.now(timezone.utc) - timedelta(seconds=1)))

    response = client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())

    assert response.status_code == 410


def test_duplicate_joining_returns_409(client):
    event = create_event(client)
    url = f"/api/v1/events/{event['event_id']}/join"
    assert client.post(url, json=join_payload()).status_code == 201

    response = client.post(url, json=join_payload())

    assert response.status_code == 409
    assert client.get(f"/api/v1/events/{event['event_id']}").json()["active_participant_count"] == 1


def test_participant_list_returns_roster_fields_without_user_id(client):
    event = create_event(client)
    client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())
    client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload("user-2", "Blair"))

    response = client.get(f"/api/v1/events/{event['event_id']}/participants")

    assert response.status_code == 200
    assert [item["display_name"] for item in response.json()["items"]] == ["Alex", "Blair"]
    assert all(set(item) == {"participant_id", "event_id", "display_name", "status", "joined_at"}
               for item in response.json()["items"])


def test_withdrawal_before_draw_marks_inactive_and_updates_count(client):
    event = create_event(client)
    client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())

    response = client.post(
        f"/api/v1/events/{event['event_id']}/participants/me/withdraw",
        json={"user_id": "user-1"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "withdrawn"
    assert response.json()["active_participant_count"] == 0
    assert client.get(f"/api/v1/events/{event['event_id']}").json()["active_participant_count"] == 0


@pytest.mark.parametrize("status,version", [("drawn", 1), ("revealed", 1)])
def test_withdrawal_after_draw_is_rejected_without_changing_participant(client, status, version):
    event = create_event(client)
    client.post(f"/api/v1/events/{event['event_id']}/join", json=join_payload())
    repository = app.dependency_overrides[get_event_repository]()
    current = repository.get(event["event_id"])
    repository.add(current.model_copy(update={"status": status, "draw_version": version}))

    response = client.post(
        f"/api/v1/events/{event['event_id']}/participants/me/withdraw",
        json={"user_id": "user-1"},
    )

    assert response.status_code == 409
    roster = client.get(f"/api/v1/events/{event['event_id']}/participants").json()["items"]
    assert roster[0]["status"] == "active"
    assert repository.get(event["event_id"]).active_participant_count == 1
