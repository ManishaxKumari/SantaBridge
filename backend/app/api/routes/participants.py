"""Participant joining, roster retrieval, and supported withdrawal endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    get_current_user_id, get_event_repository, get_participant_repository,
    get_invitation_service, get_participant_service, get_withdrawal_service,
)
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.rate_limit_repository import RateLimitExceededError
from app.matching import MatchingError
from app.schemas.draws import RecoveryResponse
from app.schemas.invitations import InvitationJoinRequest
from app.schemas.participants import (
    ParticipantListResponse,
    ParticipantResponse,
    ParticipantWithdrawalRequest,
    ParticipantWithdrawalResponse,
)
from app.services.event_service import EventNotFoundError
from app.services.participant_service import (
    JoinDeadlinePassedError,
    ParticipantConflictError,
    ParticipantService,
)
from app.services.membership_service import InvitationNotFoundError, InvitationService
from app.services.draw_service import (
    DrawConflictError,
    DrawPersistenceError,
    InsufficientParticipantsError,
)
from app.services.withdrawal_service import WithdrawalService

router = APIRouter(tags=["participants"])


@router.post(
    "/events/{event_id}/join",
    response_model=ParticipantResponse,
    status_code=status.HTTP_201_CREATED,
)
def join_event(
    event_id: str,
    request: InvitationJoinRequest,
    service: InvitationService = Depends(get_invitation_service),
    user_id: str = Depends(get_current_user_id),
) -> ParticipantResponse:
    try:
        return service.join(
            request.code, user_id, request.display_name, expected_event_id=event_id
        )
    except InvitationNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Invitation is invalid or expired.") from exc
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Invitation is invalid or expired.") from exc
    except JoinDeadlinePassedError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    except ParticipantConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "invitation_rate_limited", "message": str(exc)},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "invitation_rate_limited", "message": str(exc)},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


@router.get("/events/{event_id}/participants", response_model=ParticipantListResponse)
def list_participants(
    event_id: str,
    service: ParticipantService = Depends(get_participant_service),
    user_id: str = Depends(get_current_user_id),
    events: EventRepository = Depends(get_event_repository),
    participants: ParticipantRepository = Depends(get_participant_repository),
) -> ParticipantListResponse:
    try:
        event = events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        member = participants.get_by_user(event_id, user_id)
        if event.organizer_id != user_id and (member is None or member.status != "active"):
            raise HTTPException(status_code=404, detail="Event not found.")
        return ParticipantListResponse(items=service.list_event_participants(event_id))
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc


@router.post(
    "/events/{event_id}/participants/me/withdraw",
    response_model=ParticipantWithdrawalResponse | RecoveryResponse,
)
def withdraw_participant(
    event_id: str,
    request: ParticipantWithdrawalRequest,
    service: WithdrawalService = Depends(get_withdrawal_service),
    user_id: str = Depends(get_current_user_id),
) -> ParticipantWithdrawalResponse | RecoveryResponse:
    try:
        return service.withdraw(
            event_id, user_id, request.expected_draw_version
        )
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event or participant not found.") from exc
    except InsufficientParticipantsError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "insufficient_participants", "message": str(exc)},
        ) from exc
    except DrawConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "withdrawal_conflict", "message": str(exc)},
        ) from exc
    except MatchingError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "recovery_impossible", "message": str(exc)},
        ) from exc
    except DrawPersistenceError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "recovery_persistence_failed", "message": str(exc)},
        ) from exc
    except ParticipantConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
