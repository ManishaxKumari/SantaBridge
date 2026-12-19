"""Request and response schemas for Cognito authentication."""

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated, Literal


PhoneNumber = Annotated[str, StringConstraints(pattern=r"^\+[1-9]\d{7,14}$")]
OtpCode = Annotated[str, StringConstraints(pattern=r"^\d{6,8}$")]


class AuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PhoneRegistrationRequest(AuthRequest):
    phone_number: PhoneNumber
    name: str = Field(min_length=1, max_length=120)


class PhoneOtpRequest(AuthRequest):
    phone_number: PhoneNumber
    code: OtpCode


class PhoneLoginRequest(AuthRequest):
    phone_number: PhoneNumber


class PhoneLoginVerifyRequest(AuthRequest):
    phone_number: PhoneNumber
    session: str = Field(min_length=1, max_length=8192)
    code: OtpCode


class RegistrationStartedResponse(BaseModel):
    confirmation_required: bool
    delivery_medium: Literal["SMS"] | None = None
    destination: str | None = None


class AuthMessageResponse(BaseModel):
    message: str


class AuthenticatedIdentityResponse(BaseModel):
    """Minimal identity confirmation returned after JWT verification."""

    sub: str


class PhoneLoginStartedResponse(BaseModel):
    challenge: Literal["SMS_OTP"]
    session: str


class TokenResponse(BaseModel):
    access_token: str
    id_token: str
    refresh_token: str | None = None
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int = Field(gt=0)


class AddEmailRequest(AuthRequest):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class VerifyEmailRequest(AuthRequest):
    code: OtpCode
