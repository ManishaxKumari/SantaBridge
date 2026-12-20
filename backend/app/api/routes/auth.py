"""Cognito identity verification and verified-email management."""

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_auth_service
from app.core.auth import (
    CognitoAuthService,
    CognitoConfigurationError,
    CognitoOperationError,
    CognitoPrincipal,
    get_current_principal,
)
from app.schemas.auth import (
    AddEmailRequest,
    AuthenticatedIdentityResponse,
    AuthMessageResponse,
    VerifyEmailRequest,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/me", response_model=AuthenticatedIdentityResponse)
def get_my_identity(
    principal: CognitoPrincipal = Depends(get_current_principal),
) -> AuthenticatedIdentityResponse:
    """Confirm the caller's identity using only the verified access-token sub."""
    return AuthenticatedIdentityResponse(sub=principal.subject)


def _raise_cognito_http(exc: Exception) -> None:
    if isinstance(exc, CognitoConfigurationError):
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    if isinstance(exc, CognitoOperationError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    raise exc


@router.post("/me/email", response_model=AuthMessageResponse, status_code=202)
def add_email(
    request: AddEmailRequest,
    principal: CognitoPrincipal = Depends(get_current_principal),
    service: CognitoAuthService = Depends(get_auth_service),
) -> AuthMessageResponse:
    try:
        service.add_email_and_get_delivery(principal.access_token, request.email)
        return AuthMessageResponse(message="Email verification requested.")
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)


@router.post("/me/email/verify", response_model=AuthMessageResponse)
def verify_email(
    request: VerifyEmailRequest,
    principal: CognitoPrincipal = Depends(get_current_principal),
    service: CognitoAuthService = Depends(get_auth_service),
) -> AuthMessageResponse:
    try:
        service.verify_email(principal.access_token, request.code)
        return AuthMessageResponse(message="Email address verified.")
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)
