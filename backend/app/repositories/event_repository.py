"""Event repository contract and memory/DynamoDB implementations."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol

from botocore.exceptions import ClientError

from app.schemas.events import EventResponse


def _event_item(event: EventResponse) -> dict[str, object]:
    return {
        "PK": f"EVENT#{event.event_id}",
        "SK": "META",
        "entity_type": "EVENT",
        "event_id": event.event_id,
        "name": event.name,
        "organizer_id": event.organizer_id,
        "budget_amount": event.budget.amount,
        "budget_currency": event.budget.currency,
        "join_deadline": event.join_deadline.isoformat(),
        "join_deadline_epoch": Decimal(str(event.join_deadline.timestamp())),
        "wishlist_deadline": event.wishlist_deadline.isoformat(),
        "status": event.status,
        "draw_version": event.draw_version,
        "created_at": event.created_at.isoformat(),
        "updated_at": event.created_at.isoformat(),
        "active_participant_count": event.active_participant_count or 0,
        "participant_revision": 0,
    }


def _event_from_item(item: dict[str, object]) -> EventResponse:
    return EventResponse(
        event_id=str(item["event_id"]),
        name=str(item["name"]),
        organizer_id=str(item["organizer_id"]),
        budget={
            "amount": item["budget_amount"],
            "currency": str(item["budget_currency"]),
        },
        join_deadline=datetime.fromisoformat(str(item["join_deadline"])),
        wishlist_deadline=datetime.fromisoformat(str(item["wishlist_deadline"])),
        status=str(item["status"]),
        draw_version=int(item["draw_version"]),
        created_at=datetime.fromisoformat(str(item["created_at"])),
        active_participant_count=int(item.get("active_participant_count", 0)),
    )


def _is_conditional_failure(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConditionalCheckFailedException",
        "TransactionCanceledException",
    }


class EventRepository(Protocol):
    """Storage operations used by the event service."""

    def add(self, event: EventResponse) -> None: ...

    def get(self, event_id: str) -> EventResponse | None: ...

    def list_by_organizer(self, organizer_id: str) -> list[EventResponse]: ...

    def set_active_participant_count(self, event_id: str, count: int) -> EventResponse | None: ...

    def transition_to_drawn(
        self, event_id: str, expected_draw_version: int
    ) -> EventResponse | None: ...

    def transition_to_revealed(
        self, event_id: str, draw_version: int
    ) -> EventResponse | None: ...

    def advance_after_recovery(
        self, event_id: str, expected_draw_version: int, expected_status: str
    ) -> EventResponse | None: ...

class InMemoryEventRepository:
    """Temporary process-local storage; records disappear when the process stops."""

    def __init__(self) -> None:
        self._events: dict[str, EventResponse] = {}

    def add(self, event: EventResponse) -> None:
        self._events[event.event_id] = event

    def get(self, event_id: str) -> EventResponse | None:
        return self._events.get(event_id)

    def list_by_organizer(self, organizer_id: str) -> list[EventResponse]:
        return sorted(
            (event for event in self._events.values() if event.organizer_id == organizer_id),
            key=lambda event: event.created_at,
            reverse=True,
        )

    def set_active_participant_count(self, event_id: str, count: int) -> EventResponse | None:
        event = self._events.get(event_id)
        if event is None:
            return None
        updated = event.model_copy(update={"active_participant_count": count})
        self._events[event_id] = updated
        return updated

    def transition_to_drawn(
        self, event_id: str, expected_draw_version: int
    ) -> EventResponse | None:
        """Atomically advance an open event to its next draw version.

        Returns None if the event is absent, no longer open, or its version
        differs from the caller's expected version.
        """
        event = self._events.get(event_id)
        if (
            event is None
            or event.status != "open"
            or event.draw_version != expected_draw_version
        ):
            return None
        updated = event.model_copy(
            update={"status": "drawn", "draw_version": expected_draw_version + 1}
        )
        self._events[event_id] = updated
        return updated

    def transition_to_revealed(
        self, event_id: str, draw_version: int
    ) -> EventResponse | None:
        """Mark the current drawn version revealed, if it is still eligible."""
        event = self._events.get(event_id)
        if (
            event is None
            or event.status != "drawn"
            or event.draw_version != draw_version
        ):
            return None
        updated = event.model_copy(update={"status": "revealed"})
        self._events[event_id] = updated
        return updated

    def advance_after_recovery(
        self, event_id: str, expected_draw_version: int, expected_status: str
    ) -> EventResponse | None:
        """Advance the latest draw while retaining its reveal state."""
        event = self._events.get(event_id)
        if (
            event is None
            or expected_status not in {"drawn", "revealed"}
            or event.status != expected_status
            or event.draw_version != expected_draw_version
        ):
            return None
        updated = event.model_copy(
            update={"draw_version": expected_draw_version + 1}
        )
        self._events[event_id] = updated
        return updated


class DynamoDBEventRepository:
    """DynamoDB adapter for the existing event repository contract."""

    def __init__(self, table) -> None:
        self._table = table

    def add(self, event: EventResponse) -> None:
        # The organizer index shares the USER# partition used by memberships,
        # but has a distinct sort-key prefix so an organizer may also join.
        self._table.meta.client.transact_write_items(TransactItems=[
            {"Put": {"TableName": self._table.name, "Item": _event_item(event)}},
            {"Put": {"TableName": self._table.name, "Item": {
                "PK": f"USER#{event.organizer_id}",
                "SK": f"OWNED#{event.event_id}",
                "entity_type": "USER_OWNED_EVENT",
                "user_id": event.organizer_id,
                "event_id": event.event_id,
                "created_at": event.created_at.isoformat(),
            }}},
        ])

    def get(self, event_id: str) -> EventResponse | None:
        result = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": "META"},
            ConsistentRead=True,
        )
        item = result.get("Item")
        return _event_from_item(item) if item else None

    def list_by_organizer(self, organizer_id: str) -> list[EventResponse]:
        items: list[dict[str, object]] = []
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :owned_prefix)",
            "ExpressionAttributeValues": {
                ":pk": f"USER#{organizer_id}",
                ":owned_prefix": "OWNED#",
            },
            "ConsistentRead": True,
        }
        while True:
            page = self._table.query(**request)
            items.extend(page.get("Items", []))
            last_key = page.get("LastEvaluatedKey")
            if last_key is None:
                break
            request["ExclusiveStartKey"] = last_key
        events = [
            event
            for item in items
            if (event := self.get(str(item["event_id"]))) is not None
        ]
        return sorted(events, key=lambda event: event.created_at, reverse=True)

    def get_participant_revision(self, event_id: str) -> int:
        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": "META"},
            ConsistentRead=True,
        ).get("Item")
        if item is None:
            return -1
        return int(item.get("participant_revision", 0))

    def set_active_participant_count(
        self, event_id: str, count: int
    ) -> EventResponse | None:
        try:
            result = self._table.update_item(
                Key={"PK": f"EVENT#{event_id}", "SK": "META"},
                UpdateExpression="SET active_participant_count = :count, updated_at = :updated_at",
                ConditionExpression="attribute_exists(PK) AND entity_type = :event",
                ExpressionAttributeValues={
                    ":count": count,
                    ":event": "EVENT",
                    ":updated_at": datetime.now(timezone.utc).isoformat(),
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return None
            raise
        return _event_from_item(result["Attributes"])

    def transition_to_drawn(
        self, event_id: str, expected_draw_version: int
    ) -> EventResponse | None:
        return self._transition(
            event_id,
            update_expression="SET #status = :drawn, draw_version = :next_version",
            condition_expression="#status = :open AND draw_version = :expected",
            values={
                ":drawn": "drawn",
                ":next_version": expected_draw_version + 1,
                ":open": "open",
                ":expected": expected_draw_version,
            },
            names={"#status": "status"},
        )

    def transition_to_revealed(
        self, event_id: str, draw_version: int
    ) -> EventResponse | None:
        return self._transition(
            event_id,
            update_expression="SET #status = :revealed",
            condition_expression="#status = :drawn AND draw_version = :version",
            values={":revealed": "revealed", ":drawn": "drawn", ":version": draw_version},
            names={"#status": "status"},
        )

    def advance_after_recovery(
        self, event_id: str, expected_draw_version: int, expected_status: str
    ) -> EventResponse | None:
        if expected_status not in {"drawn", "revealed"}:
            return None
        return self._transition(
            event_id,
            update_expression="SET draw_version = :next_version",
            condition_expression="#status = :status AND draw_version = :expected",
            values={
                ":next_version": expected_draw_version + 1,
                ":status": expected_status,
                ":expected": expected_draw_version,
            },
            names={"#status": "status"},
        )

    def _transition(
        self,
        event_id: str,
        *,
        update_expression: str,
        condition_expression: str,
        values: dict[str, object],
        names: dict[str, str],
    ) -> EventResponse | None:
        try:
            values = {**values, ":event": "EVENT", ":updated_at": datetime.now(timezone.utc).isoformat()}
            update_expression = f"{update_expression}, updated_at = :updated_at"
            result = self._table.update_item(
                Key={"PK": f"EVENT#{event_id}", "SK": "META"},
                UpdateExpression=update_expression,
                ConditionExpression=(
                    f"attribute_exists(PK) AND entity_type = :event AND "
                    f"({condition_expression})"
                ),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return None
            raise
        return _event_from_item(result["Attributes"])
