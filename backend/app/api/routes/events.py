"""HTTP endpoints for basic event creation and retrieval."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user_id, get_event_service
from app.schemas.events import EventCreate, EventResponse
from app.services.event_service import EventNotFoundError, EventService

router = APIRouter(prefix="/events", tags=["events"])


@router.post("", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def create_event(
    request: EventCreate,
    service: EventService = Depends(get_event_service),
    organizer_id: str = Depends(get_current_user_id),
) -> EventResponse:
    return service.create_event(request, organizer_id)


@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: str,
    service: EventService = Depends(get_event_service),
) -> EventResponse:
    try:
        return service.get_event(event_id)
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found.",
        ) from exc
