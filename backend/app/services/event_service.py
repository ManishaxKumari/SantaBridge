"""Event business operations independent of FastAPI and storage implementation."""

from datetime import datetime, timezone
from uuid import uuid4

from app.repositories.event_repository import EventRepository
from app.schemas.events import EventCreate, EventResponse


class EventNotFoundError(LookupError):
    """Raised when an event ID is not present in the configured repository."""


class DeadlineSchedulingError(RuntimeError):
    """A configured deadline schedule could not be created."""


class EventService:
    def __init__(self, repository: EventRepository, deadline_scheduler=None) -> None:
        self._repository = repository
        self._deadline_scheduler = deadline_scheduler

    def create_event(self, request: EventCreate, organizer_id: str) -> EventResponse:
        event = EventResponse(
            event_id=f"evt_{uuid4().hex}",
            name=request.name,
            organizer_id=organizer_id,
            budget=request.budget,
            join_deadline=request.join_deadline,
            wishlist_deadline=request.wishlist_deadline,
            created_at=datetime.now(timezone.utc),
            active_participant_count=0,
        )
        # Schedule before persistence so configuration/API failures do not
        # return an error after silently creating an event. Orphan schedules
        # from a failed repository write safely no-op when the event is absent.
        if self._deadline_scheduler is not None:
            try:
                self._deadline_scheduler.schedule_event(event)
            except Exception as exc:
                raise DeadlineSchedulingError("Could not prepare event deadlines.") from exc
        self._repository.add(event)
        return event

    def get_event(self, event_id: str) -> EventResponse:
        event = self._repository.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        return event
