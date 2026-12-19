"""Participant business operations; no HTTP or persistence-specific logic."""

from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import (
    DuplicateMembershipError,
    ParticipantRepository,
    ParticipantRepositoryConflictError,
    ParticipantStatusConflictError,
)
from app.schemas.participants import (
    ParticipantJoinRequest,
    ParticipantResponse,
    ParticipantWithdrawalResponse,
)
from app.services.event_service import EventNotFoundError, EventService


class ParticipantConflictError(ValueError):
    """The event state prevents the requested participant operation."""


class JoinDeadlinePassedError(ParticipantConflictError):
    pass


class UnsupportedWithdrawalStateError(ParticipantConflictError):
    """Draw persistence/recovery orchestration is not available in this API yet."""


class ParticipantService:
    # Serializes participant writes in this process so records and event counts
    # are updated together. Replace with transactional storage semantics later.
    _mutation_lock = RLock()

    def __init__(
        self,
        event_repository: EventRepository,
        participant_repository: ParticipantRepository,
    ) -> None:
        self._events = event_repository
        self._participants = participant_repository
        self._event_service = EventService(event_repository)

    def join_event(
        self,
        event_id: str,
        request: ParticipantJoinRequest,
        *,
        invitation_digest: str | None = None,
    ) -> ParticipantResponse:
        with self._mutation_lock:
            event = self._event_service.get_event(event_id)
            if event.status != "open":
                raise ParticipantConflictError("Event is not open for joining.")
            if datetime.now(timezone.utc) > event.join_deadline:
                raise JoinDeadlinePassedError("Event join deadline has passed.")
            if self._participants.get_by_user(event_id, request.user_id) is not None:
                raise ParticipantConflictError("User has already joined this event.")

            participant = ParticipantResponse(
                participant_id=f"par_{uuid4().hex}",
                event_id=event_id,
                display_name=request.display_name,
                status="active",
                joined_at=datetime.now(timezone.utc),
            )
            try:
                self._participants.add(
                    participant, request.user_id, invitation_digest=invitation_digest
                )
            except DuplicateMembershipError as exc:
                raise ParticipantConflictError(
                    "User has already joined this event."
                ) from exc
            except ParticipantRepositoryConflictError as exc:
                raise ParticipantConflictError(
                    "Event state changed while the participant was joining."
                ) from exc
            self._refresh_active_count(event_id)
            return participant

    def list_event_participants(self, event_id: str) -> list[ParticipantResponse]:
        self._event_service.get_event(event_id)
        return self._participants.list_by_event(event_id)

    def withdraw(self, event_id: str, user_id: str) -> ParticipantWithdrawalResponse:
        with self._mutation_lock:
            event = self._event_service.get_event(event_id)
            participant = self._participants.get_by_user(event_id, user_id)
            if participant is None:
                raise EventNotFoundError("Participant not found.")
            if participant.status != "active":
                raise ParticipantConflictError("Participant has already withdrawn.")
            if event.draw_version != 0 or event.status in {"drawn", "revealed"}:
                raise UnsupportedWithdrawalStateError(
                    "Withdrawal recovery after draw generation is not available yet."
                )

            try:
                updated = self._participants.set_status(
                    participant.participant_id, "withdrawn"
                )
            except ParticipantStatusConflictError as exc:
                raise ParticipantConflictError(
                    "Participant status changed before withdrawal completed."
                ) from exc
            assert updated is not None
            active_count = sum(
                p.status == "active" for p in self._participants.list_by_event(event_id)
            )
            self._refresh_active_count(event_id, active_count)
            return ParticipantWithdrawalResponse(
                **updated.model_dump(), active_participant_count=active_count
            )

    def _refresh_active_count(
        self, event_id: str, active_count: int | None = None
    ) -> None:
        # DynamoDB participant transactions already change membership and the
        # event counter atomically. An absolute recount here could overwrite a
        # concurrent join/withdrawal. Memory repositories need this service
        # update because they do not share transactional storage.
        if getattr(self._participants, "updates_active_participant_count", False):
            return
        if active_count is None:
            active_count = sum(
                p.status == "active" for p in self._participants.list_by_event(event_id)
            )
        self._events.set_active_participant_count(event_id, active_count)
