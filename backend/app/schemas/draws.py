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
