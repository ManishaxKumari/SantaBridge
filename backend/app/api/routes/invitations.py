"""Invitation code creation, preview, join, and revocation endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user_id, get_invitation_service
from app.repositories.rate_limit_repository import RateLimitExceededError
from app.schemas.invitations import (
    InvitationCodeRequest,
    InvitationCreateRequest,
    InvitationListResponse,
    InvitationPreviewResponse,
    InvitationResponse,
    InvitationRevokedResponse,
)
from app.services.event_service import EventNotFoundError
from app.services.membership_service import (
    InvitationAuthorizationError,
    InvitationNotFoundError,
    InvitationService,
)
from app.services.participant_service import ParticipantConflictError

router = APIRouter(tags=["invitations"])


@router.get("/events/{event_id}/invitations", response_model=InvitationListResponse)
def list_invitations(
    event_id: str,
    service: InvitationService = Depends(get_invitation_service),
    user_id: str = Depends(get_current_user_id),
) -> InvitationListResponse:
    try:
        return InvitationListResponse(items=service.list_for_event(event_id, user_id))
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except InvitationAuthorizationError as exc:
        raise HTTPException(status_code=403, detail="Only the event organizer can manage invitations.") from exc


@router.post(
    "/events/{event_id}/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    event_id: str,
    request: InvitationCreateRequest,
    service: InvitationService = Depends(get_invitation_service),
    user_id: str = Depends(get_current_user_id),
) -> InvitationResponse:
    try:
        return InvitationResponse(**service.create(event_id, user_id, request.expires_in_hours))
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except InvitationAuthorizationError as exc:
        raise HTTPException(status_code=403, detail="Only the event organizer can manage invitations.") from exc
    except ParticipantConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "invitation_rate_limited", "message": str(exc)},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


@router.delete(
    "/events/{event_id}/invitations/{invitation_id}",
    response_model=InvitationRevokedResponse,
)
def revoke_invitation(
    event_id: str,
    invitation_id: str,
    service: InvitationService = Depends(get_invitation_service),
    user_id: str = Depends(get_current_user_id),
) -> InvitationRevokedResponse:
    try:
        if not service.revoke(event_id, invitation_id, user_id):
            raise HTTPException(status_code=404, detail="Invitation not found or no longer active.")
        return InvitationRevokedResponse(invitation_id=invitation_id, event_id=event_id)
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except InvitationAuthorizationError as exc:
        raise HTTPException(status_code=403, detail="Only the event organizer can manage invitations.") from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "invitation_rate_limited", "message": str(exc)},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


@router.post("/invitations/resolve", response_model=InvitationPreviewResponse)
def resolve_invitation(
    request: InvitationCodeRequest,
    service: InvitationService = Depends(get_invitation_service),
    _user_id: str = Depends(get_current_user_id),
) -> InvitationPreviewResponse:
    try:
        return service.resolve(request.code, _user_id)
    except InvitationNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Invitation is invalid or expired.") from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "invitation_rate_limited", "message": str(exc)},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


