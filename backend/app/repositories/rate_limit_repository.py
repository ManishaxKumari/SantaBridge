"""Atomic invitation rate-limit counters for memory and DynamoDB storage."""

from hashlib import sha256
from threading import Lock
import time
from typing import Protocol

from botocore.exceptions import ClientError


class RateLimitExceededError(RuntimeError):
    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        super().__init__("Too many invitation requests. Try again later.")


class RateLimitRepository(Protocol):
    def consume(
        self, scope: str, *, limit: int, window_seconds: int, now_epoch: int | None = None
    ) -> None: ...


class InMemoryRateLimitRepository:
    """Process-local adapter for tests and lightweight local development."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[int, int]] = {}
        self._lock = Lock()

    def consume(
        self, scope: str, *, limit: int, window_seconds: int, now_epoch: int | None = None
    ) -> None:
        now = int(time.time()) if now_epoch is None else now_epoch
        start = (now // window_seconds) * window_seconds
        with self._lock:
            current_start, count = self._buckets.get(scope, (start, 0))
            if current_start != start:
                current_start, count = start, 0
            if count >= limit:
                raise RateLimitExceededError(start + window_seconds - now)
            self._buckets[scope] = (current_start, count + 1)


class DynamoDBRateLimitRepository:
    """One fixed-size counter item per hashed subject and operation."""

    def __init__(self, table) -> None:
        self._table = table

    def consume(
        self, scope: str, *, limit: int, window_seconds: int, now_epoch: int | None = None
    ) -> None:
        now = int(time.time()) if now_epoch is None else now_epoch
        window_start = (now // window_seconds) * window_seconds
        digest = sha256(scope.encode("utf-8")).hexdigest()
        key = {"PK": f"RATE#INVITATION#{digest}", "SK": "COUNTER"}

        for _ in range(3):
            try:
                self._table.update_item(
                    Key=key,
                    UpdateExpression="SET window_start_epoch = :window, request_count = :one",
                    ConditionExpression=(
                        "attribute_not_exists(window_start_epoch) "
                        "OR window_start_epoch < :window"
                    ),
                    ExpressionAttributeValues={":window": window_start, ":one": 1},
                )
                return
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise

            try:
                self._table.update_item(
                    Key=key,
                    UpdateExpression="ADD request_count :one",
                    ConditionExpression=(
                        "window_start_epoch = :window AND request_count < :limit"
                    ),
                    ExpressionAttributeValues={
                        ":window": window_start,
                        ":one": 1,
                        ":limit": limit,
                    },
                )
                return
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise
                current = self._table.get_item(Key=key, ConsistentRead=True).get("Item")
                if current and int(current.get("window_start_epoch", -1)) == window_start:
                    raise RateLimitExceededError(window_start + window_seconds - now) from exc

        # Reaching this means a window rolled over during repeated updates.
        raise RateLimitExceededError(window_start + window_seconds - now)
