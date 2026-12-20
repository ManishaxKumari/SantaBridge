"""Wishlist business logic and Amazon India search link generation."""

from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlencode
from uuid import uuid4

from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.wishlist_repository import WishlistRepository
from app.schemas.wishlists import (
    GiftDiscoveryResponse,
    WishlistItemResponse,
    WishlistResponse,
    WishlistSubmitRequest,
)
from app.services.event_service import EventNotFoundError, EventService

AMAZON_INDIA_SEARCH = "https://www.amazon.in/s?"
GENERAL_SEARCH_QUERY = "gift ideas"


def amazon_search_url(query: str, max_price: Decimal | None = None) -> str:
    """Build a keyword search, optionally capped at an INR price in paise.

    This only points to Amazon search results; it never fetches or asserts product data.
    """
    params = {"k": query}
    if max_price is not None:
        max_paise = int(max_price * 100)
        params["rh"] = f"p_36:0-{max_paise}"
    return AMAZON_INDIA_SEARCH + urlencode(params)


class WishlistAccessError(PermissionError):
    """Caller does not own an active participant record for this event."""


class WishlistEventClosedError(ValueError):
    """Wishlist updates are unavailable after the event leaves the open state."""


class WishlistDeadlinePassedError(ValueError):
    """Wishlist updates are unavailable after the configured wishlist deadline."""


class WishlistService:
    def __init__(
        self,
        event_repository: EventRepository,
        participant_repository: ParticipantRepository,
        wishlist_repository: WishlistRepository,
    ) -> None:
        self._events = EventService(event_repository)
        self._participants = participant_repository
        self._wishlists = wishlist_repository

    def submit(
        self, event_id: str, request: WishlistSubmitRequest
    ) -> WishlistResponse:
        event = self._events.get_event(event_id)
        if event.status != "open":
            raise WishlistEventClosedError("Event is not open for wishlist updates.")
        if datetime.now(timezone.utc) > event.wishlist_deadline:
            raise WishlistDeadlinePassedError("Wishlist deadline has passed.")

        participant = self._participants.get_by_user(event_id, request.user_id)
        if participant is None or participant.status != "active":
            raise WishlistAccessError("An active participant is required.")

        updated_at = datetime.now(timezone.utc)
        event_budget = event.budget.amount
        items = [
            WishlistItemResponse(
                item_id=f"wli_{uuid4().hex}",
                product_name=item.product_name,
                description=item.description,
                estimated_price=item.estimated_price,
                max_preferred_price=item.max_preferred_price,
                currency=event.budget.currency,
                amazon_search_url=amazon_search_url(
                    item.product_name,
                    min(event_budget, item.max_preferred_price)
                    if item.max_preferred_price is not None
                    else event_budget,
                ),
                product_url=item.product_url,
                amazon_asin=item.amazon_asin,
                image_url=None,
            )
            for item in request.items
        ]
        response = WishlistResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            submitted=True,
            items=items,
            updated_at=updated_at,
            discovery=GiftDiscoveryResponse(
                amazon_search_url=amazon_search_url(GENERAL_SEARCH_QUERY, event_budget),
                search_query=GENERAL_SEARCH_QUERY,
                max_price=event_budget,
            ),
        )
        self._wishlists.save(response, request.user_id)
        return response

    def get_mine(self, event_id: str, user_id: str) -> WishlistResponse:
        event = self._events.get_event(event_id)
        participant = self._participants.get_by_user(event_id, user_id)
        if participant is None or participant.status != "active":
            raise WishlistAccessError("An active participant is required.")

        saved = self._wishlists.get_for_user(event_id, user_id)
        if saved is not None:
            items = [
                item.model_copy(update={
                    "amazon_search_url": amazon_search_url(
                        item.product_name,
                        min(event.budget.amount, item.max_preferred_price)
                        if item.max_preferred_price is not None
                        else event.budget.amount,
                    )
                })
                for item in saved.items
            ]
            return saved.model_copy(update={
                "items": items,
                "discovery": GiftDiscoveryResponse(
                    amazon_search_url=amazon_search_url(GENERAL_SEARCH_QUERY, event.budget.amount),
                    search_query=GENERAL_SEARCH_QUERY,
                    max_price=event.budget.amount,
                ),
            })
        return WishlistResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            submitted=False,
            items=[],
            updated_at=None,
            discovery=GiftDiscoveryResponse(
                amazon_search_url=amazon_search_url(GENERAL_SEARCH_QUERY, event.budget.amount),
                search_query=GENERAL_SEARCH_QUERY,
                max_price=event.budget.amount,
            ),
        )
