"""Profile, address, and event-consent endpoints with caller-scoped access."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.dependencies import get_private_service
from app.core.auth import VerifiedCognitoIdentity, get_verified_cognito_identity
from app.repositories.private_repository import (
    PrivateRepositoryConflictError,
    PrivateRepositoryNotFoundError,
)
from app.schemas.private import (
    AddressCreate,
    AddressListResponse,
    AddressResponse,
    AddressUpdate,
    DeliveryAddressResponse,
    EventPrivacyResponse,
    EventPrivacyUpdate,
    MemberContactResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.services.draw_service import AssignmentAccessError, DrawConflictError
from app.services.event_service import EventNotFoundError
from app.services.private_service import PrivateAccessError, PrivateService


router = APIRouter(tags=["profiles and privacy"])


def _raise_private_error(exc: Exception) -> None:
    if isinstance(exc, EventNotFoundError):
        raise HTTPException(404, detail={"code": "event_not_found", "message": "Event not found."}) from exc
    if isinstance(exc, PrivateAccessError):
        raise HTTPException(403, detail={"code": "private_access_denied", "message": str(exc)}) from exc
    if isinstance(exc, PrivateRepositoryNotFoundError):
        raise HTTPException(404, detail={"code": "private_record_not_found", "message": "Private record not found."}) from exc
    if isinstance(exc, PrivateRepositoryConflictError):
        raise HTTPException(409, detail={"code": "private_state_conflict", "message": str(exc)}) from exc
    if isinstance(exc, AssignmentAccessError):
        raise HTTPException(403, detail={"code": "participant_required", "message": str(exc)}) from exc
    if isinstance(exc, DrawConflictError):
        raise HTTPException(409, detail={"code": "assignment_unavailable", "message": str(exc)}) from exc
    raise exc


@router.get("/users/me/profile", response_model=ProfileResponse)
def get_my_profile(
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> ProfileResponse:
    return service.get_profile(identity.subject, identity.email)


@router.put("/users/me/profile", response_model=ProfileResponse)
def save_my_profile(
    request: ProfileUpdate,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> ProfileResponse:
    return service.save_profile(identity.subject, identity.email, request)


@router.get("/users/me/addresses", response_model=AddressListResponse)
def list_my_addresses(
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> AddressListResponse:
    try:
        return AddressListResponse(items=service.list_addresses(identity.subject))
    except (PrivateRepositoryConflictError, PrivateRepositoryNotFoundError) as exc:
        _raise_private_error(exc)


@router.post("/users/me/addresses", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def create_my_address(
    request: AddressCreate,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> AddressResponse:
    try:
        return service.create_address(identity.subject, request)
    except (PrivateRepositoryConflictError, PrivateRepositoryNotFoundError) as exc:
        _raise_private_error(exc)


@router.put("/users/me/addresses/{address_id}", response_model=AddressResponse)
def update_my_address(
    address_id: str,
    request: AddressUpdate,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> AddressResponse:
    try:
        return service.update_address(identity.subject, address_id, request)
    except (PrivateRepositoryConflictError, PrivateRepositoryNotFoundError) as exc:
        _raise_private_error(exc)


@router.delete("/users/me/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_address(
    address_id: str,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> Response:
    try:
        service.delete_address(identity.subject, address_id)
    except (PrivateRepositoryConflictError, PrivateRepositoryNotFoundError) as exc:
        _raise_private_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/events/{event_id}/participants/me/privacy",
    response_model=EventPrivacyResponse,
)
def get_my_event_privacy(
    event_id: str,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> EventPrivacyResponse:
    try:
        return service.get_event_privacy(event_id, identity.subject)
    except (EventNotFoundError, PrivateAccessError) as exc:
        _raise_private_error(exc)


@router.put(
    "/events/{event_id}/participants/me/privacy",
    response_model=EventPrivacyResponse,
)
def save_my_event_privacy(
    event_id: str,
    request: EventPrivacyUpdate,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> EventPrivacyResponse:
    try:
        return service.save_event_privacy(event_id, identity.subject, request)
    except (
        EventNotFoundError, PrivateAccessError,
        PrivateRepositoryConflictError, PrivateRepositoryNotFoundError,
    ) as exc:
        _raise_private_error(exc)


@router.get(
    "/events/{event_id}/participants/{participant_id}/contact",
    response_model=MemberContactResponse,
)
def get_member_contact(
    event_id: str,
    participant_id: str,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> MemberContactResponse:
    try:
        return service.get_member_contact(event_id, identity.subject, participant_id)
    except (EventNotFoundError, PrivateAccessError) as exc:
        _raise_private_error(exc)


@router.get(
    "/events/{event_id}/assignments/me/delivery-address",
    response_model=DeliveryAddressResponse,
)
def get_assigned_recipient_address(
    event_id: str,
    identity: VerifiedCognitoIdentity = Depends(get_verified_cognito_identity),
    service: PrivateService = Depends(get_private_service),
) -> DeliveryAddressResponse:
    try:
        return service.get_recipient_delivery_address(event_id, identity.subject)
    except (
        EventNotFoundError,
        PrivateAccessError,
        AssignmentAccessError,
        DrawConflictError,
    ) as exc:
        _raise_private_error(exc)
