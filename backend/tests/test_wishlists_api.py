from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_event_repository,
    get_participant_repository,
    get_wishlist_repository,
)
from app.main import app
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.wishlist_repository import InMemoryWishlistRepository
from conftest import join_with_test_invitation


@pytest.fixture
def client():
    event_repository = InMemoryEventRepository()
    participant_repository = InMemoryParticipantRepository()
    wishlist_repository = InMemoryWishlistRepository()
    app.dependency_overrides[get_event_repository] = lambda: event_repository
    app.dependency_overrides[get_participant_repository] = lambda: participant_repository
    app.dependency_overrides[get_wishlist_repository] = lambda: wishlist_repository
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def create_event(client, status="open"):
    now = datetime.now(timezone.utc)
    response = client.post(
        "/api/v1/events",
        json={
            "name": "Wishlist exchange",
            "budget": {"amount": "50.00", "currency": "INR"},
            "join_deadline": (now + timedelta(days=1)).isoformat(),
            "wishlist_deadline": (now + timedelta(days=2)).isoformat(),
        },
    )
    assert response.status_code == 201
    event = response.json()
    if status != "open":
        repo = app.dependency_overrides[get_event_repository]()
        repo.add(repo.get(event["event_id"]).model_copy(update={"status": status}))
    return event["event_id"]


def join(client, event_id, user_id="user-1", display_name="Asha"):
    response = join_with_test_invitation(client, event_id, user_id, display_name)
    assert response.status_code == 201
    return response.json()


def wishlist_url(event_id):
    return f"/api/v1/events/{event_id}/wishlist"


def test_successful_wishlist_submission_returns_items_and_discovery_link(client):
    event_id = create_event(client)
    participant = join(client, event_id)
    payload = {
        "user_id": "user-1",
        "items": [
            {
                "product_name": "Wireless headphones",
                "description": "Over-ear, any color",
                "estimated_price": "2499.00",
            }
        ],
    }

    response = client.post(wishlist_url(event_id), json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["participant_id"] == participant["participant_id"]
    assert body["submitted"] is True
    assert body["items"][0]["currency"] == "INR"
    assert body["items"][0]["amazon_search_url"] == (
        "https://www.amazon.in/s?k=Wireless+headphones&rh=p_36%3A0-5000"
    )
    assert body["discovery"]["title"] == "Find other items?"
    assert body["discovery"]["search_query"] == "gift ideas"
    assert body["discovery"]["max_price"] == "50.00"
    assert body["discovery"]["amazon_search_url"] == "https://www.amazon.in/s?k=gift+ideas&rh=p_36%3A0-5000"


def test_title_only_wishlist_item_is_valid_and_budget_search_is_returned(client):
    event_id = create_event(client)
    join(client, event_id)

    response = client.post(wishlist_url(event_id), json={
        "user_id": "user-1",
        "items": [{"product_name": "A cosy scarf"}],
    })

    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["estimated_price"] is None
    assert item["max_preferred_price"] is None
    assert item["description"] is None
    assert item["product_url"] is None
    assert item["image_url"] is None
    assert parse_qs(urlparse(item["amazon_search_url"]).query) == {
        "k": ["A cosy scarf"], "rh": ["p_36:0-5000"],
    }


def test_optional_maximum_price_caps_search_and_specific_amazon_product_link_is_saved(client):
    event_id = create_event(client)
    join(client, event_id)
    product_url = "https://www.amazon.in/dp/B012345678"

    response = client.post(wishlist_url(event_id), json={
        "user_id": "user-1",
        "items": [{
            "product_name": "Steel bottle",
            "description": "One litre, blue",
            "max_preferred_price": "20.00",
            "product_url": product_url,
        }],
    })

    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["max_preferred_price"] == "20.00"
    assert item["product_url"] == product_url
    assert item["amazon_search_url"] == "https://www.amazon.in/s?k=Steel+bottle&rh=p_36%3A0-2000"
    own = client.get(f"{wishlist_url(event_id)}/me", params={"user_id": "user-1"})
    assert own.json()["items"][0]["product_url"] == product_url


@pytest.mark.parametrize("product_url", [
    "http://www.amazon.in/dp/B012345678",
    "https://example.com/dp/B012345678",
    "https://www.amazon.in/s?k=not-a-product",
])
def test_product_url_must_be_an_https_amazon_india_product_page(client, product_url):
    event_id = create_event(client)
    join(client, event_id)

    response = client.post(wishlist_url(event_id), json={
        "user_id": "user-1",
        "items": [{"product_name": "Bottle", "product_url": product_url}],
    })

    assert response.status_code == 422


def test_get_my_wishlist_returns_only_requesting_participants_wishlist(client):
    event_id = create_event(client)
    join(client, event_id, "user-1", "Asha")
    join(client, event_id, "user-2", "Dev")
    client.post(
        wishlist_url(event_id),
        json={"user_id": "user-1", "items": [{"product_name": "Book", "estimated_price": 400}]},
    )
    client.post(
        wishlist_url(event_id),
        json={"user_id": "user-2", "items": [{"product_name": "Puzzle", "estimated_price": 300}]},
    )

    response = client.get(f"{wishlist_url(event_id)}/me", params={"user_id": "user-1"})

    assert response.status_code == 200
    assert response.json()["items"][0]["product_name"] == "Book"
    assert all(item["product_name"] != "Puzzle" for item in response.json()["items"])
    assert "user_id" not in response.json()


def test_get_my_wishlist_before_submission_returns_empty_list(client):
    event_id = create_event(client)
    join(client, event_id)

    response = client.get(f"{wishlist_url(event_id)}/me", params={"user_id": "user-1"})

    assert response.status_code == 200
    assert response.json()["submitted"] is False
    assert response.json()["items"] == []
    assert response.json()["updated_at"] is None


def test_wishlist_update_replaces_previous_items(client):
    event_id = create_event(client)
    join(client, event_id)
    url = wishlist_url(event_id)
    client.post(url, json={"user_id": "user-1", "items": [{"product_name": "Old", "estimated_price": 100}]})

    response = client.post(
        url,
        json={"user_id": "user-1", "items": [{"product_name": "New", "estimated_price": 200}]},
    )

    assert response.status_code == 200
    assert [item["product_name"] for item in response.json()["items"]] == ["New"]


def test_multiple_items_and_empty_wishlist_are_supported(client):
    event_id = create_event(client)
    join(client, event_id)
    url = wishlist_url(event_id)
    many = client.post(
        url,
        json={
            "user_id": "user-1",
            "items": [
                {"product_name": "Book", "estimated_price": 100},
                {"product_name": "Game", "estimated_price": 200},
            ],
        },
    )
    assert many.status_code == 200
    assert len(many.json()["items"]) == 2

    empty = client.post(url, json={"user_id": "user-1", "items": []})
    assert empty.status_code == 200
    assert empty.json()["items"] == []


def test_wishlist_for_unknown_event_returns_404(client):
    response = client.post(
        wishlist_url("evt_missing"),
        json={"user_id": "user-1", "items": []},
    )
    assert response.status_code == 404


def test_closed_event_rejects_wishlist_update(client):
    event_id = create_event(client)
    join(client, event_id)
    repo = app.dependency_overrides[get_event_repository]()
    repo.add(repo.get(event_id).model_copy(update={"status": "closed"}))

    response = client.post(
        wishlist_url(event_id),
        json={"user_id": "user-1", "items": []},
    )

    assert response.status_code == 409


def test_wishlist_deadline_passed_rejects_update(client):
    event_id = create_event(client)
    join(client, event_id)
    repo = app.dependency_overrides[get_event_repository]()
    event = repo.get(event_id)
    repo.add(event.model_copy(update={"wishlist_deadline": datetime.now(timezone.utc) - timedelta(seconds=1)}))

    response = client.post(wishlist_url(event_id), json={"user_id": "user-1", "items": []})

    assert response.status_code == 409


def test_withdrawn_participant_cannot_access_or_update_wishlist(client):
    event_id = create_event(client)
    join(client, event_id)
    client.post(
        f"/api/v1/events/{event_id}/participants/me/withdraw",
        json={"user_id": "user-1"},
    )

    write = client.post(wishlist_url(event_id), json={"user_id": "user-1", "items": []})
    read = client.get(f"{wishlist_url(event_id)}/me", params={"user_id": "user-1"})
    assert write.status_code == 403
    assert read.status_code == 403


def test_user_cannot_read_or_modify_another_participants_wishlist(client):
    event_id = create_event(client)
    join(client, event_id, "user-1", "Asha")
    join(client, event_id, "user-2", "Dev")
    client.post(
        wishlist_url(event_id),
        json={"user_id": "user-1", "items": [{"product_name": "Private gift", "estimated_price": 500}]},
    )

    read = client.get(f"{wishlist_url(event_id)}/me", params={"user_id": "unknown-user"})
    write = client.post(
        wishlist_url(event_id),
        json={"user_id": "unknown-user", "items": [{"product_name": "Spoof", "estimated_price": 10}]},
    )
    assert read.status_code == 403
    assert write.status_code == 403


@pytest.mark.parametrize("price", ["0", "-1", "not-money"])
def test_estimated_price_must_be_a_positive_amount(client, price):
    event_id = create_event(client)
    join(client, event_id)

    response = client.post(
        wishlist_url(event_id),
        json={
            "user_id": "user-1",
            "items": [{"product_name": "Gift", "estimated_price": price}],
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize("price", ["0", "-1", "not-money"])
def test_preferred_maximum_price_must_be_positive_when_set(client, price):
    event_id = create_event(client)
    join(client, event_id)

    response = client.post(wishlist_url(event_id), json={
        "user_id": "user-1",
        "items": [{"product_name": "Gift", "max_preferred_price": price}],
    })

    assert response.status_code == 422


def test_amazon_search_url_encodes_reserved_characters_and_unicode(client):
    event_id = create_event(client)
    join(client, event_id)
    product_name = "Café & tea set / 2"

    response = client.post(
        wishlist_url(event_id),
        json={
            "user_id": "user-1",
            "items": [{"product_name": product_name, "estimated_price": 700}],
        },
    )

    assert response.status_code == 200
    url = response.json()["items"][0]["amazon_search_url"]
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "www.amazon.in"
    assert parse_qs(parsed.query) == {"k": [product_name], "rh": ["p_36:0-5000"]}
