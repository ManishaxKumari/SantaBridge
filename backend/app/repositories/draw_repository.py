"""Draw persistence contract and temporary in-memory implementation."""

from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import Protocol


@dataclass(frozen=True)
class StoredDraw:
    """Internal draw record. Its assignment map must never be returned by routes."""

    event_id: str
    draw_version: int
    participant_ids: tuple[str, ...]
    forbidden_pairs: tuple[tuple[str, str], ...]
    assignment: dict[str, str]
    generated_at: datetime


class DrawRepository(Protocol):
    def save(self, draw: StoredDraw) -> None: ...

    def get(self, event_id: str, draw_version: int) -> StoredDraw | None: ...

    def delete(self, event_id: str, draw_version: int) -> None: ...


class InMemoryDrawRepository:
    """Process-local draw storage; draw records disappear on server restart."""

    def __init__(self) -> None:
        self._draws: dict[tuple[str, int], StoredDraw] = {}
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
            )

    def delete(self, event_id: str, draw_version: int) -> None:
        with self._lock:
            self._draws.pop((event_id, draw_version), None)
