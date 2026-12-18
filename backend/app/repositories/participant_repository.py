"""Participant storage contract and temporary in-memory repository."""

from typing import Protocol

from app.schemas.participants import ParticipantResponse


class ParticipantRepository(Protocol):
    def add(self, participant: ParticipantResponse, user_id: str) -> None: ...

    def get_by_user(self, event_id: str, user_id: str) -> ParticipantResponse | None: ...

    def list_by_event(self, event_id: str) -> list[ParticipantResponse]: ...

    def set_status(self, participant_id: str, status: str) -> ParticipantResponse | None: ...


class InMemoryParticipantRepository:
    """Process-local participant records; all records disappear on restart."""

    def __init__(self) -> None:
        self._participants: dict[str, ParticipantResponse] = {}
        self._user_by_participant: dict[str, str] = {}

    def add(self, participant: ParticipantResponse, user_id: str) -> None:
        self._participants[participant.participant_id] = participant
        self._user_by_participant[participant.participant_id] = user_id

    def get_by_user(self, event_id: str, user_id: str) -> ParticipantResponse | None:
        return next(
            (p for p in self._participants.values()
             if p.event_id == event_id and self._user_by_participant[p.participant_id] == user_id),
            None,
        )

    def list_by_event(self, event_id: str) -> list[ParticipantResponse]:
        return sorted(
            (p for p in self._participants.values() if p.event_id == event_id),
            key=lambda participant: participant.joined_at,
        )

    def set_status(self, participant_id: str, status: str) -> ParticipantResponse | None:
        participant = self._participants.get(participant_id)
        if participant is None:
            return None
        updated = participant.model_copy(update={"status": status})
        self._participants[participant_id] = updated
        return updated
