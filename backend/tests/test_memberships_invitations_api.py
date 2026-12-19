from datetime import datetime, timedelta, timezone
import hashlib

from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_current_user_id,
    get_event_repository,
    get_invitation_repository,
    get_participant_repository,
)
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.invitation_repository import InMemoryInvitationRepository
from app.repositories.participant_repository import InMemoryParticipantRepository


def event_payload():
    now = datetime.now(timezone.utc)
    return {
        "name": "Gift exchange",
        "budget": {"amount": "25.00", "currency": "INR"},
        "join_deadline": (now + timedelta(days=3)).isoformat(),
        "wishlist_deadline": (now + timedelta(days=4)).isoformat(),
    }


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

            # A client-supplied user_id never chooses whose memberships are returned.
            current["sub"] = "organizer-sub"
            other_events = client.get("/api/v1/events/me?user_id=organizer-sub")
            assert other_events.json()["items"] == []

            current["sub"] = "organizer-sub"
            revoked = client.delete(
                f"/api/v1/events/{event['event_id']}/invitations/{invite['invitation_id']}"
            )
            assert revoked.status_code == 200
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
