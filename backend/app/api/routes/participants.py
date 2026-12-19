"""Participant joining, roster retrieval, and supported withdrawal endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_participant_service, get_withdrawal_service
from app.matching import MatchingError
from app.schemas.draws import RecoveryResponse
from app.schemas.participants import (
    ParticipantJoinRequest,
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
    request: ParticipantJoinRequest,
    service: ParticipantService = Depends(get_participant_service),
) -> ParticipantResponse:
    try:
        return service.join_event(event_id, request)
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except JoinDeadlinePassedError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    except ParticipantConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/events/{event_id}/participants", response_model=ParticipantListResponse)
def list_participants(
    event_id: str,
    service: ParticipantService = Depends(get_participant_service),
) -> ParticipantListResponse:
    try:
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
) -> ParticipantWithdrawalResponse | RecoveryResponse:
    try:
        return service.withdraw(
            event_id, request.user_id, request.expected_draw_version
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
