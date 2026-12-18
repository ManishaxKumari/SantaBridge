"""In-memory storage for private participant preferences and restrictions."""

from typing import Protocol

from app.schemas.settings import PreferencesResponse, RestrictionsResponse


class SettingsRepository(Protocol):
    def get_preferences(self, event_id: str, participant_id: str) -> PreferencesResponse | None: ...

    def save_preferences(self, value: PreferencesResponse) -> None: ...

    def list_preferences(self, event_id: str) -> list[PreferencesResponse]: ...

    def get_restrictions(self, event_id: str, participant_id: str) -> RestrictionsResponse | None: ...

    def save_restrictions(self, value: RestrictionsResponse) -> None: ...

    def list_restrictions(self, event_id: str) -> list[RestrictionsResponse]: ...


class InMemorySettingsRepository:
    """Process-local settings; private records disappear when the app restarts."""

    def __init__(self) -> None:
        self._preferences: dict[tuple[str, str], PreferencesResponse] = {}
        self._restrictions: dict[tuple[str, str], RestrictionsResponse] = {}

    def get_preferences(self, event_id: str, participant_id: str) -> PreferencesResponse | None:
        return self._preferences.get((event_id, participant_id))

    def save_preferences(self, value: PreferencesResponse) -> None:
        self._preferences[(value.event_id, value.participant_id)] = value

    def list_preferences(self, event_id: str) -> list[PreferencesResponse]:
        return [value for (stored_event_id, _), value in self._preferences.items()
                if stored_event_id == event_id]

    def get_restrictions(self, event_id: str, participant_id: str) -> RestrictionsResponse | None:
        return self._restrictions.get((event_id, participant_id))

    def save_restrictions(self, value: RestrictionsResponse) -> None:
        self._restrictions[(value.event_id, value.participant_id)] = value

    def list_restrictions(self, event_id: str) -> list[RestrictionsResponse]:
        return [value for (stored_event_id, _), value in self._restrictions.items()
                if stored_event_id == event_id]
