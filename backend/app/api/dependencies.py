"""Shared API dependencies; replaceable in tests and future app wiring."""

from app.core.config import get_settings
from fastapi import Depends, HTTPException
from app.core.dynamodb import create_dynamodb_resource
from app.repositories.event_repository import (
    DynamoDBEventRepository,
    EventRepository,
    InMemoryEventRepository,
)
from app.repositories.participant_repository import (
    DynamoDBParticipantRepository,
    InMemoryParticipantRepository,
    ParticipantRepository,
)
from app.repositories.wishlist_repository import (
    DynamoDBWishlistRepository,
    InMemoryWishlistRepository,
    WishlistRepository,
)
from app.repositories.settings_repository import (
    DynamoDBSettingsRepository,
    InMemorySettingsRepository,
    SettingsRepository,
)
from app.repositories.draw_repository import (
    DrawRepository,
    DynamoDBDrawRepository,
    InMemoryDrawRepository,
)
from app.repositories.invitation_repository import (
    DynamoDBInvitationRepository,
    InMemoryInvitationRepository,
    InvitationRepository,
)
from app.repositories.rate_limit_repository import (
    DynamoDBRateLimitRepository,
    InMemoryRateLimitRepository,
    RateLimitRepository,
)
from app.repositories.private_repository import (
    DynamoDBPrivateRepository,
    InMemoryPrivateRepository,
    PrivateRepository,
)
from app.services.event_service import EventService
from app.services.participant_service import ParticipantService
from app.services.wishlist_service import WishlistService
from app.services.settings_service import SettingsService
from app.services.draw_service import DrawService
from app.services.withdrawal_service import WithdrawalService
from app.services.membership_service import InvitationService, MembershipService
from app.services.private_service import PrivateService
from app.services.deadline_scheduler import DeadlineScheduler
import boto3
from app.core.auth import (
    CognitoAuthService, CognitoConfigurationError, CognitoPrincipal,
    get_current_principal,
)

def _build_event_and_participant_repositories() -> tuple[
    EventRepository, ParticipantRepository
]:
    settings = get_settings()
    if settings.storage_backend == "memory":
        return InMemoryEventRepository(), InMemoryParticipantRepository()
    if settings.storage_backend == "dynamodb":
        table = create_dynamodb_resource(settings).Table(settings.dynamodb_table_name)
        return DynamoDBEventRepository(table), DynamoDBParticipantRepository(table)
    raise ValueError("STORAGE_BACKEND must be either 'memory' or 'dynamodb'.")


_settings = get_settings()
if _settings.storage_backend == "dynamodb":
    _dynamodb_table = create_dynamodb_resource(_settings).Table(
        _settings.dynamodb_table_name
    )
    _event_repository: EventRepository = DynamoDBEventRepository(_dynamodb_table)
    _participant_repository: ParticipantRepository = DynamoDBParticipantRepository(
        _dynamodb_table
    )
    _wishlist_repository: WishlistRepository = DynamoDBWishlistRepository(_dynamodb_table)
    _settings_repository: SettingsRepository = DynamoDBSettingsRepository(_dynamodb_table)
    _draw_repository: DrawRepository = DynamoDBDrawRepository(_dynamodb_table)
    _invitation_repository: InvitationRepository = DynamoDBInvitationRepository(_dynamodb_table)
    _rate_limit_repository: RateLimitRepository = DynamoDBRateLimitRepository(_dynamodb_table)
    _private_table = create_dynamodb_resource(_settings).Table(
        _settings.dynamodb_private_table_name
    )
    _private_repository: PrivateRepository = DynamoDBPrivateRepository(
        _private_table, _dynamodb_table
    )
else:
    _event_repository, _participant_repository = _build_event_and_participant_repositories()
    _wishlist_repository = InMemoryWishlistRepository()
    _settings_repository = InMemorySettingsRepository()
    _draw_repository = InMemoryDrawRepository()
    _invitation_repository = InMemoryInvitationRepository()
    _rate_limit_repository = InMemoryRateLimitRepository()
    _private_repository = InMemoryPrivateRepository()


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


def get_invitation_repository() -> InvitationRepository:
    return _invitation_repository


def get_rate_limit_repository() -> RateLimitRepository:
    return _rate_limit_repository


def get_private_repository() -> PrivateRepository:
    return _private_repository


def get_event_service(repository: EventRepository = Depends(get_event_repository)) -> EventService:
    settings = get_settings()
    scheduler = None
    if settings.storage_backend == "dynamodb" and settings.deadline_function_arn and settings.scheduler_target_role_arn:
        scheduler = DeadlineScheduler(
            boto3.client("scheduler", region_name=settings.aws_region),
            settings.deadline_function_arn,
            settings.scheduler_target_role_arn,
        )
    return EventService(repository, scheduler)


def get_participant_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
) -> ParticipantService:
    return ParticipantService(event_repository, participant_repository)


def get_membership_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
) -> MembershipService:
    return MembershipService(event_repository, participant_repository)


def get_invitation_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    invitation_repository: InvitationRepository = Depends(get_invitation_repository),
    rate_limit_repository: RateLimitRepository = Depends(get_rate_limit_repository),
) -> InvitationService:
    return InvitationService(
        event_repository, participant_repository, invitation_repository, rate_limit_repository
    )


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


def get_private_service(
    event_repository: EventRepository = Depends(get_event_repository),
    participant_repository: ParticipantRepository = Depends(get_participant_repository),
    private_repository: PrivateRepository = Depends(get_private_repository),
    draw_service: DrawService = Depends(get_draw_service),
) -> PrivateService:
    return PrivateService(
        event_repository, participant_repository, private_repository, draw_service
    )


def get_current_user_id(
    principal: CognitoPrincipal = Depends(get_current_principal),
) -> str:
    """Return the verified Cognito ``sub``; clients cannot select this value."""
    return principal.subject


def get_auth_service() -> CognitoAuthService:
    try:
        return CognitoAuthService()
    except CognitoConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
