"""Business rules for private soft preferences and hard restrictions."""

from datetime import datetime, timezone

from app.matching import score_preferences
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.settings_repository import SettingsRepository
from app.schemas.settings import (
    PreferencesResponse,
    PreferencesUpdateRequest,
    RestrictionsResponse,
    RestrictionsUpdateRequest,
)
from app.services.event_service import EventNotFoundError, EventService


class SettingsAccessError(PermissionError):
    """Caller is not an active participant in this event."""


class SettingsEventClosedError(ValueError):
    """Preferences and restrictions can only change/read while event is open."""


class InvalidParticipantReferenceError(ValueError):
    """A referenced participant is self, inactive, or belongs to another event."""


class SettingsService:
    def __init__(
        self,
        event_repository: EventRepository,
        participant_repository: ParticipantRepository,
        settings_repository: SettingsRepository,
    ) -> None:
        self._events = EventService(event_repository)
        self._participants = participant_repository
        self._settings = settings_repository

    def set_preferences(self, event_id: str, request: PreferencesUpdateRequest) -> PreferencesResponse:
        event, participant = self._get_active_context(event_id, request.user_id)
        self._validate_references(
            event_id, participant.participant_id, request.preferred_giver_ids
        )
        # Ensure this exact mapping is accepted by the existing matching scorer.
        score_preferences(
            [p.participant_id for p in self._participants.list_by_event(event_id) if p.status == "active"],
            {participant.participant_id: request.preferred_giver_ids},
        )
        value = PreferencesResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            preferred_giver_ids=list(request.preferred_giver_ids),
            updated_at=datetime.now(timezone.utc),
        )
        self._settings.save_preferences(value)
        return value

    def get_preferences(self, event_id: str, user_id: str) -> PreferencesResponse:
        _, participant = self._get_active_context(event_id, user_id)
        saved = self._settings.get_preferences(event_id, participant.participant_id)
        return saved or PreferencesResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            preferred_giver_ids=[],
            updated_at=None,
        )

    def set_restrictions(self, event_id: str, request: RestrictionsUpdateRequest) -> RestrictionsResponse:
        _, participant = self._get_active_context(event_id, request.user_id)
        refs = request.forbidden_giver_ids + request.forbidden_recipient_ids
        self._validate_references(event_id, participant.participant_id, refs)
        value = RestrictionsResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            forbidden_giver_ids=list(request.forbidden_giver_ids),
            forbidden_recipient_ids=list(request.forbidden_recipient_ids),
            updated_at=datetime.now(timezone.utc),
        )
        self._settings.save_restrictions(value)
        return value

    def get_restrictions(self, event_id: str, user_id: str) -> RestrictionsResponse:
        _, participant = self._get_active_context(event_id, user_id)
        saved = self._settings.get_restrictions(event_id, participant.participant_id)
        return saved or RestrictionsResponse(
            event_id=event_id,
            participant_id=participant.participant_id,
            forbidden_giver_ids=[],
            forbidden_recipient_ids=[],
            updated_at=None,
        )

    def matching_inputs(
        self, event_id: str, *, allow_non_open_event: bool = False
    ) -> tuple[list[tuple[str, str]], dict[str, list[str]]]:
        """Aggregate private event settings into the existing matcher input shapes.

        Forbidden giver means (referenced giver, current receiver). Forbidden
        recipient means (current giver, referenced recipient). Preferences use
        the matcher convention receiver -> preferred givers. The matcher graph
        applies hard edges independently, so a preference never re-enables one.
        """
        if allow_non_open_event:
            self._events.get_event(event_id)
        else:
            self._get_open_event(event_id)
        active_ids = {
            participant.participant_id
            for participant in self._participants.list_by_event(event_id)
            if participant.status == "active"
        }
        forbidden_pairs: set[tuple[str, str]] = set()
        for restrictions in self._settings.list_restrictions(event_id):
            receiver = restrictions.participant_id
            if receiver not in active_ids:
                continue
            forbidden_pairs.update(
                (giver_id, receiver)
                for giver_id in restrictions.forbidden_giver_ids
                if giver_id in active_ids
            )
            forbidden_pairs.update(
                (receiver, recipient_id)
                for recipient_id in restrictions.forbidden_recipient_ids
                if recipient_id in active_ids
            )
        preferred_givers: dict[str, list[str]] = {}
        for preferences in self._settings.list_preferences(event_id):
            receiver = preferences.participant_id
            if receiver in active_ids:
                preferred_givers[receiver] = [
                    giver_id for giver_id in preferences.preferred_giver_ids
                    if giver_id in active_ids
                ]
        return sorted(forbidden_pairs), preferred_givers

    def _get_active_context(self, event_id: str, user_id: str):
        event = self._get_open_event(event_id)
        participant = self._participants.get_by_user(event_id, user_id)
        if participant is None or participant.status != "active":
            raise SettingsAccessError("An active participant is required.")
        return event, participant

    def _get_open_event(self, event_id: str):
        event = self._events.get_event(event_id)
        if event.status != "open":
            raise SettingsEventClosedError("Preferences and restrictions require an open event.")
        return event

    def _validate_references(
        self, event_id: str, owner_id: str, referenced_ids: list[str]
    ) -> None:
        active_ids = {
            participant.participant_id
            for participant in self._participants.list_by_event(event_id)
            if participant.status == "active"
        }
        if owner_id in referenced_ids:
            raise InvalidParticipantReferenceError("Self-preferences and self-restrictions are not allowed.")
        if any(participant_id not in active_ids for participant_id in referenced_ids):
            raise InvalidParticipantReferenceError(
                "Every referenced participant must be active in this event."
            )
