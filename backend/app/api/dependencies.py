"""Shared API dependencies; replaceable in tests and future app wiring."""

from app.core.config import get_settings
from fastapi import Depends
from app.repositories.event_repository import EventRepository, InMemoryEventRepository
from app.repositories.participant_repository import (
    InMemoryParticipantRepository,
    ParticipantRepository,
)
from app.repositories.wishlist_repository import InMemoryWishlistRepository, WishlistRepository
from app.repositories.settings_repository import InMemorySettingsRepository, SettingsRepository
from app.repositories.draw_repository import DrawRepository, InMemoryDrawRepository
from app.services.event_service import EventService
from app.services.participant_service import ParticipantService
from app.services.wishlist_service import WishlistService
from app.services.settings_service import SettingsService
from app.services.draw_service import DrawService
from app.services.withdrawal_service import WithdrawalService

_event_repository: EventRepository = InMemoryEventRepository()
_participant_repository: ParticipantRepository = InMemoryParticipantRepository()
_wishlist_repository: WishlistRepository = InMemoryWishlistRepository()
_settings_repository: SettingsRepository = InMemorySettingsRepository()
_draw_repository: DrawRepository = InMemoryDrawRepository()


def get_event_repository() -> EventRepository:
    return _event_repository


def get_participant_repository() -> ParticipantRepository:
    return _participant_repository


def get_wishlist_repository() -> WishlistRepository:
    return _wishlist_repository


def get_settings_repository() -> SettingsRepository:
    return _settings_repository


def get_draw_repository() -> DrawRepository:
    return _draw_repository


def get_event_service(repository: EventRepository = Depends(get_event_repository)) -> EventService:
    return EventService(repository)


def get_participant_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
) -> ParticipantService:
    return ParticipantService(event_repository, participant_repository)


def get_wishlist_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    wishlist_repository: WishlistRepository = Depends(get_wishlist_repository),
) -> WishlistService:
    return WishlistService(event_repository, participant_repository, wishlist_repository)


def get_settings_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    settings_repository: SettingsRepository = Depends(get_settings_repository),
) -> SettingsService:
    return SettingsService(event_repository, participant_repository, settings_repository)


def get_draw_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    settings_repository: SettingsRepository = Depends(get_settings_repository),
    draw_repository: DrawRepository = Depends(get_draw_repository),
) -> DrawService:
    return DrawService(
        event_repository,
        participant_repository,
        settings_repository,
        draw_repository,
    )


def get_withdrawal_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    settings_repository: SettingsRepository = Depends(get_settings_repository),
    draw_repository: DrawRepository = Depends(get_draw_repository),
) -> WithdrawalService:
    return WithdrawalService(
        event_repository,
        participant_repository,
        settings_repository,
        draw_repository,
    )


def get_current_user_id() -> str:
    """Temporary unauthenticated local identity; replace with Cognito auth."""
    return get_settings().dev_organizer_id
