"""Shared API dependencies; replaceable in tests and future app wiring."""

from app.core.config import get_settings
from fastapi import Depends
from app.repositories.event_repository import EventRepository, InMemoryEventRepository
from app.services.event_service import EventService

_event_repository: EventRepository = InMemoryEventRepository()


def get_event_repository() -> EventRepository:
    return _event_repository


def get_event_service(repository: EventRepository = Depends(get_event_repository)) -> EventService:
    return EventService(repository)


def get_current_user_id() -> str:
    """Temporary unauthenticated local identity; replace with Cognito auth."""
    return get_settings().dev_organizer_id
