"""Cognito user-attribute operations and access-token verification."""

from dataclasses import dataclass
from functools import lru_cache

import boto3
import jwt
from botocore.exceptions import ClientError
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.core.config import get_settings


bearer_scheme = HTTPBearer(auto_error=False)


class CognitoConfigurationError(RuntimeError):
    """Required Cognito pool configuration is missing."""


class CognitoOperationError(RuntimeError):
    """A Cognito operation failed with a safe public error message."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class CognitoPrincipal:
    subject: str
    access_token: str
    claims: dict[str, object]


@dataclass(frozen=True)
class VerifiedCognitoIdentity:
    subject: str
    email: str
    email_verified: bool


def _cognito_config() -> tuple[str, str, str]:
    settings = get_settings()
    if not settings.cognito_user_pool_id or not settings.cognito_app_client_id:
        raise CognitoConfigurationError(
            "Cognito is not configured. Set COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID."
        )
    issuer = (
        f"https://cognito-idp.{settings.aws_region}.amazonaws.com/"
        f"{settings.cognito_user_pool_id}"
    )
    return settings.cognito_user_pool_id, settings.cognito_app_client_id, issuer


@lru_cache(maxsize=4)
def _jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_keys=True)


def authenticate_access_token(token: str) -> CognitoPrincipal:
    """Verify signature, issuer, expiry, token use, and app-client binding."""
    _, client_id, issuer = _cognito_config()
    try:
        signing_key = _jwks_client(issuer).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"verify_aud": False, "require": ["exp", "iat", "sub", "iss"]},
        )
    except (jwt.PyJWTError, jwt.PyJWKClientError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if claims.get("token_use") != "access" or claims.get("client_id") != client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return CognitoPrincipal(subject=subject, access_token=token, claims=claims)


def authenticate_id_token(token: str, expected_subject: str) -> VerifiedCognitoIdentity:
    """Validate the OIDC ID token before using profile claims such as email."""
    _, client_id, issuer = _cognito_config()
    try:
        signing_key = _jwks_client(issuer).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=client_id,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except (jwt.PyJWTError, jwt.PyJWKClientError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Cognito identity token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if claims.get("token_use") != "id" or claims.get("sub") != expected_subject:
        raise HTTPException(status_code=401, detail="Cognito identity does not match the access token.")
    email = claims.get("email")
    verified = claims.get("email_verified") in (True, "true")
    if not isinstance(email, str) or not email or not verified:
        raise HTTPException(
            status_code=403,
            detail={"code": "verified_email_required", "message": "A verified Cognito email is required."},
        )
    return VerifiedCognitoIdentity(subject=expected_subject, email=email, email_verified=True)


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> CognitoPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer access token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return authenticate_access_token(credentials.credentials)
    except CognitoConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc


def get_verified_cognito_identity(
    principal: CognitoPrincipal = Depends(get_current_principal),
    id_token: str | None = Header(default=None, alias="X-Cognito-ID-Token"),
) -> VerifiedCognitoIdentity:
    if not id_token:
        raise HTTPException(
            status_code=401,
            detail="Verified Cognito ID token required for profile operations.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return authenticate_id_token(id_token, principal.subject)


def cognito_client():
    settings = get_settings()
    _cognito_config()
    return boto3.client("cognito-idp", region_name=settings.aws_region)


def safe_cognito_error(error: ClientError) -> CognitoOperationError:
    """Translate AWS errors without returning provider details or secrets."""
    code = error.response.get("Error", {}).get("Code", "")
    public_messages = {
        "UsernameExistsException": "An account already exists for this sign-in address.",
        "CodeMismatchException": "The verification code is invalid.",
        "ExpiredCodeException": "The verification code has expired.",
        "UserNotFoundException": "The account or verification code is invalid.",
        "NotAuthorizedException": "The account or verification code is invalid.",
        "InvalidParameterException": "The request is not valid for this account.",
        "TooManyRequestsException": "Too many attempts. Try again later.",
        "LimitExceededException": "Too many attempts. Try again later.",
        "CodeDeliveryFailureException": "The verification email could not be delivered.",
        "UserLambdaValidationException": "The requested account change was rejected.",
    }
    status_code = 400
    if code in {"TooManyRequestsException", "LimitExceededException"}:
        status_code = 429
    elif code in {
        "CodeDeliveryFailureException",
    }:
        status_code = 503
    return CognitoOperationError(
        public_messages.get(code, "The authentication request failed."), status_code
    )


class CognitoAuthService:
    """Adapter around Cognito verified-email operations."""

    def __init__(self, client=None) -> None:
        self._pool_id, self._client_id, _ = _cognito_config()
        self._client = client or cognito_client()

    def add_email_and_get_delivery(self, access_token: str, email: str) -> dict[str, object]:
        try:
            response = self._client.update_user_attributes(
                AccessToken=access_token,
                UserAttributes=[{"Name": "email", "Value": email}],
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc
        delivery = response.get("CodeDeliveryDetails", {})
        return {
            "delivery_medium": delivery.get("DeliveryMedium"),
            "destination": delivery.get("Destination"),
        }

    def verify_email(self, access_token: str, code: str) -> None:
        try:
            self._client.verify_user_attribute(
                AccessToken=access_token, AttributeName="email", Code=code
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc
