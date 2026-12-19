"""Request and response schemas for event management."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EventBudget(BaseModel):
    """Event gift budget using the API contract's amount/currency shape."""

    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class EventCreate(BaseModel):
    """Client-provided event fields; identifiers and timestamps are server-owned."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    budget: EventBudget
    join_deadline: datetime
    wishlist_deadline: datetime

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Event name cannot be empty.")
        return value

    @model_validator(mode="after")
    def deadlines_must_be_ordered(self) -> "EventCreate":
        if self.join_deadline.utcoffset() is None or self.wishlist_deadline.utcoffset() is None:
            raise ValueError("Deadlines must include a timezone, preferably UTC.")
        if self.wishlist_deadline < self.join_deadline:
            raise ValueError("Wishlist deadline must be on or after the join deadline.")
        return self


class EventResponse(BaseModel):
    """Public event representation; never includes participant assignments."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    name: str
    organizer_id: str
    budget: EventBudget
    join_deadline: datetime
    wishlist_deadline: datetime
    status: Literal["open", "drawn", "revealed", "closed"] = "open"
    draw_version: int = Field(default=0, ge=0)
    created_at: datetime
    active_participant_count: int | None = Field(default=None, ge=0)


class EventInvitePreview(BaseModel):
    """Minimal event details shown to an authenticated, not-yet-joined invitee."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    name: str
    budget: EventBudget
    join_deadline: datetime
    status: Literal["open", "drawn", "revealed", "closed"]
    active_participant_count: int | None = Field(default=None, ge=0)
