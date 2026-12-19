"""A giver can read exactly one wishlist: their own recipient's, after reveal."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_draw_repository,
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
    get_invitation_repository,
    get_wishlist_repository,
)
from app.main import app
from app.repositories.draw_repository import InMemoryDrawRepository
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.settings_repository import InMemorySettingsRepository
from app.repositories.wishlist_repository import InMemoryWishlistRepository
from app.repositories.invitation_repository import InMemoryInvitationRepository
from conftest import join_with_test_invitation

USERS = ["asha", "bilal", "chen"]


@pytest.fixture
def client():
    stores = {
        get_event_repository: InMemoryEventRepository(),
        get_participant_repository: InMemoryParticipantRepository(),
        get_settings_repository: InMemorySettingsRepository(),
        get_draw_repository: InMemoryDrawRepository(),
        get_wishlist_repository: InMemoryWishlistRepository(),
        get_invitation_repository: InMemoryInvitationRepository(),
    }
    def provide(store):
        return lambda: store

    for dep, store in stores.items():
        app.dependency_overrides[dep] = provide(store)
    with TestClient(app) as c:
        yield c


def _setup(client, *, reveal=True):
    now = datetime.now(timezone.utc)
    event_id = client.post(
        "/api/v1/events",
        json={
            "name": "Wishlist reveal",
            "budget": {"amount": "500", "currency": "INR"},
            "join_deadline": (now + timedelta(days=1)).isoformat(),
            "wishlist_deadline": (now + timedelta(days=2)).isoformat(),
        },
    ).json()["event_id"]
    participant_ids = {}
    for user in USERS:
        res = join_with_test_invitation(client, event_id, user, user.title())
        assert res.status_code == 201
        participant_ids[res.json()["participant_id"]] = user
        saved = client.post(
            f"/api/v1/events/{event_id}/wishlist",
            json={
                "user_id": user,
                "items": [{"product_name": f"{user} wants socks", "description": None, "estimated_price": "300"}],
            },
        )
        assert saved.status_code == 200, saved.text
    draw = client.post(f"/api/v1/events/{event_id}/draws", json={"expected_draw_version": 0})
    assert draw.status_code == 201, draw.text
    version = draw.json()["draw_version"]
    if reveal:
        res = client.post(
            f"/api/v1/events/{event_id}/draws/{version}/reveal",
            json={"expected_draw_version": version},
        )
        assert res.status_code == 200, res.text
    return event_id, participant_ids


def test_giver_sees_only_their_recipients_wishlist(client):
    event_id, participant_ids = _setup(client)
    for user in USERS:
        mine = client.get(f"/api/v1/events/{event_id}/assignments/me", params={"user_id": user}).json()
        res = client.get(f"/api/v1/events/{event_id}/assignments/me/wishlist", params={"user_id": user})
        assert res.status_code == 200, res.text
        body = res.json()
        recipient_user = participant_ids[mine["recipient"]["participant_id"]]
        assert body["recipient_participant_id"] == mine["recipient"]["participant_id"]
        assert body["recipient_display_name"] == recipient_user.title()
        assert [i["product_name"] for i in body["items"]] == [f"{recipient_user} wants socks"]
        assert recipient_user != user
        assert "user_id" not in body


def test_recipient_wishlist_is_hidden_before_reveal(client):
    event_id, _ = _setup(client, reveal=False)
    res = client.get(f"/api/v1/events/{event_id}/assignments/me/wishlist", params={"user_id": "asha"})
    assert res.status_code == 409


def test_outsider_cannot_read_any_wishlist(client):
    event_id, _ = _setup(client)
    res = client.get(f"/api/v1/events/{event_id}/assignments/me/wishlist", params={"user_id": "stranger"})
    assert res.status_code == 403
