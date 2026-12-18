"""Wishlist storage contract and temporary in-memory implementation."""

from typing import Protocol

from app.schemas.wishlists import WishlistResponse


class WishlistRepository(Protocol):
    def save(self, wishlist: WishlistResponse, user_id: str) -> None: ...

    def get_for_user(self, event_id: str, user_id: str) -> WishlistResponse | None: ...


class InMemoryWishlistRepository:
    """Process-local private wishlists; all records disappear on restart."""

    def __init__(self) -> None:
        self._wishlists: dict[tuple[str, str], WishlistResponse] = {}
        self._user_by_participant: dict[tuple[str, str], str] = {}

    def save(self, wishlist: WishlistResponse, user_id: str) -> None:
        key = (wishlist.event_id, wishlist.participant_id)
        self._wishlists[key] = wishlist
        self._user_by_participant[key] = user_id

    def get_for_user(self, event_id: str, user_id: str) -> WishlistResponse | None:
        return next(
            (
                wishlist
                for (stored_event_id, participant_id), wishlist in self._wishlists.items()
                if stored_event_id == event_id
                and self._user_by_participant[(stored_event_id, participant_id)] == user_id
            ),
            None,
        )
