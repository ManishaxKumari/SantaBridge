"""Request and response schemas for invitation codes and membership listing."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.events import EventBudget


class InvitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_hours: int = Field(default=168, ge=1, le=720)


class InvitationCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=32, max_length=128)


class InvitationJoinRequest(InvitationCodeRequest):
    display_name: str = Field(min_length=1, max_length=120)


class InvitationResponse(BaseModel):
    invitation_id: str
    event_id: str
    code: str
    expires_at: datetime


class InvitationPreviewResponse(BaseModel):
    event_id: str
    name: str
    budget: EventBudget
    join_deadline: datetime
    status: Literal["open", "drawn", "revealed", "closed"]
    active_participant_count: int


class InvitationRevokedResponse(BaseModel):
    invitation_id: str
    event_id: str
    status: Literal["revoked"] = "revoked"


class InvitationSummary(BaseModel):
    invitation_id: str
    event_id: str
    created_at: datetime
    expires_at: datetime
    status: Literal["active", "expired", "revoked", "unavailable"]


class InvitationListResponse(BaseModel):
    items: list[InvitationSummary]


class MyEventMembership(BaseModel):
    event_id: str
    name: str
    budget: EventBudget
    status: Literal["open", "drawn", "revealed", "closed"]
    draw_version: int
    join_deadline: datetime
    wishlist_deadline: datetime
    active_participant_count: int
    role: Literal["organizer", "member", "organizer_and_member"]
    participant_id: str | None = None
    participant_status: Literal["active", "withdrawn"] | None = None
    display_name: str | None = None
    joined_at: datetime | None = None


class MyEventsResponse(BaseModel):
    items: list[MyEventMembership]
