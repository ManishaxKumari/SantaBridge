"""Choose the withdrawal workflow from the event's current draw state."""

from app.repositories.draw_repository import DrawRepository
from app.repositories.event_repository import EventRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.settings_repository import SettingsRepository
from app.schemas.draws import RecoveryResponse
from app.schemas.participants import ParticipantWithdrawalResponse
from app.services.draw_service import DrawService
from app.services.event_service import EventService
from app.services.participant_service import ParticipantConflictError, ParticipantService


class WithdrawalService:
    def __init__(
        self,
        event_repository: EventRepository,
        participant_repository: ParticipantRepository,
        settings_repository: SettingsRepository,
        draw_repository: DrawRepository,
    ) -> None:
        self._events = EventService(event_repository)
        self._before_draw = ParticipantService(event_repository, participant_repository)
        self._draws = DrawService(
            event_repository,
            participant_repository,
            settings_repository,
            draw_repository,
        )

    def withdraw(
        self,
        event_id: str,
        user_id: str,
        expected_draw_version: int | None,
    ) -> ParticipantWithdrawalResponse | RecoveryResponse:
        event = self._events.get_event(event_id)
        if event.status == "open" and event.draw_version == 0:
            if expected_draw_version not in (None, 0):
                raise ParticipantConflictError("The expected draw version is stale.")
            return self._before_draw.withdraw(event_id, user_id)
        if event.status in {"drawn", "revealed"}:
            return self._draws.withdraw_after_draw(
                event_id, user_id, expected_draw_version
            )
        raise ParticipantConflictError("Withdrawal is unavailable in the current event state.")
