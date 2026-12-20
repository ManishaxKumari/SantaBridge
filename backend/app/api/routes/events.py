"""HTTP endpoints for basic event creation and retrieval."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    get_current_user_id, get_event_service, get_membership_service,
    get_participant_repository,
)
from app.repositories.participant_repository import ParticipantRepository
from app.schemas.events import EventCreate, EventInvitePreview, EventResponse
from app.schemas.invitations import MyEventsResponse
from app.services.event_service import DeadlineSchedulingError, EventNotFoundError, EventService
from app.services.membership_service import MembershipService

router = APIRouter(prefix="/events", tags=["events"])


@router.get("/me", response_model=MyEventsResponse)
def list_my_events(
    service: MembershipService = Depends(get_membership_service),
    user_id: str = Depends(get_current_user_id),
) -> MyEventsResponse:
    """List memberships for the identity in the verified Cognito token."""
    return MyEventsResponse(items=service.list_my_events(user_id))


@router.get("/{event_id}/invite", response_model=EventInvitePreview)
def get_event_invite_preview(
    event_id: str,
    service: EventService = Depends(get_event_service),
    _user_id: str = Depends(get_current_user_id),
) -> EventInvitePreview:
    """Return only the event details needed before an invitee joins."""
    try:
        event = service.get_event(event_id)
        return EventInvitePreview(
            event_id=event.event_id,
            name=event.name,
            budget=event.budget,
            join_deadline=event.join_deadline,
            status=event.status,
            active_participant_count=event.active_participant_count,
        )
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc


@router.post("", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def create_event(
    request: EventCreate,
    service: EventService = Depends(get_event_service),
    organizer_id: str = Depends(get_current_user_id),
) -> EventResponse:
    try:
        return service.create_event(request, organizer_id)
    except DeadlineSchedulingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Event deadline scheduling is temporarily unavailable. Please retry.",
        ) from exc


@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: str,
    service: EventService = Depends(get_event_service),
    user_id: str = Depends(get_current_user_id),
    participants: ParticipantRepository = Depends(get_participant_repository),
) -> EventResponse:
    try:
        event = service.get_event(event_id)
        member = participants.get_by_user(event_id, user_id)
        if event.organizer_id != user_id and (member is None or member.status != "active"):
            raise HTTPException(status_code=404, detail="Event not found.")
        return event
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event not found.",
        ) from exc
