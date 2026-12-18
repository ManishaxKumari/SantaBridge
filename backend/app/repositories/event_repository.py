"""Event repository contract and temporary in-memory implementation."""

from typing import Protocol

from app.schemas.events import EventResponse


class EventRepository(Protocol):
    """Storage operations used by the event service."""

    def add(self, event: EventResponse) -> None: ...

    def get(self, event_id: str) -> EventResponse | None: ...


class InMemoryEventRepository:
    """Temporary process-local storage; records disappear when the process stops."""

    def __init__(self) -> None:
        self._events: dict[str, EventResponse] = {}

    def add(self, event: EventResponse) -> None:
        self._events[event.event_id] = event

    def get(self, event_id: str) -> EventResponse | None:
        return self._events.get(event_id)
