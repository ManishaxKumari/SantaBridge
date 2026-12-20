from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_draw_repository,
    get_event_repository,
    get_participant_repository,
    get_private_repository,
    get_settings_repository,
)
from app.core.auth import VerifiedCognitoIdentity, get_verified_cognito_identity
from app.main import app
from app.repositories.draw_repository import InMemoryDrawRepository
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.private_repository import InMemoryPrivateRepository
from app.repositories.settings_repository import InMemorySettingsRepository
from app.schemas.events import EventResponse
from app.schemas.participants import ParticipantResponse
from app.services.draw_service import DrawService


@pytest.fixture
def private_api():
    events = InMemoryEventRepository()
    participants = InMemoryParticipantRepository()
    private = InMemoryPrivateRepository()
    settings = InMemorySettingsRepository()
    draws = InMemoryDrawRepository()
    event_id = "evt_private_api"
    now = datetime.now(timezone.utc)
    events.add(EventResponse(
        event_id=event_id,
        name="Private data event",
        organizer_id="organizer-sub",
        budget={"amount": "1000.00", "currency": "INR"},
        join_deadline=now + timedelta(days=2),
        wishlist_deadline=now + timedelta(days=3),
        created_at=now,
        active_participant_count=3,
    ))
    for participant_id, subject in (
        ("participant-a", "user-a"),
        ("participant-b", "user-b"),
        ("participant-c", "user-c"),
    ):
        participants.add(ParticipantResponse(
            participant_id=participant_id,
            event_id=event_id,
            display_name=participant_id,
            status="active",
            joined_at=now,
        ), subject)

    current = {"subject": "user-a", "email": "a@example.test"}

    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_private_repository] = lambda: private
    app.dependency_overrides[get_settings_repository] = lambda: settings
    app.dependency_overrides[get_draw_repository] = lambda: draws
    app.dependency_overrides[get_verified_cognito_identity] = lambda: VerifiedCognitoIdentity(
        current["subject"], current["email"], True
    )
    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "current": current,
                "events": events,
                "participants": participants,
                "private": private,
                "settings": settings,
                "draws": draws,
                "event_id": event_id,
            }
    finally:
        app.dependency_overrides.clear()


def _profile(client, full_name="Asha", mobile_number="+919876543210"):
    return client.put("/api/v1/users/me/profile", json={
        "full_name": full_name,
        "mobile_number": mobile_number,
    })


def _address(client, label="Home", city="Kolkata", default=True):
    return client.post("/api/v1/users/me/addresses", json={
        "label": label,
        "recipient_name": "Asha Banerjee",
        "address_lines": ["10 Example Road", "Flat 2"],
        "city": city,
        "state": "West Bengal",
        "postal_code": "700001",
        "country_code": "IN",
        "is_default": default,
    })


def test_profile_uses_verified_cognito_email_and_detects_onboarding(private_api):
    client = private_api["client"]
    before = client.get("/api/v1/users/me/profile")
    assert before.status_code == 200
    assert before.json()["email"] == "a@example.test"
    assert before.json()["email_verified"] is True
    assert before.json()["onboarding_required"] is True

    invalid = client.put("/api/v1/users/me/profile", json={
        "full_name": "Asha", "mobile_number": "+919876543210", "email": "spoof@example.test"
    })
    assert invalid.status_code == 422

    saved = _profile(client)
    assert saved.status_code == 200
    assert saved.json()["email"] == "a@example.test"
    assert saved.json()["mobile_verified"] is False
    assert saved.json()["onboarding_complete"] is True
    assert saved.json()["onboarding_required"] is False


def test_address_crud_is_owner_scoped_and_validated(private_api):
    client = private_api["client"]
    _profile(client)
    created = _address(client)
    assert created.status_code == 201
    address = created.json()
    assert address["version"] == 1
    assert address["is_default"] is True
    assert client.get("/api/v1/users/me/addresses").json()["items"] == [address]

    private_api["current"].update(subject="user-b", email="b@example.test")
    assert _profile(client, "Bala", "+919876500002").status_code == 200
    assert client.get("/api/v1/users/me/addresses").json()["items"] == []
    assert client.put(f"/api/v1/users/me/addresses/{address['address_id']}", json={
        "label": "Home", "recipient_name": "Asha", "address_lines": ["Other"],
        "city": "Delhi", "state": "Delhi", "postal_code": "110001",
        "country_code": "IN", "is_default": True, "expected_version": 1,
    }).status_code == 404
    private_api["current"].update(subject="user-a", email="a@example.test")

    updated = client.put(f"/api/v1/users/me/addresses/{address['address_id']}", json={
        "label": "Home", "recipient_name": "Asha Banerjee", "address_lines": ["10 Example Road"],
        "city": "Delhi", "state": "Delhi", "postal_code": "110001",
        "country_code": "IN", "is_default": True, "expected_version": 1,
    })
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["city"] == "Delhi"

    bad = _address(client, city="Mumbai")
    assert bad.status_code == 201
    malformed = client.put(f"/api/v1/users/me/addresses/{address['address_id']}", json={
        "label": "Home", "recipient_name": "Asha", "address_lines": [],
        "city": "Delhi", "state": "Delhi", "postal_code": "110001",
        "country_code": "India", "is_default": True, "expected_version": 1,
    })
    assert malformed.status_code == 422


def test_event_privacy_defaults_false_phone_contact_is_unverified_and_consent_revokes(private_api):
    client = private_api["client"]
    event_id = private_api["event_id"]
    _profile(client)
    address = _address(client).json()
    default = client.get(f"/api/v1/events/{event_id}/participants/me/privacy")
    assert default.status_code == 200
    assert default.json()["share_phone"] is False
    assert default.json()["share_address"] is False

    enabled = client.put(f"/api/v1/events/{event_id}/participants/me/privacy", json={
        "share_phone": True,
        "share_address": True,
        "selected_address_id": address["address_id"],
        "expected_revision": 0,
    })
    assert enabled.status_code == 200
    assert enabled.json()["revision"] == 1
    assert enabled.json()["consent_address_version"] == address["version"]

    private_api["current"].update(subject="user-b", email="b@example.test")
    contact = client.get(f"/api/v1/events/{event_id}/participants/participant-a/contact")
    assert contact.status_code == 200
    assert contact.json()["mobile_number"] == "+919876543210"
    assert contact.json()["mobile_verified"] is False

    private_api["current"].update(subject="outside", email="outside@example.test")
    denied = client.get(f"/api/v1/events/{event_id}/participants/participant-a/contact")
    assert denied.status_code == 403

    private_api["current"].update(subject="user-a", email="a@example.test")
    changed_address = client.put(f"/api/v1/users/me/addresses/{address['address_id']}", json={
        "label": "Home", "recipient_name": "Asha", "address_lines": ["New address"],
        "city": "Kolkata", "state": "West Bengal", "postal_code": "700001",
        "country_code": "IN", "is_default": True, "expected_version": 1,
    })
    assert changed_address.status_code == 200
    stale = client.get(f"/api/v1/events/{event_id}/participants/me/privacy").json()
    assert stale["share_address"] is False
    assert stale["selected_address_id"] is None
    assert client.delete(f"/api/v1/users/me/addresses/{address['address_id']}").status_code == 409

    revoked = client.put(f"/api/v1/events/{event_id}/participants/me/privacy", json={
        "share_phone": False,
        "share_address": False,
        "selected_address_id": None,
        "expected_revision": 1,
    })
    assert revoked.status_code == 200
    assert revoked.json()["share_phone"] is False
    assert client.delete(f"/api/v1/users/me/addresses/{address['address_id']}").status_code == 204


def test_privacy_requires_active_membership_and_same_event(private_api):
    client = private_api["client"]
    private_api["current"].update(subject="organizer-sub", email="owner@example.test")
    assert client.get(
        f"/api/v1/events/{private_api['event_id']}/participants/me/privacy"
    ).status_code == 403

    private_api["current"].update(subject="user-a", email="a@example.test")
    _profile(client)
    assert client.get("/api/v1/events/evt_someone_else/participants/me/privacy").status_code == 404


def test_delivery_address_requires_revealed_current_assignment_and_active_members(private_api):
    client = private_api["client"]
    event_id = private_api["event_id"]
    participants = private_api["participants"]
    private = private_api["private"]
    settings = private_api["settings"]
    draws = private_api["draws"]
    event = private_api["events"].get(event_id)
    draw_service = DrawService(private_api["events"], participants, settings, draws)
    created = draw_service.generate_draw(event_id, "organizer-sub", 0)
    stored = draws.get(event_id, created.draw_version)
    giver_id, recipient_id = next(iter(stored.assignment.items()))
    giver_subject = participants.get_user_id_by_participant(giver_id)
    recipient_subject = participants.get_user_id_by_participant(recipient_id)
    assert giver_subject and recipient_subject

    private.save_profile(recipient_subject, "Recipient", "+919876500001")
    address = private.create_address(recipient_subject, {
        "label": "Home", "recipient_name": "Recipient", "address_lines": ["12 Delivery Road"],
        "city": "Kolkata", "state": "West Bengal", "postal_code": "700002",
        "country_code": "IN", "is_default": True,
    })
    private.save_privacy(
        recipient_subject, event_id, 0, False, True,
        address["address_id"], address["version"],
    )

    app.dependency_overrides[get_verified_cognito_identity] = lambda: VerifiedCognitoIdentity(
        giver_subject, f"{giver_subject}@example.test", True
    )
    try:
        before_reveal = client.get(f"/api/v1/events/{event_id}/assignments/me/delivery-address")
        assert before_reveal.status_code == 409
        draw_service.reveal_draw(event_id, "organizer-sub", created.draw_version, created.draw_version)
        response = client.get(f"/api/v1/events/{event_id}/assignments/me/delivery-address")
        assert response.status_code == 200
        assert response.json()["draw_version"] == created.draw_version
        assert response.json()["recipient"]["participant_id"] == recipient_id
        assert response.json()["delivery_address"]["address_lines"] == ["12 Delivery Road"]
        assert "mobile_number" not in response.json()["delivery_address"]
        assert "email" not in response.json()["recipient"]

        participants.set_status(recipient_id, "withdrawn")
        denied = client.get(f"/api/v1/events/{event_id}/assignments/me/delivery-address")
        assert denied.status_code in {403, 409}
    finally:
        app.dependency_overrides[get_verified_cognito_identity] = lambda: VerifiedCognitoIdentity(
            private_api["current"]["subject"], private_api["current"]["email"], True
        )
