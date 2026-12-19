"""Participant request and response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ParticipantJoinRequest(BaseModel):
    """Development-only join identity; production must use verified auth context."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)

    @field_validator("user_id", "display_name")
    @classmethod
    def fields_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field cannot be empty.")
        return value


class ParticipantResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    participant_id: str
    event_id: str
    display_name: str
    status: Literal["active", "withdrawn"]
    joined_at: datetime


class ParticipantListResponse(BaseModel):
    items: list[ParticipantResponse]
    next_cursor: str | None = None


class ParticipantWithdrawalResponse(ParticipantResponse):
    active_participant_count: int = Field(ge=0)


class ParticipantWithdrawalRequest(BaseModel):
    """Temporary identity input; production derives this from verified auth."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str = Field(min_length=1, max_length=128)
    expected_draw_version: int | None = Field(default=None, ge=0)

    @field_validator("user_id")
    @classmethod
    def user_id_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("user_id cannot be empty.")
        return value
