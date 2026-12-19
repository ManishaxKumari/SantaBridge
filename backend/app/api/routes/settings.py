"""Self-service preference and restriction endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_settings_service
from app.repositories.settings_repository import SettingsRepositoryConflictError
from app.schemas.settings import (
    PreferencesResponse,
    PreferencesUpdateRequest,
    RestrictionsResponse,
    RestrictionsUpdateRequest,
)
from app.services.event_service import EventNotFoundError
from app.services.settings_service import (
    InvalidParticipantReferenceError,
    SettingsAccessError,
    SettingsEventClosedError,
    SettingsService,
)

router = APIRouter(prefix="/events/{event_id}/participants/me", tags=["participant-settings"])


def _raise_http(exc: Exception) -> None:
    if isinstance(exc, EventNotFoundError):
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    if isinstance(exc, SettingsAccessError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, SettingsEventClosedError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, SettingsRepositoryConflictError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, InvalidParticipantReferenceError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise exc


@router.put("/preferences", response_model=PreferencesResponse)
def set_preferences(
    event_id: str,
    request: PreferencesUpdateRequest,
    service: SettingsService = Depends(get_settings_service),
) -> PreferencesResponse:
    try:
        return service.set_preferences(event_id, request)
    except (EventNotFoundError, SettingsAccessError, SettingsEventClosedError,
            InvalidParticipantReferenceError, SettingsRepositoryConflictError) as exc:
        _raise_http(exc)


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(
    event_id: str,
    user_id: str = Query(min_length=1, max_length=128),
    service: SettingsService = Depends(get_settings_service),
) -> PreferencesResponse:
    try:
        return service.get_preferences(event_id, user_id)
    except (EventNotFoundError, SettingsAccessError, SettingsEventClosedError) as exc:
        _raise_http(exc)


@router.put("/restrictions", response_model=RestrictionsResponse)
def set_restrictions(
    event_id: str,
    request: RestrictionsUpdateRequest,
    service: SettingsService = Depends(get_settings_service),
) -> RestrictionsResponse:
    try:
        return service.set_restrictions(event_id, request)
    except (EventNotFoundError, SettingsAccessError, SettingsEventClosedError,
            InvalidParticipantReferenceError, SettingsRepositoryConflictError) as exc:
        _raise_http(exc)


@router.get("/restrictions", response_model=RestrictionsResponse)
def get_restrictions(
    event_id: str,
    user_id: str = Query(min_length=1, max_length=128),
    service: SettingsService = Depends(get_settings_service),
) -> RestrictionsResponse:
    try:
        return service.get_restrictions(event_id, user_id)
    except (EventNotFoundError, SettingsAccessError, SettingsEventClosedError) as exc:
        _raise_http(exc)
