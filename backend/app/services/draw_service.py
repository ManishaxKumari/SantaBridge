"""Draw orchestration independent of FastAPI and storage implementation."""

from datetime import datetime, timezone
from threading import RLock

from app.matching import MatchingError, generate_assignment, validate_assignment
from app.repositories.draw_repository import DrawRepository, StoredDraw
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.settings_repository import SettingsRepository
from app.schemas.draws import DrawResponse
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


class DrawService:
    # Serializes draw creation across service instances in this process.
    _creation_lock = RLock()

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
