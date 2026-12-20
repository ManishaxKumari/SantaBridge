"""Profile, saved-address, consent, and controlled-contact API schemas."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
MobileNumber = Annotated[str, StringConstraints(pattern=r"^\+[1-9]\d{7,14}$")]


class PrivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileUpdate(PrivateRequest):
    full_name: str = Field(min_length=1, max_length=120)
    mobile_number: MobileNumber


class ProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    email: str
    email_verified: bool
    full_name: str | None
    mobile_number: str | None
    mobile_verified: bool = False
    onboarding_complete: bool
    onboarding_required: bool
    created_at: datetime | None
    updated_at: datetime | None


class AddressFields(PrivateRequest):
    label: str = Field(min_length=1, max_length=40)
    recipient_name: str = Field(min_length=1, max_length=120)
    address_lines: list[str] = Field(min_length=1, max_length=3)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=2, max_length=20)
    country_code: CountryCode
    is_default: bool = False


class AddressCreate(AddressFields):
    pass


class AddressUpdate(AddressFields):
    expected_version: int = Field(ge=1)


class AddressResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    address_id: str
    label: str
    recipient_name: str
    address_lines: list[str]
    city: str
    state: str
    postal_code: str
    country_code: str
    is_default: bool
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class AddressListResponse(BaseModel):
    items: list[AddressResponse]


class EventPrivacyUpdate(PrivateRequest):
    share_phone: bool
    share_address: bool
    selected_address_id: str | None = Field(default=None, min_length=1, max_length=128)
    expected_revision: int = Field(ge=0)

    @model_validator(mode="after")
    def address_consent_requires_reference(self):
        if self.share_address and not self.selected_address_id:
            raise ValueError("selected_address_id is required when sharing an address.")
        if not self.share_address and self.selected_address_id is not None:
            raise ValueError("selected_address_id must be null when address sharing is off.")
        return self


class EventPrivacyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    share_phone: bool
    share_address: bool
    selected_address_id: str | None
    consent_address_version: int | None
    revision: int = Field(ge=0)
    changed_at: datetime | None


class MemberContactResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    participant_id: str
    display_name: str
    mobile_number: str | None
    mobile_verified: bool


class DeliveryAddressRecipient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    participant_id: str
    display_name: str


class DeliveryAddressResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    draw_version: int = Field(ge=1)
    recipient: DeliveryAddressRecipient
    delivery_address: AddressResponse
