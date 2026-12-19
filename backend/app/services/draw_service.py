"""Draw orchestration independent of FastAPI and storage implementation."""

from datetime import datetime, timezone
from threading import RLock

from app.matching import (
    MatchingError,
    generate_assignment,
    recover_after_reveal,
    validate_assignment,
    withdraw_before_reveal,
)
from app.repositories.draw_repository import (
    DrawRepository,
    DrawVersionConflictError,
    StoredDraw,
    StoredWithdrawal,
)
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.settings_repository import SettingsRepository
from app.schemas.draws import (
    AssignmentResponse,
    AssignedRecipient,
    DrawResponse,
    RecoveryResponse,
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
    _state_lock = RLock()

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
        with self._state_lock:
            event = self._event_service.get_event(event_id)
            if event.organizer_id != user_id:
                raise DrawAccessError("Only the event organizer can generate a draw.")
            if event.status != "open":
                raise DrawConflictError("A draw can only be generated for an open event.")
            if event.draw_version != expected_draw_version:
                raise DrawConflictError("The expected draw version is stale.")

            participant_revision = None
            if hasattr(self._events, "get_participant_revision"):
                participant_revision = self._events.get_participant_revision(event_id)
            roster = self._participants.list_by_event(event_id)
            active_ids = [
                participant.participant_id
                for participant in roster
                if participant.status == "active"
            ]
            if participant_revision is not None:
                if self._events.get_participant_revision(event_id) != participant_revision:
                    raise DrawConflictError(
                        "The participant roster changed while the draw was being prepared."
                    )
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
                preferred_givers={
                    receiver: tuple(givers)
                    for receiver, givers in preferred_givers.items()
                },
            )
            try:
                self._draws.save(stored_draw)
            except DrawVersionConflictError as exc:
                raise DrawConflictError(
                    "A draw version is already being created or was already published."
                ) from exc
            except Exception as exc:
                if hasattr(self._draws, "publish_draw"):
                    try:
                        self._draws.delete(event_id, new_version)
                    except Exception:
                        pass
                raise DrawPersistenceError("Could not save the generated draw.") from exc

            if hasattr(self._draws, "publish_draw"):
                try:
                    updated_event = self._draws.publish_draw(
                        stored_draw,
                        expected_version=expected_draw_version,
                        expected_participant_revision=participant_revision,
                    )
                except Exception as exc:
                    # Resolve an ambiguous network timeout after DynamoDB may
                    # have committed the transaction.
                    latest = self._event_service.get_event(event_id)
                    committed = self._draws.get(event_id, new_version)
                    if latest.draw_version == new_version and committed is not None:
                        updated_event = latest
                    else:
                        raise DrawPersistenceError(
                            "Could not publish the generated draw."
                        ) from exc
                if updated_event:
                    if updated_event is True:
                        updated_event = self._event_service.get_event(event_id)
            else:
                updated_event = self._events.transition_to_drawn(
                    event_id, expected_draw_version
                )
            if not updated_event:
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
        with self._state_lock:
            event = self._event_service.get_event(event_id)
            if event.organizer_id != user_id:
                raise DrawAccessError("Only the event organizer can reveal a draw.")
            if draw_version != expected_draw_version:
                raise DrawConflictError("Path and expected draw versions do not match.")
            if event.draw_version != draw_version:
                raise DrawConflictError("Only the latest draw version can be revealed.")
            if event.status not in {"drawn", "revealed"}:
                raise DrawConflictError("The event has no completed draw eligible for reveal.")

            draw = self._get_valid_draw(
                event_id,
                draw_version,
                expected_revealed=(event.status == "revealed"),
            )
            if event.status == "revealed":
                # A repeat request for the current valid version is idempotent.
                return RevealResponse(
                    event_id=event_id,
                    draw_version=draw_version,
                    status="revealed",
                )

            if draw.superseded_by_version is not None or not self._draws.set_revealed(
                event_id, draw_version, True
            ):
                raise DrawConflictError("The draw is invalid or has been superseded.")
            # DynamoDB's adapter changes the event and draw reveal state in one
            # transaction; the in-memory adapter keeps the existing two-step
            # implementation for isolated tests.
            updated = (
                self._event_service.get_event(event_id)
                if hasattr(self._draws, "publish_draw")
                else self._events.transition_to_revealed(event_id, draw_version)
            )
            if updated is None:
                # A concurrent identical reveal may have completed between the
                # read and transition. Return success only for that same version.
                latest = self._event_service.get_event(event_id)
                if latest.status == "revealed" and latest.draw_version == draw_version:
                    self._get_valid_draw(event_id, draw_version, expected_revealed=True)
                    return RevealResponse(
                        event_id=event_id,
                        draw_version=draw_version,
                        status="revealed",
                    )
                self._draws.set_revealed(event_id, draw_version, False)
                raise DrawConflictError("The draw is no longer eligible for reveal.")
            return RevealResponse(
                event_id=event_id,
                draw_version=updated.draw_version,
                status="revealed",
            )

    def get_my_assignment(self, event_id: str, user_id: str) -> AssignmentResponse:
        with self._state_lock:
            return self._get_my_assignment(event_id, user_id)

    def _get_my_assignment(self, event_id: str, user_id: str) -> AssignmentResponse:
        event = self._event_service.get_event(event_id)
        if event.status != "revealed":
            raise DrawConflictError("Assignments are available only after reveal.")

        participant = self._participants.get_by_user(event_id, user_id)
        if participant is None or participant.status != "active":
            raise AssignmentAccessError("An active participant is required.")

        if hasattr(self._draws, "get_assignment_metadata"):
            draw = self._draws.get_assignment_metadata(event_id, event.draw_version)
            if (
                draw is None
                or not draw.revealed
                or draw.superseded_by_version is not None
                or len(draw.participant_ids) < 2
            ):
                raise DrawConflictError("The current revealed draw is missing or invalid.")
            active_ids = {
                item.participant_id
                for item in self._participants.list_by_event(event_id)
                if item.status == "active"
            }
            if active_ids != set(draw.participant_ids):
                raise DrawConflictError("The current draw no longer matches the active roster.")
            recipient_id = self._draws.get_assignment(
                event_id, event.draw_version, participant.participant_id
            )
            if (
                recipient_id is None
                or recipient_id not in active_ids
                or recipient_id == participant.participant_id
                or (participant.participant_id, recipient_id) in draw.forbidden_pairs
            ):
                raise DrawConflictError("The current draw has no valid assignment for this participant.")
        else:
            draw = self._get_valid_draw(
                event_id, event.draw_version, expected_revealed=True
            )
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

    def _get_valid_draw(
        self,
        event_id: str,
        draw_version: int,
        *,
        expected_revealed: bool | None = None,
    ) -> StoredDraw:
        draw = self._draws.get(event_id, draw_version)
        if draw is None or draw.event_id != event_id or draw.draw_version != draw_version:
            raise DrawConflictError("The requested current draw is missing or superseded.")
        if draw.superseded_by_version is not None:
            raise DrawConflictError("The requested draw version has been superseded.")
        if expected_revealed is not None and draw.revealed != expected_revealed:
            raise DrawConflictError("Draw and event reveal states are inconsistent.")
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

    def withdraw_after_draw(
        self,
        event_id: str,
        user_id: str,
        expected_draw_version: int | None,
    ) -> RecoveryResponse:
        with self._state_lock:
            event = self._event_service.get_event(event_id)
            participant = self._participants.get_by_user(event_id, user_id)
            if participant is None:
                raise EventNotFoundError("Participant not found.")

            if participant.status == "withdrawn":
                previous = self._draws.get_withdrawal(event_id, participant.participant_id)
                if (
                    previous is not None
                    and previous.user_id == user_id
                    and expected_draw_version == previous.expected_draw_version
                ):
                    return previous.response
                raise DrawConflictError("Participant has already withdrawn.")
            if participant.status != "active":
                raise DrawConflictError("Participant is not active.")
            if event.status not in {"drawn", "revealed"} or event.draw_version < 1:
                raise DrawConflictError("Post-draw withdrawal requires a current draw.")
            if expected_draw_version is None:
                raise DrawConflictError("expected_draw_version is required after a draw.")
            if expected_draw_version != event.draw_version:
                raise DrawConflictError("The expected draw version is stale.")

            previous_draw = self._get_valid_draw(
                event.event_id,
                event.draw_version,
                expected_revealed=(event.status == "revealed"),
            )
            current_participants = [
                item
                for item in self._participants.list_by_event(event_id)
                if item.status == "active"
            ]
            active_after = [
                item.participant_id
                for item in current_participants
                if item.participant_id != participant.participant_id
            ]
            if len(active_after) < 2:
                raise InsufficientParticipantsError(
                    "At least two active participants must remain after withdrawal."
                )

            # Preferences/restrictions are locked once drawing starts. Use the
            # snapshot stored with this draw so a process restart cannot turn
            # lost in-memory settings into weaker recovery constraints.
            active_after_set = set(active_after)
            forbidden_pairs = tuple(
                (giver, recipient)
                for giver, recipient in previous_draw.forbidden_pairs
                if giver in active_after_set and recipient in active_after_set
            )
            preferred_givers = {
                receiver: tuple(giver for giver in givers if giver in active_after_set)
                for receiver, givers in (previous_draw.preferred_givers or {}).items()
                if receiver in active_after_set
            }
            if event.status == "drawn":
                recovery = withdraw_before_reveal(
                    [item.participant_id for item in current_participants],
                    [participant.participant_id],
                    previous_draw.assignment,
                    forbidden_pairs,
                    preferred_givers=preferred_givers,
                    draw_version=event.draw_version,
                )
            else:
                recovery = recover_after_reveal(
                    [item.participant_id for item in current_participants],
                    [participant.participant_id],
                    previous_draw.assignment,
                    forbidden_pairs,
                    draw_version=event.draw_version,
                    preferred_givers=preferred_givers,
                )
            active_ids = list(recovery.metadata.active_participant_ids)
            active_set = set(active_ids)
            active_forbidden = tuple(
                (giver, recipient)
                for giver, recipient in forbidden_pairs
                if giver in active_set and recipient in active_set
            )
            validate_assignment(active_ids, recovery.assignment, active_forbidden)

            next_version = event.draw_version + 1
            generated_at = datetime.now(timezone.utc)
            replacement = StoredDraw(
                event_id=event_id,
                draw_version=next_version,
                participant_ids=tuple(active_ids),
                forbidden_pairs=active_forbidden,
                assignment=dict(recovery.assignment),
                generated_at=generated_at,
                revealed=(event.status == "revealed"),
                preferred_givers=preferred_givers,
            )
            metadata = recovery.metadata
            response = RecoveryResponse(
                event_id=event_id,
                participant_id=participant.participant_id,
                scenario=metadata.scenario,
                previous_draw_version=metadata.previous_draw_version,
                draw_version=metadata.new_draw_version,
                superseded_draw_version=metadata.superseded_draw_version or event.draw_version,
                active_participant_ids=list(metadata.active_participant_ids),
                active_participant_count=len(metadata.active_participant_ids),
                preserved_assignment_count=metadata.preserved_assignment_count,
                changed_assignment_count=metadata.changed_assignment_count,
                changed_assignment_participant_ids=list(
                    metadata.changed_assignment_participant_ids
                ),
                affected_participant_ids=list(metadata.affected_participant_ids),
                notification_recipient_ids=list(metadata.notification_recipient_ids),
                previous_assignments_were_revealed=metadata.previous_assignments_were_revealed,
                previously_disclosed_assignments_cannot_be_undone=(
                    metadata.previous_assignments_were_revealed
                ),
            )

            new_draw_saved = False
            previous_marked_superseded = False
            try:
                self._draws.save(replacement)
                new_draw_saved = True
                withdrawal = StoredWithdrawal(
                    event_id=event_id,
                    participant_id=participant.participant_id,
                    user_id=user_id,
                    expected_draw_version=expected_draw_version,
                    response=response,
                )
                if hasattr(self._draws, "publish_recovery"):
                    try:
                        committed = self._draws.publish_recovery(
                            replacement,
                            expected_version=event.draw_version,
                            expected_status=event.status,
                            participant_id=participant.participant_id,
                            withdrawal=withdrawal,
                        )
                    except Exception as exc:
                        saved = self._draws.get_withdrawal(
                            event_id, participant.participant_id
                        )
                        committed = bool(
                            saved is not None
                            and saved.expected_draw_version == expected_draw_version
                        )
                        if not committed:
                            raise DrawPersistenceError(
                                "Could not publish withdrawal recovery."
                            ) from exc
                    if not committed:
                        raise DrawConflictError(
                            "Event, participant, or draw state changed while recovery was running."
                        )
                else:
                    previous_marked_superseded = self._draws.mark_superseded(
                        event_id, event.draw_version, next_version
                    )
                    if not previous_marked_superseded:
                        raise DrawPersistenceError("Could not mark the previous draw superseded.")
                    if self._participants.set_status(participant.participant_id, "withdrawn") is None:
                        raise DrawPersistenceError("Could not mark the participant withdrawn.")
                    self._events.set_active_participant_count(event_id, len(active_ids))
                    updated_event = self._events.advance_after_recovery(
                        event_id, event.draw_version, event.status
                    )
                    if updated_event is None:
                        raise DrawConflictError("Event state changed while recovery was running.")
                    self._draws.save_withdrawal(withdrawal)
            except DrawVersionConflictError as exc:
                raise DrawConflictError(
                    "A recovery version is already being created or was already published."
                ) from exc
            except Exception as exc:
                if previous_marked_superseded:
                    self._draws.clear_superseded(event_id, event.draw_version)
                if new_draw_saved or hasattr(self._draws, "publish_recovery"):
                    # The persistent adapter deletes only an unpublished row
                    # while the event pointer remains behind this version.
                    try:
                        self._draws.delete(event_id, next_version)
                    except Exception:
                        pass
                if not hasattr(self._draws, "publish_recovery"):
                    self._draws.delete_withdrawal(event_id, participant.participant_id)
                if not hasattr(self._draws, "publish_recovery"):
                    self._participants.set_status(participant.participant_id, "active")
                    self._events.add(event)
                if isinstance(exc, (DrawConflictError, DrawPersistenceError)):
                    raise
                raise DrawPersistenceError("Could not commit withdrawal recovery.") from exc
            return response
