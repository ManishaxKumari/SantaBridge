from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
import pytest
from moto import mock_aws
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
    get_wishlist_repository,
)
from app.main import app

from app.repositories.event_repository import DynamoDBEventRepository
from app.repositories.participant_repository import DynamoDBParticipantRepository
from app.repositories.settings_repository import (
    DynamoDBSettingsRepository,
    SettingsRepositoryConflictError,
)
from app.repositories.wishlist_repository import (
    DynamoDBWishlistRepository,
    WishlistRepositoryConflictError,
)
from app.schemas.settings import PreferencesResponse, RestrictionsResponse
from app.schemas.wishlists import (
    GiftDiscoveryResponse,
    WishlistItemResponse,
    WishlistResponse,
)


@pytest.fixture
def table():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        core = resource.create_table(
            TableName="SantaBridgeCore",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        core.wait_until_exists()
        yield core


def seed_event_members(table, event_id="evt_private"):
    now = datetime.now(timezone.utc)
    events = DynamoDBEventRepository(table)
    # Build through the existing response model and repository contract.
    from app.schemas.events import EventResponse
    from app.schemas.participants import ParticipantResponse

    events.add(EventResponse(
        event_id=event_id,
        name="Private data test",
        organizer_id="organizer",
        budget={"amount": "50.00", "currency": "INR"},
        join_deadline=now + timedelta(days=1),
        wishlist_deadline=now + timedelta(days=2),
        created_at=now,
        active_participant_count=0,
    ))
    participants = DynamoDBParticipantRepository(table)
    for participant_id, user_id in (("participant-a", "user-a"), ("participant-b", "user-b")):
        participants.add(ParticipantResponse(
            participant_id=participant_id,
            event_id=event_id,
            display_name=participant_id,
            status="active",
            joined_at=now,
        ), user_id)
    return events, participants


def make_wishlist(event_id="evt_private", participant_id="participant-a", name="Headphones"):
    now = datetime.now(timezone.utc)
    return WishlistResponse(
        event_id=event_id,
        participant_id=participant_id,
        submitted=True,
        items=[
            WishlistItemResponse(
                item_id="wli_1",
                product_name=name,
                description="Noise cancelling",
                estimated_price=Decimal("2499.50"),
                currency="INR",
                amazon_search_url="https://www.amazon.in/s?k=Noise+cancel+headphones",
            ),
            WishlistItemResponse(
                item_id="wli_2",
                product_name="Steel bottle",
                description=None,
                estimated_price=Decimal("500.00"),
                currency="INR",
                amazon_search_url="https://www.amazon.in/s?k=steel+bottle",
            ),
        ],
        updated_at=now,
        discovery=GiftDiscoveryResponse(
            amazon_search_url="https://www.amazon.in/s?k=gift+ideas",
            search_query="gift ideas",
        ),
    )


def test_wishlist_round_trip_update_and_user_event_isolation(table):
    seed_event_members(table)
    first = DynamoDBWishlistRepository(table)
    wishlist = make_wishlist()
    first.save(wishlist, "user-a")

    restarted = DynamoDBWishlistRepository(table)
    assert restarted.get_for_user("evt_private", "user-a") == wishlist
    assert restarted.get_for_user("evt_private", "user-b") is None
    assert restarted.get_for_user("evt_other", "user-a") is None

    updated = make_wishlist(name="Football")
    first.save(updated, "user-a")
    assert DynamoDBWishlistRepository(table).get_for_user(
        "evt_private", "user-a"
    ) == updated
    stored = table.get_item(
        Key={"PK": "EVENT#evt_private", "SK": "WISHLIST#participant-a"},
        ConsistentRead=True,
    )["Item"]
    assert stored["items"][0]["description"] == "Noise cancelling"
    assert stored["items"][0]["estimated_price"] == Decimal("2499.50")
    assert stored["items"][0]["amazon_search_url"] == updated.items[0].amazon_search_url
    assert len(stored["items"]) == 2
    assert stored["items"][1]["description"] is None
    empty = updated.model_copy(update={"items": []})
    first.save(empty, "user-a")
    assert DynamoDBWishlistRepository(table).get_for_user(
        "evt_private", "user-a"
    ).items == []


def test_legacy_wishlist_rows_without_new_optional_fields_remain_readable(table):
    seed_event_members(table)
    repo = DynamoDBWishlistRepository(table)
    repo.save(make_wishlist(), "user-a")
    key = {"PK": "EVENT#evt_private", "SK": "WISHLIST#participant-a"}
    stored = table.get_item(Key=key, ConsistentRead=True)["Item"]
    for field in ("max_preferred_price", "product_url", "amazon_asin", "image_url"):
        stored["items"][0].pop(field, None)
    stored["discovery"].pop("max_price", None)
    table.put_item(Item=stored)

    legacy = DynamoDBWishlistRepository(table).get_for_user("evt_private", "user-a")

    assert legacy is not None
    assert legacy.items[0].product_name == "Headphones"
    assert legacy.items[0].estimated_price == Decimal("2499.50")
    assert legacy.items[0].max_preferred_price is None
    assert legacy.items[0].product_url is None
    assert legacy.items[0].image_url is None
    assert legacy.discovery.max_price is None


def test_wishlist_requires_open_event_active_owned_membership(table):
    events, participants = seed_event_members(table)
    repo = DynamoDBWishlistRepository(table)

    with pytest.raises(WishlistRepositoryConflictError):
        repo.save(make_wishlist(), "user-b")
    with pytest.raises(WishlistRepositoryConflictError):
        repo.save(make_wishlist(event_id="evt_missing"), "user-a")

    participant = participants.get_by_user("evt_private", "user-a")
    participants.set_status(participant.participant_id, "withdrawn")
    with pytest.raises(WishlistRepositoryConflictError):
        repo.save(make_wishlist(), "user-a")
    assert repo.get_for_user("evt_private", "user-a") is None

    # Closing an event also fences a concurrent/stale save.
    events.add(events.get("evt_private").model_copy(update={"status": "closed"}))
    with pytest.raises(WishlistRepositoryConflictError):
        repo.save(make_wishlist("evt_private", "participant-b"), "user-b")


def test_settings_round_trip_lists_update_and_event_isolation(table):
    seed_event_members(table)
    repo = DynamoDBSettingsRepository(table)
    preferences = PreferencesResponse(
        event_id="evt_private",
        participant_id="participant-a",
        preferred_giver_ids=["participant-b"],
        updated_at=datetime.now(timezone.utc),
    )
    restrictions = RestrictionsResponse(
        event_id="evt_private",
        participant_id="participant-a",
        forbidden_giver_ids=["participant-b"],
        forbidden_recipient_ids=[],
        updated_at=datetime.now(timezone.utc),
    )
    repo.save_preferences(preferences)
    repo.save_restrictions(restrictions)

    restarted = DynamoDBSettingsRepository(table)
    assert restarted.get_preferences("evt_private", "participant-a") == preferences
    assert restarted.get_restrictions("evt_private", "participant-a") == restrictions
    assert restarted.get_preferences("evt_private", "participant-b") is None
    assert restarted.get_preferences("evt_other", "participant-a") is None
    assert restarted.list_preferences("evt_private") == [preferences]
    assert restarted.list_restrictions("evt_private") == [restrictions]

    updated = preferences.model_copy(update={"preferred_giver_ids": []})
    restarted.save_preferences(updated)
    assert DynamoDBSettingsRepository(table).get_preferences(
        "evt_private", "participant-a"
    ) == updated


def test_settings_writes_require_active_member_and_open_event(table):
    events, participants = seed_event_members(table)
    repo = DynamoDBSettingsRepository(table)
    preference = PreferencesResponse(
        event_id="evt_private",
        participant_id="participant-a",
        preferred_giver_ids=["participant-b"],
        updated_at=datetime.now(timezone.utc),
    )
    with pytest.raises(SettingsRepositoryConflictError):
        repo.save_preferences(preference.model_copy(update={"event_id": "evt_missing"}))
    with pytest.raises(SettingsRepositoryConflictError):
        repo.save_restrictions(RestrictionsResponse(
            event_id="evt_private",
            participant_id="missing-member",
            forbidden_giver_ids=[],
            forbidden_recipient_ids=[],
            updated_at=datetime.now(timezone.utc),
        ))

    participants.set_status("participant-a", "withdrawn")
    with pytest.raises(SettingsRepositoryConflictError):
        repo.save_preferences(preference)
    events.add(events.get("evt_private").model_copy(update={"status": "closed"}))
    with pytest.raises(SettingsRepositoryConflictError):
        repo.save_preferences(preference.model_copy(update={"participant_id": "participant-b"}))


def test_api_keeps_dynamodb_wishlists_and_settings_private_per_user(table):
    events, participants = seed_event_members(table)
    app.dependency_overrides[get_event_repository] = lambda: events
    app.dependency_overrides[get_participant_repository] = lambda: participants
    app.dependency_overrides[get_wishlist_repository] = lambda: DynamoDBWishlistRepository(table)
    app.dependency_overrides[get_settings_repository] = lambda: DynamoDBSettingsRepository(table)
    try:
        with TestClient(app) as client:
            wishlist_url = "/api/v1/events/evt_private/wishlist"
            submitted = client.post(wishlist_url, json={
                "user_id": "user-a",
                "items": [{
                    "product_name": "Desk lamp",
                    "description": "Warm light",
                    "estimated_price": "800.00",
                }],
            })
            assert submitted.status_code == 200
            own = client.get(f"{wishlist_url}/me", params={"user_id": "user-a"})
            other = client.get(f"{wishlist_url}/me", params={"user_id": "user-b"})
            assert own.json()["items"][0]["product_name"] == "Desk lamp"
            assert other.json()["submitted"] is False
            assert other.json()["items"] == []

            settings_url = "/api/v1/events/evt_private/participants/me"
            saved = client.put(f"{settings_url}/preferences", json={
                "user_id": "user-a",
                "preferred_giver_ids": ["participant-b"],
            })
            assert saved.status_code == 200
            restrictions_saved = client.put(f"{settings_url}/restrictions", json={
                "user_id": "user-a",
                "forbidden_giver_ids": ["participant-b"],
                "forbidden_recipient_ids": [],
            })
            assert restrictions_saved.status_code == 200
            own_preferences = client.get(
                f"{settings_url}/preferences", params={"user_id": "user-a"}
            )
            other_preferences = client.get(
                f"{settings_url}/preferences", params={"user_id": "user-b"}
            )
            assert own_preferences.json()["preferred_giver_ids"] == ["participant-b"]
            assert other_preferences.json()["preferred_giver_ids"] == []
            own_restrictions = client.get(
                f"{settings_url}/restrictions", params={"user_id": "user-a"}
            )
            other_restrictions = client.get(
                f"{settings_url}/restrictions", params={"user_id": "user-b"}
            )
            assert own_restrictions.json()["forbidden_giver_ids"] == ["participant-b"]
            assert other_restrictions.json()["forbidden_giver_ids"] == []
            assert client.get(
                f"{wishlist_url}/me", params={"user_id": "unknown-user"}
            ).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_wishlist_lookup_by_participant_for_assigned_giver(table):
    _, participants = seed_event_members(table)
    repo = DynamoDBWishlistRepository(table)
    wishlist = make_wishlist()
    repo.save(wishlist, "user-a")

    assert DynamoDBWishlistRepository(table).get_for_participant("evt_private", "participant-a") == wishlist
    assert repo.get_for_participant("evt_private", "participant-b") is None
    assert repo.get_for_participant("evt_other", "participant-a") is None

    # A withdrawn member's wishlist is no longer served to anyone.
    participants.set_status("participant-a", "withdrawn")
    assert repo.get_for_participant("evt_private", "participant-a") is None
