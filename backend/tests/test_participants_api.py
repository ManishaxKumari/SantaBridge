from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_event_repository, get_invitation_repository, get_participant_repository
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.invitation_repository import InMemoryInvitationRepository
from conftest import create_test_invitation


@pytest.fixture
def client():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    invitations = InMemoryInvitationRepository()
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_invitation_repository] = lambda: invitations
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


def join_event(client, event_id, payload):
    code = create_test_invitation(client, event_id)
    return client.post(
        f"/api/v1/events/{event_id}/join",
        params={"user_id": payload["user_id"]},
        json={"code": code, "display_name": payload["display_name"]},
    )


def test_successful_join_creates_participant_and_updates_active_count(client):
    event = create_event(client)

    response = join_event(client, event["event_id"], join_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["participant_id"].startswith("par_")
    assert body["event_id"] == event["event_id"]
    assert body["display_name"] == "Alex"
    assert body["status"] == "active"
    assert "user_id" not in body
    assert client.get(f"/api/v1/events/{event['event_id']}").json()["active_participant_count"] == 1


def test_joining_nonexistent_event_returns_404(client):
    response = client.post("/api/v1/events/evt_missing/join", json={"code": "x" * 40, "display_name": "Alex"})
    assert response.status_code == 404


def test_joining_closed_event_returns_409(client):
    event = create_event(client)
    code = create_test_invitation(client, event["event_id"])
    repository = app.dependency_overrides[get_event_repository]()
    current = repository.get(event["event_id"])
    repository.add(current.model_copy(update={"status": "closed"}))

    response = client.post(f"/api/v1/events/{event['event_id']}/join", json={"code": code, "display_name": "Alex"})

    assert response.status_code == 409


def test_joining_after_deadline_returns_410(client):
    event = create_event(client, event_payload(datetime.now(timezone.utc) - timedelta(seconds=1)))
    code = "test-invitation-code-with-sufficient-entropy-123456"
    now = datetime.now(timezone.utc)
    app.dependency_overrides[get_invitation_repository]().create({
        "invitation_id": "inv_deadline_test",
        "event_id": event["event_id"],
        "code_digest": hashlib.sha256(code.encode()).hexdigest(),
        "created_by": "local-organizer",
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
        "expires_at_epoch": (now + timedelta(hours=1)).timestamp(),
        "revoked": False,
    })
    response = client.post(
        f"/api/v1/events/{event['event_id']}/join",
        params={"user_id": "user-1"},
        json={"code": code, "display_name": "Alex"},
    )

    assert response.status_code == 410


def test_duplicate_joining_returns_409(client):
    event = create_event(client)
    url = f"/api/v1/events/{event['event_id']}/join"
    code = create_test_invitation(client, event["event_id"])
    assert client.post(url, params={"user_id": "user-1"}, json={"code": code, "display_name": "Alex"}).status_code == 201

    response = client.post(url, params={"user_id": "user-1"}, json={"code": code, "display_name": "Alex"})

    assert response.status_code == 409
    assert client.get(f"/api/v1/events/{event['event_id']}").json()["active_participant_count"] == 1


def test_participant_list_returns_roster_fields_without_user_id(client):
    event = create_event(client)
    join_event(client, event["event_id"], join_payload())
    join_event(client, event["event_id"], join_payload("user-2", "Blair"))

    response = client.get(f"/api/v1/events/{event['event_id']}/participants")

    assert response.status_code == 200
    assert [item["display_name"] for item in response.json()["items"]] == ["Alex", "Blair"]
    assert all(set(item) == {"participant_id", "event_id", "display_name", "status", "joined_at"}
               for item in response.json()["items"])


def test_withdrawal_before_draw_marks_inactive_and_updates_count(client):
    event = create_event(client)
    join_event(client, event["event_id"], join_payload())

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
    join_event(client, event["event_id"], join_payload())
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
