"""Organizer endpoint for generating a private draw."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user_id, get_draw_service
from app.matching import MatchingError
from app.schemas.draws import DrawCreateRequest, DrawResponse
from app.services.draw_service import (
    DrawAccessError,
    DrawConflictError,
    DrawPersistenceError,
    DrawService,
    InsufficientParticipantsError,
)
from app.services.event_service import EventNotFoundError

router = APIRouter(prefix="/events/{event_id}/draws", tags=["draws"])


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
