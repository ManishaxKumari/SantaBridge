"""Wishlist request and response schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GiftIdeaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    estimated_price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    max_preferred_price: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    product_url: str | None = Field(default=None, max_length=2048)
    amazon_asin: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{10}$")

    @field_validator("product_name")
    @classmethod
    def product_name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Product name cannot be empty.")
        return value

    @field_validator("product_url")
    @classmethod
    def product_url_must_be_an_amazon_india_product(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
        valid_host = host in {"amazon.in", "www.amazon.in"} or host.endswith(".amazon.in")
        valid_path = "/dp/" in parsed.path.lower() or "/gp/product/" in parsed.path.lower()
        if parsed.scheme != "https" or not valid_host or not valid_path:
            raise ValueError("Product links must be HTTPS Amazon India product pages.")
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
    estimated_price: Decimal | None = None
    max_preferred_price: Decimal | None = None
    currency: str
    amazon_search_url: str
    product_url: str | None = None
    amazon_asin: str | None = None
    image_url: str | None = None


class GiftDiscoveryResponse(BaseModel):
    title: Literal["Find other items?"] = "Find other items?"
    amazon_search_url: str
    search_query: str
    max_price: Decimal | None = None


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
