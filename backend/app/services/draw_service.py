"""Draw orchestration independent of FastAPI and storage implementation."""

from datetime import datetime, timezone
from threading import RLock

from app.matching import MatchingError, generate_assignment, validate_assignment
from app.repositories.draw_repository import DrawRepository, StoredDraw
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.settings_repository import SettingsRepository
from app.schemas.draws import (
    AssignmentResponse,
    AssignedRecipient,
    DrawResponse,
    RevealResponse,
)
from app.services.event_service import EventNotFoundError, EventService
from app.services.settings_service import SettingsService


class DrawAccessError(PermissionError):
    """Caller is not the event organizer."""


class DrawConflictError(ValueError):
    """Event state or expected draw version prevents a new draw."""


class InsufficientParticipantsError(ValueError):
    """At least two active participants are required to draw."""


class DrawPersistenceError(RuntimeError):
    """A draw could not be committed to the configured repositories."""


class AssignmentAccessError(PermissionError):
    """Caller is not an active participant in this event."""


class DrawService:
    # Serializes draw creation across service instances in this process.
    _creation_lock = RLock()
    _reveal_lock = RLock()

    def __init__(
        self,
        event_repository: EventRepository,
        participant_repository: ParticipantRepository,
        settings_repository: SettingsRepository,
        draw_repository: DrawRepository,
    ) -> None:
        self._events = event_repository
        self._event_service = EventService(event_repository)
        self._participants = participant_repository
        self._settings = SettingsService(
            event_repository, participant_repository, settings_repository
        )
        self._draws = draw_repository

    def generate_draw(
        self, event_id: str, user_id: str, expected_draw_version: int
    ) -> DrawResponse:
        with self._creation_lock:
            event = self._event_service.get_event(event_id)
            if event.organizer_id != user_id:
                raise DrawAccessError("Only the event organizer can generate a draw.")
            if event.status != "open":
                raise DrawConflictError("A draw can only be generated for an open event.")
            if event.draw_version != expected_draw_version:
                raise DrawConflictError("The expected draw version is stale.")

            active_ids = [
                participant.participant_id
                for participant in self._participants.list_by_event(event_id)
                if participant.status == "active"
            ]
            if len(active_ids) < 2:
                raise InsufficientParticipantsError(
                    "At least two active participants are required to generate a draw."
                )

            forbidden_pairs, preferred_givers = self._settings.matching_inputs(event_id)
            assignment = generate_assignment(
                active_ids,
                forbidden_pairs,
                preferred_givers=preferred_givers,
            )
            # Keep a second validation at the service boundary, independently
            # checking the result before it can be persisted.
            validate_assignment(active_ids, assignment, forbidden_pairs)

            new_version = expected_draw_version + 1
            generated_at = datetime.now(timezone.utc)
            stored_draw = StoredDraw(
                event_id=event_id,
                draw_version=new_version,
                participant_ids=tuple(active_ids),
                forbidden_pairs=tuple(forbidden_pairs),
                assignment=dict(assignment),
                generated_at=generated_at,
            )
            try:
                self._draws.save(stored_draw)
            except Exception as exc:
                raise DrawPersistenceError("Could not save the generated draw.") from exc

            updated_event = self._events.transition_to_drawn(
                event_id, expected_draw_version
            )
            if updated_event is None:
                # Avoid leaving an assignment record without its corresponding
                # current event version/state.
                self._draws.delete(event_id, new_version)
                raise DrawConflictError(
                    "Event state or draw version changed while generating the draw."
                )

            return DrawResponse(
                event_id=event_id,
                draw_version=updated_event.draw_version,
                status="drawn",
                participant_count=len(active_ids),
                reveal_eligible=True,
                generated_at=generated_at,
            )

    def reveal_draw(
        self,
        event_id: str,
        user_id: str,
        draw_version: int,
        expected_draw_version: int,
    ) -> RevealResponse:
        with self._reveal_lock:
            event = self._event_service.get_event(event_id)
            if event.organizer_id != user_id:
                raise DrawAccessError("Only the event organizer can reveal a draw.")
            if draw_version != expected_draw_version:
                raise DrawConflictError("Path and expected draw versions do not match.")
            if event.draw_version != draw_version:
                raise DrawConflictError("Only the latest draw version can be revealed.")
            if event.status not in {"drawn", "revealed"}:
                raise DrawConflictError("The event has no completed draw eligible for reveal.")

            self._get_valid_draw(event_id, draw_version)
            if event.status == "revealed":
                # A repeat request for the current valid version is idempotent.
                return RevealResponse(
                    event_id=event_id,
                    draw_version=draw_version,
                    status="revealed",
                )

            updated = self._events.transition_to_revealed(event_id, draw_version)
            if updated is None:
                # A concurrent identical reveal may have completed between the
                # read and transition. Return success only for that same version.
                latest = self._event_service.get_event(event_id)
                if latest.status == "revealed" and latest.draw_version == draw_version:
                    self._get_valid_draw(event_id, draw_version)
                    return RevealResponse(
                        event_id=event_id,
                        draw_version=draw_version,
                        status="revealed",
                    )
                raise DrawConflictError("The draw is no longer eligible for reveal.")
            return RevealResponse(
                event_id=event_id,
                draw_version=updated.draw_version,
                status="revealed",
            )

    def get_my_assignment(self, event_id: str, user_id: str) -> AssignmentResponse:
        event = self._event_service.get_event(event_id)
        if event.status != "revealed":
            raise DrawConflictError("Assignments are available only after reveal.")

        participant = self._participants.get_by_user(event_id, user_id)
        if participant is None or participant.status != "active":
            raise AssignmentAccessError("An active participant is required.")

        draw = self._get_valid_draw(event_id, event.draw_version)
        recipient_id = draw.assignment.get(participant.participant_id)
        if recipient_id is None:
            raise DrawConflictError("The latest draw has no assignment for this participant.")
        recipient = next(
            (
                candidate
                for candidate in self._participants.list_by_event(event_id)
                if candidate.participant_id == recipient_id
                and candidate.status == "active"
            ),
            None,
        )
        if recipient is None:
            raise DrawConflictError("The latest draw refers to an unavailable participant.")
        return AssignmentResponse(
            event_id=event_id,
            draw_version=draw.draw_version,
            recipient=AssignedRecipient(
                participant_id=recipient.participant_id,
                display_name=recipient.display_name,
            ),
        )

    def _get_valid_draw(self, event_id: str, draw_version: int) -> StoredDraw:
        draw = self._draws.get(event_id, draw_version)
        if draw is None or draw.event_id != event_id or draw.draw_version != draw_version:
            raise DrawConflictError("The requested current draw is missing or superseded.")
        if len(draw.participant_ids) < 2:
            raise DrawConflictError("The stored draw is incomplete or invalid.")

        active_participants = [
            participant
            for participant in self._participants.list_by_event(event_id)
            if participant.status == "active"
        ]
        active_ids = {participant.participant_id for participant in active_participants}
        if active_ids != set(draw.participant_ids):
            raise DrawConflictError("The stored draw does not match the active event roster.")
        try:
            validate_assignment(draw.participant_ids, draw.assignment, draw.forbidden_pairs)
        except MatchingError as exc:
            raise DrawConflictError("The stored draw is incomplete or invalid.") from exc
        return draw
