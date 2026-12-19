"""Cognito passwordless flows and verification of Cognito access tokens."""

from dataclasses import dataclass
from functools import lru_cache

import boto3
import jwt
from botocore.exceptions import ClientError
from fastapi import Depends, HTTPException, status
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


def cognito_client():
    settings = get_settings()
    _cognito_config()
    return boto3.client("cognito-idp", region_name=settings.aws_region)


def safe_cognito_error(error: ClientError) -> CognitoOperationError:
    """Translate AWS errors without returning provider details or secrets."""
    code = error.response.get("Error", {}).get("Code", "")
    public_messages = {
        "UsernameExistsException": "An account already exists for this phone number.",
        "CodeMismatchException": "The verification code is invalid.",
        "ExpiredCodeException": "The verification code has expired.",
        "UserNotFoundException": "The phone number or verification code is invalid.",
        "NotAuthorizedException": "The phone number or verification code is invalid.",
        "InvalidParameterException": "The request is not valid for this account.",
        "TooManyRequestsException": "Too many attempts. Try again later.",
        "LimitExceededException": "Too many attempts. Try again later.",
        "CodeDeliveryFailureException": "The verification message could not be delivered.",
        "InvalidSmsRoleAccessPolicyException": "Cognito SMS delivery is not configured.",
        "InvalidSmsRoleTrustRelationshipException": "Cognito SMS delivery is not configured.",
        "UserLambdaValidationException": "The requested account change was rejected.",
    }
    status_code = 400
    if code in {"TooManyRequestsException", "LimitExceededException"}:
        status_code = 429
    elif code in {
        "CodeDeliveryFailureException", "InvalidSmsRoleAccessPolicyException",
        "InvalidSmsRoleTrustRelationshipException",
    }:
        status_code = 503
    return CognitoOperationError(
        public_messages.get(code, "The authentication request failed."), status_code
    )


class CognitoAuthService:
    """Adapter around Cognito's phone OTP and verified-email operations."""

    def __init__(self, client=None) -> None:
        self._pool_id, self._client_id, _ = _cognito_config()
        self._client = client or cognito_client()

    def register_phone(self, phone_number: str, name: str) -> dict[str, object]:
        try:
            response = self._client.sign_up(
                ClientId=self._client_id,
                Username=phone_number,
                UserAttributes=[
                    {"Name": "phone_number", "Value": phone_number},
                    {"Name": "name", "Value": name},
                ],
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc
        delivery = response.get("CodeDeliveryDetails", {})
        return {
            "user_sub": response.get("UserSub"),
            "confirmation_required": not bool(response.get("UserConfirmed")),
            "delivery_medium": delivery.get("DeliveryMedium"),
            "destination": delivery.get("Destination"),
        }

    def confirm_registration(self, phone_number: str, code: str) -> None:
        try:
            self._client.confirm_sign_up(
                ClientId=self._client_id, Username=phone_number, ConfirmationCode=code
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc

    def request_login_code(self, phone_number: str) -> dict[str, object]:
        try:
            response = self._client.initiate_auth(
                ClientId=self._client_id,
                AuthFlow="USER_AUTH",
                AuthParameters={
                    "USERNAME": phone_number,
                    "PREFERRED_CHALLENGE": "SMS_OTP",
                },
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc
        challenge = response.get("ChallengeName")
        if challenge != "SMS_OTP" or not response.get("Session"):
            raise CognitoOperationError("Phone OTP login is not available for this account.")
        return {"challenge": "SMS_OTP", "session": response["Session"]}

    def verify_login_code(self, phone_number: str, session: str, code: str) -> dict[str, object]:
        try:
            response = self._client.respond_to_auth_challenge(
                ClientId=self._client_id,
                ChallengeName="SMS_OTP",
                Session=session,
                ChallengeResponses={"USERNAME": phone_number, "SMS_OTP_CODE": code},
            )
        except ClientError as exc:
            raise safe_cognito_error(exc) from exc
        result = response.get("AuthenticationResult")
        if not result or not result.get("AccessToken") or not result.get("IdToken"):
            raise CognitoOperationError("Phone OTP verification did not complete login.")
        return {
            "access_token": result["AccessToken"],
            "id_token": result["IdToken"],
            "refresh_token": result.get("RefreshToken"),
            "token_type": result.get("TokenType", "Bearer"),
            "expires_in": result.get("ExpiresIn", 3600),
        }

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
