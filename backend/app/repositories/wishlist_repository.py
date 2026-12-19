"""Wishlist storage contract and temporary in-memory implementation."""

from typing import Protocol

from botocore.exceptions import ClientError

from app.schemas.wishlists import WishlistResponse


class WishlistRepository(Protocol):
    def save(self, wishlist: WishlistResponse, user_id: str) -> None: ...

    def get_for_user(self, event_id: str, user_id: str) -> WishlistResponse | None: ...

    def get_for_participant(self, event_id: str, participant_id: str) -> WishlistResponse | None:
        """Read one member's wishlist by participant ID (caller authorizes first)."""
        ...


class WishlistRepositoryConflictError(RuntimeError):
    """Event or membership state changed before the private write committed."""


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

    def get_for_participant(self, event_id: str, participant_id: str) -> WishlistResponse | None:
        return self._wishlists.get((event_id, participant_id))


class DynamoDBWishlistRepository:
    """Private event-scoped wishlists stored as one bounded document per member."""

    def __init__(self, table) -> None:
        self._table = table
        self._client = table.meta.client
        self._table_name = table.name

    def save(self, wishlist: WishlistResponse, user_id: str) -> None:
        item = {
            "PK": f"EVENT#{wishlist.event_id}",
            "SK": f"WISHLIST#{wishlist.participant_id}",
            "entity_type": "WISHLIST",
            "event_id": wishlist.event_id,
            "participant_id": wishlist.participant_id,
            "user_id": user_id,
            "submitted": wishlist.submitted,
            "items": [gift.model_dump() for gift in wishlist.items],
            "updated_at": wishlist.updated_at.isoformat() if wishlist.updated_at else None,
            "discovery": wishlist.discovery.model_dump(),
        }
        try:
            self._client.transact_write_items(TransactItems=[
                {"ConditionCheck": {
                    "TableName": self._table_name,
                    "Key": {"PK": f"EVENT#{wishlist.event_id}", "SK": "META"},
                    "ConditionExpression": "entity_type = :event AND #status = :open",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":event": "EVENT", ":open": "open"},
                }},
                {"ConditionCheck": {
                    "TableName": self._table_name,
                    "Key": {
                        "PK": f"EVENT#{wishlist.event_id}",
                        "SK": f"MEMBER#{wishlist.participant_id}",
                    },
                    "ConditionExpression": "#status = :active AND user_id = :user_id",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":active": "active", ":user_id": user_id},
                }},
                {"Put": {"TableName": self._table_name, "Item": item}},
            ])
        except ClientError as exc:
            if _conditional_failure(exc):
                raise WishlistRepositoryConflictError(
                    "An open event and active matching membership are required to save a wishlist."
                ) from exc
            raise

    def get_for_user(self, event_id: str, user_id: str) -> WishlistResponse | None:
        event_pk = f"EVENT#{event_id}"
        guard = self._table.get_item(
            Key={"PK": event_pk, "SK": f"USER#{user_id}"},
            ConsistentRead=True,
        ).get("Item")
        if guard is None:
            return None
        participant_id = str(guard["participant_id"])
        member = self._table.get_item(
            Key={"PK": event_pk, "SK": f"MEMBER#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        if (
            member is None
            or member.get("user_id") != user_id
            or member.get("status") != "active"
        ):
            return None
        item = self._table.get_item(
            Key={"PK": event_pk, "SK": f"WISHLIST#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        if item is None or item.get("user_id") != user_id:
            return None
        return WishlistResponse(
            event_id=event_id,
            participant_id=participant_id,
            submitted=bool(item["submitted"]),
            items=item["items"],
            updated_at=item.get("updated_at"),
            discovery=item["discovery"],
        )


    def get_for_participant(self, event_id: str, participant_id: str) -> WishlistResponse | None:
        event_pk = f"EVENT#{event_id}"
        member = self._table.get_item(
            Key={"PK": event_pk, "SK": f"MEMBER#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        if member is None or member.get("status") != "active":
            return None
        item = self._table.get_item(
            Key={"PK": event_pk, "SK": f"WISHLIST#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        if item is None or item.get("user_id") != member.get("user_id"):
            return None
        return WishlistResponse(
            event_id=event_id,
            participant_id=participant_id,
            submitted=bool(item["submitted"]),
            items=item["items"],
            updated_at=item.get("updated_at"),
            discovery=item["discovery"],
        )


def _conditional_failure(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConditionalCheckFailedException", "TransactionCanceledException",
    }
