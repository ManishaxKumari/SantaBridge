"""Shared API dependencies; replaceable in tests and future app wiring."""

from app.core.config import get_settings
from fastapi import Depends
from app.repositories.event_repository import EventRepository, InMemoryEventRepository
from app.repositories.participant_repository import (
    InMemoryParticipantRepository,
    ParticipantRepository,
)
from app.services.event_service import EventService
from app.services.participant_service import ParticipantService

_event_repository: EventRepository = InMemoryEventRepository()
_participant_repository: ParticipantRepository = InMemoryParticipantRepository()


def get_event_repository() -> EventRepository:
    return _event_repository


def get_participant_repository() -> ParticipantRepository:
    return _participant_repository


def get_event_service(repository: EventRepository = Depends(get_event_repository)) -> EventService:
    return EventService(repository)


def get_participant_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
) -> ParticipantService:
    return ParticipantService(event_repository, participant_repository)


def get_current_user_id() -> str:
    """Temporary unauthenticated local identity; replace with Cognito auth."""
    return get_settings().dev_organizer_id
