"""Ownership, event-consent, and latest-draw access rules for private data."""

from datetime import datetime

from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.private_repository import (
    PrivateRepository,
    PrivateRepositoryConflictError,
    PrivateRepositoryNotFoundError,
)
from app.schemas.private import (
    AddressCreate,
    AddressResponse,
    AddressUpdate,
    DeliveryAddressRecipient,
    DeliveryAddressResponse,
    EventPrivacyResponse,
    EventPrivacyUpdate,
    MemberContactResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.services.draw_service import DrawService
from app.services.event_service import EventNotFoundError


class PrivateAccessError(PermissionError):
    """Caller or target does not satisfy private-data authorization."""


class PrivateService:
    def __init__(
        self,
        events: EventRepository,
        participants: ParticipantRepository,
        private: PrivateRepository,
        draws: DrawService,
    ) -> None:
        self._events = events
        self._participants = participants
        self._private = private
        self._draws = draws

    def get_profile(self, subject: str, email: str) -> ProfileResponse:
        row = self._private.get_profile(subject)
        complete = bool(row and row.get("onboarding_complete"))
        return ProfileResponse(
            email=email,
            email_verified=True,
            full_name=str(row["full_name"]) if row else None,
            mobile_number=str(row["mobile_number"]) if row else None,
            mobile_verified=False,
            onboarding_complete=complete,
            onboarding_required=not complete,
            created_at=_datetime(row.get("created_at")) if row else None,
            updated_at=_datetime(row.get("updated_at")) if row else None,
        )

    def save_profile(self, subject: str, email: str, request: ProfileUpdate) -> ProfileResponse:
        row = self._private.save_profile(subject, request.full_name, request.mobile_number)
        return self.get_profile(subject, email)

    def list_addresses(self, subject: str) -> list[AddressResponse]:
        self._require_onboarded(subject)
        return [AddressResponse(**row) for row in self._private.list_addresses(subject)]

    def create_address(self, subject: str, request: AddressCreate) -> AddressResponse:
        self._require_onboarded(subject)
        row = self._private.create_address(subject, _address_fields(request))
        return AddressResponse(**row)

    def update_address(
        self, subject: str, address_id: str, request: AddressUpdate
    ) -> AddressResponse:
        self._require_onboarded(subject)
        row = self._private.update_address(
            subject, address_id, request.expected_version, _address_fields(request)
        )
        return AddressResponse(**row)

    def delete_address(self, subject: str, address_id: str) -> None:
        self._require_onboarded(subject)
        if not self._private.delete_address(subject, address_id):
            raise PrivateRepositoryNotFoundError("Address not found.")

    def get_event_privacy(self, event_id: str, subject: str) -> EventPrivacyResponse:
        self._require_active_member(event_id, subject)
        row = self._private.get_privacy(subject, event_id)
        if not row:
            return EventPrivacyResponse(
                event_id=event_id,
                share_phone=False,
                share_address=False,
                selected_address_id=None,
                consent_address_version=None,
                revision=0,
                changed_at=None,
            )
        effective_address_share = bool(row.get("share_address"))
        address_id = row.get("selected_address_id")
        address_version = row.get("consent_address_version")
        if effective_address_share:
            address = self._private.get_address(subject, str(address_id)) if address_id else None
            effective_address_share = bool(
                address and int(address["version"]) == int(address_version or -1)
            )
        return EventPrivacyResponse(
            event_id=event_id,
            share_phone=bool(row.get("share_phone")),
            share_address=effective_address_share,
            selected_address_id=str(address_id) if effective_address_share else None,
            consent_address_version=int(address_version) if effective_address_share else None,
            revision=int(row["revision"]),
            changed_at=_datetime(row.get("changed_at")),
        )

    def save_event_privacy(
        self, event_id: str, subject: str, request: EventPrivacyUpdate
    ) -> EventPrivacyResponse:
        self._require_active_member(event_id, subject)
        if not self._private.get_profile(subject):
            raise PrivateRepositoryConflictError("Complete profile onboarding first.")
        if request.share_address:
            address = self._private.get_address(subject, str(request.selected_address_id))
            if address is None:
                raise PrivateRepositoryConflictError("Selected address is not owned by this user.")
            address_version = int(address["version"])
        else:
            address_version = None
        self._private.save_privacy(
            subject,
            event_id,
            request.expected_revision,
            request.share_phone,
            request.share_address,
            request.selected_address_id if request.share_address else None,
            address_version,
        )
        return self.get_event_privacy(event_id, subject)

    def get_member_contact(
        self, event_id: str, caller_subject: str, target_participant_id: str
    ) -> MemberContactResponse:
        event = self._get_event(event_id)
        caller = self._require_active_member(event_id, caller_subject)
        target = self._participants.get_by_participant_id(target_participant_id)
        if target is None or target.event_id != event_id or target.status != "active":
            raise PrivateAccessError("Active event member not found.")
        target_subject = self._participants.get_user_id_by_participant(target_participant_id)
        privacy = self._private.get_privacy(target_subject, event_id) if target_subject else None
        profile = self._private.get_profile(target_subject) if target_subject else None
        shared = bool(privacy and privacy.get("share_phone") and profile)
        return MemberContactResponse(
            event_id=event_id,
            participant_id=target_participant_id,
            display_name=target.display_name,
            mobile_number=str(profile["mobile_number"]) if shared else None,
            mobile_verified=False,
        )

    def get_recipient_delivery_address(
        self, event_id: str, caller_subject: str
    ) -> DeliveryAddressResponse:
        assignment = self._draws.get_my_assignment(event_id, caller_subject)
        giver = self._require_active_member(event_id, caller_subject)
        recipient = self._participants.get_by_participant_id(assignment.recipient.participant_id)
        if recipient is None or recipient.event_id != event_id or recipient.status != "active":
            raise PrivateAccessError("The current recipient is not an active event member.")
        recipient_subject = self._participants.get_user_id_by_participant(recipient.participant_id)
        if not recipient_subject:
            raise PrivateAccessError("Recipient contact is unavailable.")
        consent = self._private.get_privacy(recipient_subject, event_id)
        if not consent or not consent.get("share_address"):
            raise PrivateAccessError("The recipient has not shared a delivery address.")
        address_id = consent.get("selected_address_id")
        address_version = consent.get("consent_address_version")
        if not address_id or address_version is None:
            raise PrivateAccessError("The recipient's address consent is unavailable.")

        snapshot_reader = getattr(self._private, "get_authorized_delivery_address", None)
        if snapshot_reader is not None:
            address = snapshot_reader(
                event_id,
                assignment.draw_version,
                giver.participant_id,
                recipient.participant_id,
                recipient_subject,
                str(address_id),
                int(address_version),
            )
        else:
            address = self._private.get_address(recipient_subject, str(address_id))
            current = self._get_event(event_id)
            current_assignment = self._draws.get_my_assignment(event_id, caller_subject)
            current_giver = self._participants.get_by_user(event_id, caller_subject)
            current_recipient = self._participants.get_by_participant_id(recipient.participant_id)
            if (
                current.status != "revealed"
                or current.draw_version != assignment.draw_version
                or current_assignment.recipient.participant_id != recipient.participant_id
                or current_giver is None or current_giver.status != "active"
                or current_recipient is None or current_recipient.status != "active"
                or not address or int(address["version"]) != int(address_version)
            ):
                address = None
        if address is None:
            raise PrivateAccessError("The recipient's address is no longer available for this draw.")
        return DeliveryAddressResponse(
            event_id=event_id,
            draw_version=assignment.draw_version,
            recipient=DeliveryAddressRecipient(
                participant_id=recipient.participant_id,
                display_name=recipient.display_name,
            ),
            delivery_address=AddressResponse(**address),
        )

    def _require_onboarded(self, subject: str) -> None:
        profile = self._private.get_profile(subject)
        if not profile or not profile.get("onboarding_complete"):
            raise PrivateRepositoryConflictError("Complete profile onboarding first.")

    def _get_event(self, event_id: str):
        event = self._events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        return event

    def _require_active_member(self, event_id: str, subject: str):
        self._get_event(event_id)
        participant = self._participants.get_by_user(event_id, subject)
        if participant is None or participant.status != "active":
            raise PrivateAccessError("An active event membership is required.")
        return participant


def _address_fields(request: AddressCreate | AddressUpdate) -> dict[str, object]:
    return {
        "label": request.label,
        "recipient_name": request.recipient_name,
        "address_lines": list(request.address_lines),
        "city": request.city,
        "state": request.state,
        "postal_code": request.postal_code,
        "country_code": request.country_code,
        "is_default": request.is_default,
    }


def _datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
