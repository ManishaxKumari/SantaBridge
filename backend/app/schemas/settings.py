"""Participant preference and hard-restriction schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ParticipantSettingsRequest(BaseModel):
    """Participant settings; legacy user_id is optional and ignored by routes."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("user_id")
    @classmethod
    def user_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("user_id cannot be empty.")
        return value


class PreferencesUpdateRequest(ParticipantSettingsRequest):
    preferred_giver_ids: list[str] = Field(max_length=500)

    @field_validator("preferred_giver_ids")
    @classmethod
    def IDs_must_be_unique_and_nonempty(cls, value: list[str]) -> list[str]:
        if any(not participant_id.strip() for participant_id in value):
            raise ValueError("Participant IDs cannot be empty.")
        if len(value) != len(set(value)):
            raise ValueError("Participant IDs must not be duplicated.")
        return value


class RestrictionsUpdateRequest(ParticipantSettingsRequest):
    forbidden_giver_ids: list[str] = Field(max_length=500)
    forbidden_recipient_ids: list[str] = Field(max_length=500)

    @field_validator("forbidden_giver_ids", "forbidden_recipient_ids")
    @classmethod
    def IDs_must_be_unique_and_nonempty(cls, value: list[str]) -> list[str]:
        if any(not participant_id.strip() for participant_id in value):
            raise ValueError("Participant IDs cannot be empty.")
        if len(value) != len(set(value)):
            raise ValueError("Participant IDs must not be duplicated.")
        return value


class PreferencesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    participant_id: str
    preferred_giver_ids: list[str]
    updated_at: datetime | None


class RestrictionsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    participant_id: str
    forbidden_giver_ids: list[str]
    forbidden_recipient_ids: list[str]
    updated_at: datetime | None
