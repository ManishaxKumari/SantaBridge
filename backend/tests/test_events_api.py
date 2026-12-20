from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_event_repository
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.api.dependencies import get_event_service
from app.services.event_service import EventService


@pytest.fixture
def client():
    repository = InMemoryEventRepository()
    app.dependency_overrides[get_event_repository] = lambda: repository
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def valid_payload():
    return {
        "name": "Winter gift exchange",
        "budget": {"amount": "30.00", "currency": "USD"},
        "join_deadline": "2026-12-10T23:59:00Z",
        "wishlist_deadline": "2026-12-15T23:59:00Z",
    }


def test_create_event_returns_server_generated_fields(client):
    response = client.post("/api/v1/events", json=valid_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["event_id"].startswith("evt_")
    assert body["organizer_id"] == "local-organizer"
    assert body["name"] == "Winter gift exchange"
    assert body["budget"] == {"amount": "30.00", "currency": "USD"}
    assert body["status"] == "open"
    assert body["draw_version"] == 0
    created_at = datetime.fromisoformat(body["created_at"].replace("Z", "+00:00"))
    assert created_at.tzinfo == timezone.utc


@pytest.mark.parametrize("name", ["", "   "])
def test_create_event_rejects_empty_name(client, name):
    payload = valid_payload()
    payload["name"] = name

    response = client.post("/api/v1/events", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize("amount", ["0", "-1", "not-a-number"])
def test_create_event_rejects_invalid_or_non_positive_budget(client, amount):
    payload = valid_payload()
    payload["budget"]["amount"] = amount

    response = client.post("/api/v1/events", json=payload)

    assert response.status_code == 422


def test_create_event_rejects_invalid_deadline(client):
    payload = valid_payload()
    payload["join_deadline"] = "not-a-date"

    response = client.post("/api/v1/events", json=payload)

    assert response.status_code == 422


def test_get_event_returns_created_event(client):
    created = client.post("/api/v1/events", json=valid_payload()).json()

    response = client.get(f"/api/v1/events/{created['event_id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_get_unknown_event_returns_404(client):
    response = client.get("/api/v1/events/evt_missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "Event not found."


def test_invitee_can_fetch_minimal_event_preview_before_joining(client):
    created = client.post("/api/v1/events", json=valid_payload()).json()

    response = client.get(
        f"/api/v1/events/{created['event_id']}/invite?user_id=invitee-sub"
    )

    assert response.status_code == 200
    assert response.json() == {
        "event_id": created["event_id"],
        "name": created["name"],
        "budget": created["budget"],
        "join_deadline": created["join_deadline"],
        "status": "open",
        "active_participant_count": 0,
    }
    assert "organizer_id" not in response.json()
    assert "draw_version" not in response.json()
    assert "wishlist_deadline" not in response.json()


def test_invite_preview_for_unknown_event_returns_404(client):
    response = client.get("/api/v1/events/evt_missing/invite")

    assert response.status_code == 404


def test_event_is_not_persisted_if_deadline_schedule_cannot_be_created():
    repository = InMemoryEventRepository()

    class FailingScheduler:
        def schedule_event(self, _event):
            raise RuntimeError("scheduler unavailable")

    app.dependency_overrides[get_event_service] = lambda: EventService(repository, FailingScheduler())
    try:
        with TestClient(app) as test_client:
            response = test_client.post("/api/v1/events", json=valid_payload())
        assert response.status_code == 503
        assert repository.list_by_organizer("local-organizer") == []
    finally:
        app.dependency_overrides.clear()
