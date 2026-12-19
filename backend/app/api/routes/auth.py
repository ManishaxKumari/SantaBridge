"""Phone OTP registration/login and verified-email management."""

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
    PhoneLoginRequest,
    PhoneLoginStartedResponse,
    PhoneLoginVerifyRequest,
    PhoneOtpRequest,
    PhoneRegistrationRequest,
    RegistrationStartedResponse,
    TokenResponse,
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


@router.post("/register/phone", response_model=RegistrationStartedResponse, status_code=202)
def register_phone(
    request: PhoneRegistrationRequest,
    service: CognitoAuthService = Depends(get_auth_service),
) -> RegistrationStartedResponse:
    try:
        result = service.register_phone(request.phone_number, request.name)
        return RegistrationStartedResponse(**result)
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)


@router.post("/register/phone/confirm", response_model=AuthMessageResponse)
def confirm_phone_registration(
    request: PhoneOtpRequest,
    service: CognitoAuthService = Depends(get_auth_service),
) -> AuthMessageResponse:
    try:
        service.confirm_registration(request.phone_number, request.code)
        return AuthMessageResponse(message="Phone number verified.")
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)


@router.post("/login/phone", response_model=PhoneLoginStartedResponse, status_code=202)
def request_phone_login(
    request: PhoneLoginRequest,
    service: CognitoAuthService = Depends(get_auth_service),
) -> PhoneLoginStartedResponse:
    try:
        return PhoneLoginStartedResponse(**service.request_login_code(request.phone_number))
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)


@router.post("/login/phone/verify", response_model=TokenResponse)
def verify_phone_login(
    request: PhoneLoginVerifyRequest,
    service: CognitoAuthService = Depends(get_auth_service),
) -> TokenResponse:
    try:
        return TokenResponse(**service.verify_login_code(
            request.phone_number, request.session, request.code
        ))
    except (CognitoConfigurationError, CognitoOperationError) as exc:
        _raise_cognito_http(exc)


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
