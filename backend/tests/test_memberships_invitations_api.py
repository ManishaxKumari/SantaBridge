from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_current_user_id,
    get_event_repository,
    get_invitation_repository,
    get_participant_repository,
    get_rate_limit_repository,
)
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.invitation_repository import InMemoryInvitationRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.rate_limit_repository import InMemoryRateLimitRepository


def event_payload():
    now = datetime.now(timezone.utc)
    return {
        "name": "Gift exchange",
        "budget": {"amount": "25.00", "currency": "INR"},
        "join_deadline": (now + timedelta(days=3)).isoformat(),
        "wishlist_deadline": (now + timedelta(days=4)).isoformat(),
    }


@pytest.fixture
def client():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    invitations = InMemoryInvitationRepository()
    rate_limits = InMemoryRateLimitRepository()
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_invitation_repository] = lambda: invitations
    app.dependency_overrides[get_rate_limit_repository] = lambda: rate_limits
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_membership_invitation_api_flow_and_organizer_authorization():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    invitations = InMemoryInvitationRepository()
    current = {"sub": "organizer-sub"}
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_invitation_repository] = lambda: invitations
    app.dependency_overrides[get_current_user_id] = lambda: current["sub"]

    try:
        with TestClient(app) as client:
            event = client.post("/api/v1/events", json=event_payload()).json()
            current["sub"] = "other-sub"
            forbidden = client.post(
                f"/api/v1/events/{event['event_id']}/invitations",
                json={"expires_in_hours": 24},
            )
            assert forbidden.status_code == 403

            current["sub"] = "organizer-sub"
            created = client.post(
                f"/api/v1/events/{event['event_id']}/invitations",
                json={"expires_in_hours": 24},
            )
            assert created.status_code == 201
            invite = created.json()
            assert len(invite["code"]) >= 32
            stored = invitations.get_by_digest(hashlib.sha256(invite["code"].encode()).hexdigest())
            assert stored is not None
            assert invite["code"] not in repr(stored)

            listed = client.get(f"/api/v1/events/{event['event_id']}/invitations")
            assert listed.status_code == 200
            invitation_summary = listed.json()["items"][0]
            assert invitation_summary["invitation_id"] == invite["invitation_id"]
            assert invitation_summary["status"] == "active"
            assert "created_at" in invitation_summary and "expires_at" in invitation_summary
            assert "code" not in invitation_summary
            assert "code_digest" not in invitation_summary
            assert hashlib.sha256(invite["code"].encode()).hexdigest() not in repr(listed.json())
            assert client.get("/api/v1/events/evt_missing/invitations").status_code == 404

            expired_at = datetime.now(timezone.utc) - timedelta(hours=1)
            expired_code = "expired-invitation-test-code-with-enough-length-123"
            invitations.create({
                "invitation_id": "inv_expired_list_test",
                "event_id": event["event_id"],
                "code_digest": hashlib.sha256(expired_code.encode()).hexdigest(),
                "created_by": "organizer-sub",
                "created_at": (expired_at - timedelta(hours=2)).isoformat(),
                "expires_at": expired_at.isoformat(),
                "expires_at_epoch": expired_at.timestamp(),
                "revoked": False,
            })
            summaries = client.get(
                f"/api/v1/events/{event['event_id']}/invitations"
            ).json()["items"]
            assert next(item for item in summaries if item["invitation_id"] == "inv_expired_list_test")["status"] == "expired"

            current["sub"] = "other-sub"
            assert client.get(f"/api/v1/events/{event['event_id']}/invitations").status_code == 403
            current["sub"] = "organizer-sub"

            current["sub"] = "member-sub"
            preview = client.post("/api/v1/invitations/resolve", json={"code": invite["code"]})
            assert preview.status_code == 200
            assert preview.json()["event_id"] == event["event_id"]
            joined = client.post(
                f"/api/v1/events/{event['event_id']}/join",
                json={"code": invite["code"], "display_name": "Asha"},
            )
            assert joined.status_code == 201
            assert "user_id" not in joined.json()

            own_events = client.get("/api/v1/events/me")
            assert own_events.status_code == 200
            assert len(own_events.json()["items"]) == 1
            assert own_events.json()["items"][0]["event_id"] == event["event_id"]
            assert own_events.json()["items"][0]["participant_id"] == joined.json()["participant_id"]

            # Organizer-owned events are present even if the organizer has not joined.
            current["sub"] = "organizer-sub"
            other_events = client.get("/api/v1/events/me?user_id=organizer-sub")
            assert len(other_events.json()["items"]) == 1
            assert other_events.json()["items"][0]["role"] == "organizer"
            assert other_events.json()["items"][0]["participant_id"] is None

            # The same event is represented once if its organizer also joins.
            own_join = client.post(
                f"/api/v1/events/{event['event_id']}/join",
                json={"code": invite["code"], "display_name": "Organizer"},
            )
            assert own_join.status_code == 201
            merged = client.get("/api/v1/events/me").json()["items"]
            assert len(merged) == 1
            assert merged[0]["role"] == "organizer_and_member"
            assert merged[0]["participant_id"] == own_join.json()["participant_id"]

            current["sub"] = "organizer-sub"
            revoked = client.delete(
                f"/api/v1/events/{event['event_id']}/invitations/{invite['invitation_id']}"
            )
            assert revoked.status_code == 200
            listed_after_revoke = client.get(
                f"/api/v1/events/{event['event_id']}/invitations"
            ).json()["items"]
            assert next(item for item in listed_after_revoke if item["invitation_id"] == invite["invitation_id"])["status"] == "revoked"
            current["sub"] = "new-user"
            assert client.post("/api/v1/invitations/resolve", json={"code": invite["code"]}).status_code == 404
            assert client.post(
                f"/api/v1/events/{event['event_id']}/join",
                json={"code": invite["code"], "display_name": "Late"},
            ).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_expired_invitation_is_rejected():
    from app.services.membership_service import InvitationService

    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    invitations = InMemoryInvitationRepository()
    service = InvitationService(events, participants, invitations)
    from app.services.event_service import EventService
    from app.schemas.events import EventCreate
    created = EventService(events).create_event(
        EventCreate(**event_payload()),
        "organizer",
    )
    code = "x" * 40
    now = datetime.now(timezone.utc)
    invitations.create({
        "invitation_id": "inv_expired", "event_id": created.event_id,
        "code_digest": hashlib.sha256(code.encode()).hexdigest(),
        "created_by": "organizer", "created_at": now.isoformat(),
        "expires_at": now.isoformat(), "expires_at_epoch": now.timestamp() - 1,
        "revoked": False,
    })
    from app.services.membership_service import InvitationNotFoundError
    import pytest
    with pytest.raises(InvitationNotFoundError):
        service.resolve(code)


def test_invitation_creation_is_rate_limited(client):
    event = client.post("/api/v1/events", json=event_payload()).json()
    url = f"/api/v1/events/{event['event_id']}/invitations"
    for _ in range(5):
        assert client.post(url, json={"expires_in_hours": 24}).status_code == 201
    limited = client.post(url, json={"expires_in_hours": 24})
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    assert limited.json()["detail"]["code"] == "invitation_rate_limited"
