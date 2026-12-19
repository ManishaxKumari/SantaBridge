"""Participant request and response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ParticipantJoinRequest(BaseModel):
    """Join data; legacy user_id is optional and ignored by the route."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str | None = Field(default=None, min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)

    @field_validator("user_id", "display_name")
    @classmethod
    def fields_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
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
    """Withdrawal version input; legacy user_id is optional and ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str | None = Field(default=None, min_length=1, max_length=128)
    expected_draw_version: int | None = Field(default=None, ge=0)

    @field_validator("user_id")
    @classmethod
    def user_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("user_id cannot be empty.")
        return value
