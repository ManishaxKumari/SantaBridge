"""Wishlist request and response schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GiftIdeaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    estimated_price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)

    @field_validator("product_name")
    @classmethod
    def product_name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Product name cannot be empty.")
        return value


class WishlistSubmitRequest(BaseModel):
    """Wishlist data; legacy user_id is optional and ignored by the route."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str | None = Field(default=None, min_length=1, max_length=128)
    items: list[GiftIdeaCreate] = Field(max_length=50)

    @field_validator("user_id")
    @classmethod
    def user_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("user_id cannot be empty.")
        return value


class WishlistItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    item_id: str
    product_name: str
    description: str | None
    estimated_price: Decimal
    currency: str
    amazon_search_url: str


class GiftDiscoveryResponse(BaseModel):
    title: Literal["Find other items?"] = "Find other items?"
    amazon_search_url: str
    search_query: str


class WishlistResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    participant_id: str
    submitted: bool
    items: list[WishlistItemResponse]
    updated_at: datetime | None
    discovery: GiftDiscoveryResponse


class RecipientWishlistResponse(BaseModel):
    """The wishlist of the one person the caller is gifting, after reveal only.

    Carries no user IDs and nothing about anyone else's assignment.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str
    draw_version: int
    recipient_participant_id: str
    recipient_display_name: str
    submitted: bool
    items: list[WishlistItemResponse]
    updated_at: datetime | None
    discovery: GiftDiscoveryResponse
