"""Request and response schemas for Cognito authentication."""

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


OtpCode = Annotated[str, StringConstraints(pattern=r"^\d{6,8}$")]


class AuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AuthMessageResponse(BaseModel):
    message: str


class AuthenticatedIdentityResponse(BaseModel):
    """Minimal identity confirmation returned after JWT verification."""

    sub: str


class AddEmailRequest(AuthRequest):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class VerifyEmailRequest(AuthRequest):
    code: OtpCode
