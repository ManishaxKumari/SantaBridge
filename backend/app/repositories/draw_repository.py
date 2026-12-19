"""Draw persistence contract and temporary in-memory implementation."""

from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import Protocol

from app.schemas.draws import RecoveryResponse


@dataclass(frozen=True)
class StoredDraw:
    """Internal draw record. Its assignment map must never be returned by routes."""

    event_id: str
    draw_version: int
    participant_ids: tuple[str, ...]
    forbidden_pairs: tuple[tuple[str, str], ...]
    assignment: dict[str, str]
    generated_at: datetime
    revealed: bool = False
    superseded_by_version: int | None = None


@dataclass(frozen=True)
class StoredWithdrawal:
    event_id: str
    participant_id: str
    user_id: str
    expected_draw_version: int
    response: RecoveryResponse


class DrawRepository(Protocol):
    def save(self, draw: StoredDraw) -> None: ...

    def get(self, event_id: str, draw_version: int) -> StoredDraw | None: ...

    def delete(self, event_id: str, draw_version: int) -> None: ...

    def set_revealed(self, event_id: str, draw_version: int, revealed: bool) -> bool: ...

    def mark_superseded(
        self, event_id: str, draw_version: int, superseded_by_version: int
    ) -> bool: ...

    def clear_superseded(self, event_id: str, draw_version: int) -> None: ...

    def save_withdrawal(self, withdrawal: StoredWithdrawal) -> None: ...

    def get_withdrawal(
        self, event_id: str, participant_id: str
    ) -> StoredWithdrawal | None: ...

    def delete_withdrawal(self, event_id: str, participant_id: str) -> None: ...


class InMemoryDrawRepository:
    """Process-local draw storage; draw records disappear on server restart."""

    def __init__(self) -> None:
        self._draws: dict[tuple[str, int], StoredDraw] = {}
        self._withdrawals: dict[tuple[str, str], StoredWithdrawal] = {}
        self._lock = RLock()

    def save(self, draw: StoredDraw) -> None:
        key = (draw.event_id, draw.draw_version)
        with self._lock:
            if key in self._draws:
                raise ValueError("A draw already exists for this event version.")
            self._draws[key] = StoredDraw(
                event_id=draw.event_id,
                draw_version=draw.draw_version,
                participant_ids=tuple(draw.participant_ids),
                forbidden_pairs=tuple(draw.forbidden_pairs),
                assignment=dict(draw.assignment),
                generated_at=draw.generated_at,
                revealed=draw.revealed,
                superseded_by_version=draw.superseded_by_version,
            )

    def get(self, event_id: str, draw_version: int) -> StoredDraw | None:
        with self._lock:
            draw = self._draws.get((event_id, draw_version))
            if draw is None:
                return None
            return StoredDraw(
                event_id=draw.event_id,
                draw_version=draw.draw_version,
                participant_ids=tuple(draw.participant_ids),
                forbidden_pairs=tuple(draw.forbidden_pairs),
                assignment=dict(draw.assignment),
                generated_at=draw.generated_at,
                revealed=draw.revealed,
                superseded_by_version=draw.superseded_by_version,
            )

    def delete(self, event_id: str, draw_version: int) -> None:
        with self._lock:
            self._draws.pop((event_id, draw_version), None)

    def set_revealed(self, event_id: str, draw_version: int, revealed: bool) -> bool:
        key = (event_id, draw_version)
        with self._lock:
            draw = self._draws.get(key)
            if draw is None:
                return False
            self._draws[key] = StoredDraw(
                event_id=draw.event_id,
                draw_version=draw.draw_version,
                participant_ids=draw.participant_ids,
                forbidden_pairs=draw.forbidden_pairs,
                assignment=dict(draw.assignment),
                generated_at=draw.generated_at,
                revealed=revealed,
                superseded_by_version=draw.superseded_by_version,
            )
            return True

    def mark_superseded(
        self, event_id: str, draw_version: int, superseded_by_version: int
    ) -> bool:
        key = (event_id, draw_version)
        with self._lock:
            draw = self._draws.get(key)
            if draw is None or draw.superseded_by_version is not None:
                return False
            self._draws[key] = StoredDraw(
                event_id=draw.event_id,
                draw_version=draw.draw_version,
                participant_ids=draw.participant_ids,
                forbidden_pairs=draw.forbidden_pairs,
                assignment=dict(draw.assignment),
                generated_at=draw.generated_at,
                revealed=draw.revealed,
                superseded_by_version=superseded_by_version,
            )
            return True

    def clear_superseded(self, event_id: str, draw_version: int) -> None:
        key = (event_id, draw_version)
        with self._lock:
            draw = self._draws.get(key)
            if draw is None:
                return
            self._draws[key] = StoredDraw(
                event_id=draw.event_id,
                draw_version=draw.draw_version,
                participant_ids=draw.participant_ids,
                forbidden_pairs=draw.forbidden_pairs,
                assignment=dict(draw.assignment),
                generated_at=draw.generated_at,
                revealed=draw.revealed,
                superseded_by_version=None,
            )

    def save_withdrawal(self, withdrawal: StoredWithdrawal) -> None:
        key = (withdrawal.event_id, withdrawal.participant_id)
        with self._lock:
            if key in self._withdrawals:
                raise ValueError("A withdrawal recovery already exists for this participant.")
            self._withdrawals[key] = withdrawal

    def get_withdrawal(
        self, event_id: str, participant_id: str
    ) -> StoredWithdrawal | None:
        with self._lock:
            stored = self._withdrawals.get((event_id, participant_id))
            if stored is None:
                return None
            return StoredWithdrawal(
                event_id=stored.event_id,
                participant_id=stored.participant_id,
                user_id=stored.user_id,
                expected_draw_version=stored.expected_draw_version,
                response=stored.response.model_copy(deep=True),
            )

    def delete_withdrawal(self, event_id: str, participant_id: str) -> None:
        with self._lock:
            self._withdrawals.pop((event_id, participant_id), None)
