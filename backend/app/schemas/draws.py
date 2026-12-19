"""Request and response models for draw generation."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DrawCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_draw_version: int = Field(ge=0)


class DrawResponse(BaseModel):
    """Public draw metadata; deliberately excludes assignment pairs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    draw_version: int = Field(ge=1)
    status: Literal["drawn"] = "drawn"
    participant_count: int = Field(ge=2)
    reveal_eligible: bool
    generated_at: datetime


class RevealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_draw_version: int = Field(ge=1)


class RevealResponse(BaseModel):
    """Reveal confirmation, with no assignment or notification details."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    draw_version: int = Field(ge=1)
    status: Literal["revealed"] = "revealed"


class AssignedRecipient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    participant_id: str
    display_name: str


class AssignmentResponse(BaseModel):
    """Only the recipient for the requesting participant's own assignment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    draw_version: int = Field(ge=1)
    recipient: AssignedRecipient


class RecoveryResponse(BaseModel):
    """Safe recovery metadata; assignment mappings and recipient names are absent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    participant_id: str
    participant_status: Literal["withdrawn"] = "withdrawn"
    scenario: Literal["drawn_unrevealed", "already_revealed"]
    previous_draw_version: int = Field(ge=1)
    draw_version: int = Field(ge=2)
    superseded_draw_version: int = Field(ge=1)
    active_participant_ids: list[str]
    active_participant_count: int = Field(ge=2)
    preserved_assignment_count: int = Field(ge=0)
    changed_assignment_count: int = Field(ge=0)
    changed_assignment_participant_ids: list[str]
    affected_participant_ids: list[str]
    notification_recipient_ids: list[str]
    previous_assignments_were_revealed: bool
    previously_disclosed_assignments_cannot_be_undone: bool
