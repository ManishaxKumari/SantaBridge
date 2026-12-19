"""Event repository contract and temporary in-memory implementation."""

from typing import Protocol

from app.schemas.events import EventResponse


class EventRepository(Protocol):
    """Storage operations used by the event service."""

    def add(self, event: EventResponse) -> None: ...

    def get(self, event_id: str) -> EventResponse | None: ...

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
