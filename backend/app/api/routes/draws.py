"""Organizer endpoint for generating a private draw."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import get_current_user_id, get_draw_service
from app.matching import MatchingError
from app.schemas.draws import (
    AssignmentResponse,
    DrawCreateRequest,
    DrawResponse,
    RevealRequest,
    RevealResponse,
)
from app.services.draw_service import (
    DrawAccessError,
    DrawConflictError,
    DrawPersistenceError,
    DrawService,
    InsufficientParticipantsError,
    AssignmentAccessError,
)
from app.services.event_service import EventNotFoundError

router = APIRouter(prefix="/events/{event_id}/draws", tags=["draws"])
assignments_router = APIRouter(
    prefix="/events/{event_id}/assignments", tags=["assignments"]
)


@router.post("", response_model=DrawResponse, status_code=status.HTTP_201_CREATED)
def create_draw(
    event_id: str,
    request: DrawCreateRequest,
    service: DrawService = Depends(get_draw_service),
    user_id: str = Depends(get_current_user_id),
) -> DrawResponse:
    try:
        return service.generate_draw(event_id, user_id, request.expected_draw_version)
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except DrawAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "organizer_required", "message": str(exc)},
        ) from exc
    except (DrawConflictError, InsufficientParticipantsError) as exc:
        code = (
            "insufficient_participants"
            if isinstance(exc, InsufficientParticipantsError)
            else "draw_conflict"
        )
        raise HTTPException(
            status_code=409,
            detail={"code": code, "message": str(exc)},
        ) from exc
    except MatchingError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "matching_failed", "message": str(exc)},
        ) from exc
    except DrawPersistenceError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "draw_persistence_failed", "message": str(exc)},
        ) from exc


@router.post(
    "/{draw_version}/reveal",
    response_model=RevealResponse,
    status_code=status.HTTP_200_OK,
)
def reveal_draw(
    event_id: str,
    draw_version: int,
    request: RevealRequest,
    service: DrawService = Depends(get_draw_service),
    user_id: str = Depends(get_current_user_id),
) -> RevealResponse:
    try:
        return service.reveal_draw(
            event_id,
            user_id,
            draw_version,
            request.expected_draw_version,
        )
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except DrawAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "organizer_required", "message": str(exc)},
        ) from exc
    except DrawConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "draw_not_revealable", "message": str(exc)},
        ) from exc


@assignments_router.get("/me", response_model=AssignmentResponse)
def get_my_assignment(
    event_id: str,
    user_id: str = Query(min_length=1, max_length=128),
    service: DrawService = Depends(get_draw_service),
) -> AssignmentResponse:
    try:
        return service.get_my_assignment(event_id, user_id)
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except AssignmentAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "participant_required", "message": str(exc)},
        ) from exc
    except DrawConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "assignment_unavailable", "message": str(exc)},
        ) from exc
