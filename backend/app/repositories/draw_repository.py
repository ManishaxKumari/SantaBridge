"""Draw persistence contract and temporary in-memory implementation."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from threading import RLock
from typing import Protocol

from botocore.exceptions import ClientError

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
    preferred_givers: dict[str, tuple[str, ...]] | None = None


@dataclass(frozen=True)
class StoredWithdrawal:
    event_id: str
    participant_id: str
    user_id: str
    expected_draw_version: int
    response: RecoveryResponse


class DrawVersionConflictError(RuntimeError):
    """A version key already exists and must never be overwritten."""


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
                preferred_givers={
                    receiver: tuple(givers)
                    for receiver, givers in (draw.preferred_givers or {}).items()
                },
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
                preferred_givers={
                    receiver: tuple(givers)
                    for receiver, givers in (draw.preferred_givers or {}).items()
                },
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
                preferred_givers=draw.preferred_givers,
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
                preferred_givers=draw.preferred_givers,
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
                preferred_givers=draw.preferred_givers,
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


class DynamoDBDrawRepository:
    """Versioned draw storage in SantaBridgeCore.

    Draw metadata and one assignment per giver share the event partition. A
    version is staged before publication; assignment writes are deliberately
    outside a DynamoDB transaction so events larger than the 100-action
    transaction limit are supported. The version pointer changes only in a
    small conditional transaction after completeness is verified.
    """

    def __init__(self, table) -> None:
        self._table = table
        self._client = table.meta.client
        self._table_name = table.name

    @staticmethod
    def _version(version: int) -> str:
        return f"{version:010d}"

    @classmethod
    def _draw_sk(cls, version: int) -> str:
        return f"DRAW#{cls._version(version)}"

    @classmethod
    def _assignment_prefix(cls, version: int) -> str:
        return f"DRAW#{cls._version(version)}#GIVER#"

    def save(self, draw: StoredDraw) -> None:
        """Create a staging header, write rows, then verify complete contents."""
        pk = f"EVENT#{draw.event_id}"
        sk = self._draw_sk(draw.draw_version)
        item = {
            "PK": pk,
            "SK": sk,
            "entity_type": "DRAW",
            "event_id": draw.event_id,
            "draw_version": draw.draw_version,
            "state": "staging",
            "revealed": False,
            "participant_ids": list(draw.participant_ids),
            "participant_count": len(draw.participant_ids),
            "forbidden_pairs": [list(pair) for pair in draw.forbidden_pairs],
            "preferred_givers": {
                receiver: list(givers)
                for receiver, givers in (draw.preferred_givers or {}).items()
            },
            "assignment_count": 0,
            "generated_at": draw.generated_at.isoformat(),
            "staging_expires_at": Decimal(str(draw.generated_at.timestamp() + 86400)),
        }
        created = False
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(PK)",
            )
            created = True
            for giver, recipient in draw.assignment.items():
                self._table.put_item(
                    Item={
                        "PK": pk,
                        "SK": f"{self._assignment_prefix(draw.draw_version)}{giver}",
                        "entity_type": "ASSIGNMENT",
                        "event_id": draw.event_id,
                        "draw_version": draw.draw_version,
                        "giver_id": giver,
                        "recipient_id": recipient,
                    },
                    ConditionExpression="attribute_not_exists(PK)",
                )
            actual = self._read_assignments(draw.event_id, draw.draw_version)
            if set(actual) != set(draw.participant_ids) or actual != draw.assignment:
                raise ValueError("Staged assignment set is incomplete or inconsistent.")
            self._table.update_item(
                Key={"PK": pk, "SK": sk},
                UpdateExpression="SET assignment_count = :count",
                ConditionExpression="#state = :staging",
                ExpressionAttributeNames={"#state": "state"},
                ExpressionAttributeValues={
                    ":count": len(actual),
                    ":staging": "staging",
                },
            )
        except Exception as exc:
            # Best-effort tombstone prevents normal readers/publication from
            # accepting an interrupted staging attempt. Rows remain cleanable.
            try:
                if created:
                    self._table.update_item(
                        Key={"PK": pk, "SK": sk},
                        UpdateExpression="SET #state = :failed",
                        ConditionExpression="#state = :staging",
                        ExpressionAttributeNames={"#state": "state"},
                        ExpressionAttributeValues={
                            ":failed": "failed", ":staging": "staging"
                        },
                    )
            except Exception:
                pass
            if not created and isinstance(exc, ClientError) and _conditional_failure(exc):
                raise DrawVersionConflictError(
                    "A draw already exists for this event version."
                ) from exc
            raise

    def get(self, event_id: str, draw_version: int) -> StoredDraw | None:
        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": self._draw_sk(draw_version)},
            ConsistentRead=True,
        ).get("Item")
        if item is None or item.get("state") not in {
            "drawn", "revealed", "superseded"
        }:
            return None
        assignment = self._read_assignments(event_id, draw_version)
        return StoredDraw(
            event_id=event_id,
            draw_version=draw_version,
            participant_ids=tuple(str(value) for value in item["participant_ids"]),
            forbidden_pairs=tuple(
                (str(pair[0]), str(pair[1])) for pair in item.get("forbidden_pairs", [])
            ),
            assignment=assignment,
            generated_at=datetime.fromisoformat(str(item["generated_at"])),
            revealed=bool(item.get("revealed", False)),
            superseded_by_version=(
                int(item["superseded_by_version"])
                if item.get("superseded_by_version") is not None else None
            ),
            preferred_givers={
                str(receiver): tuple(str(giver) for giver in givers)
                for receiver, givers in item.get("preferred_givers", {}).items()
            },
        )

    def _read_assignments(self, event_id: str, draw_version: int) -> dict[str, str]:
        prefix = self._assignment_prefix(draw_version)
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {
                ":pk": f"EVENT#{event_id}", ":prefix": prefix,
            },
            "ConsistentRead": True,
        }
        result: dict[str, str] = {}
        while True:
            page = self._table.query(**request)
            for row in page.get("Items", []):
                result[str(row["giver_id"])] = str(row["recipient_id"])
            key = page.get("LastEvaluatedKey")
            if key is None:
                return result
            request["ExclusiveStartKey"] = key

    def get_assignment(self, event_id: str, draw_version: int, giver_id: str) -> str | None:
        item = self._table.get_item(
            Key={
                "PK": f"EVENT#{event_id}",
                "SK": f"{self._assignment_prefix(draw_version)}{giver_id}",
            },
            ConsistentRead=True,
        ).get("Item")
        return str(item["recipient_id"]) if item else None

    def get_assignment_metadata(self, event_id: str, draw_version: int) -> StoredDraw | None:
        """Read published version metadata without loading other assignments."""
        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": self._draw_sk(draw_version)},
            ConsistentRead=True,
        ).get("Item")
        if item is None or item.get("state") not in {"drawn", "revealed"}:
            return None
        if int(item.get("assignment_count", -1)) != int(item.get("participant_count", -2)):
            return None
        return StoredDraw(
            event_id=event_id,
            draw_version=draw_version,
            participant_ids=tuple(str(value) for value in item["participant_ids"]),
            forbidden_pairs=tuple(
                (str(pair[0]), str(pair[1])) for pair in item.get("forbidden_pairs", [])
            ),
            assignment={},
            generated_at=datetime.fromisoformat(str(item["generated_at"])),
            revealed=bool(item.get("revealed", False)),
            superseded_by_version=None,
            preferred_givers={},
        )

    def list_history(self, event_id: str) -> list[StoredDraw]:
        """Read all published version headers from an event partition."""
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "FilterExpression": "entity_type = :draw",
            "ExpressionAttributeValues": {
                ":pk": f"EVENT#{event_id}", ":prefix": "DRAW#", ":draw": "DRAW",
            },
            "ConsistentRead": True,
        }
        versions: list[int] = []
        while True:
            page = self._table.query(**request)
            versions.extend(
                int(row["draw_version"])
                for row in page.get("Items", [])
                if row.get("state") in {"drawn", "revealed", "superseded"}
            )
            key = page.get("LastEvaluatedKey")
            if key is None:
                break
            request["ExclusiveStartKey"] = key
        return [draw for version in sorted(versions)
                if (draw := self.get(event_id, version)) is not None]

    def cleanup_stale_staging(self, event_id: str, draw_version: int) -> bool:
        """Delete an unpublished staging version after its 24-hour lease.

        Safe to invoke from a maintenance job: it only tombstones an expired
        staging header while the event pointer is still below that version.
        Failed rows can be deleted immediately under the same pointer guard.
        """
        header_key = {"PK": f"EVENT#{event_id}", "SK": self._draw_sk(draw_version)}
        event = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": "META"}, ConsistentRead=True
        ).get("Item")
        if event is not None and int(event.get("draw_version", 0)) >= draw_version:
            return False
        header = self._table.get_item(Key=header_key, ConsistentRead=True).get("Item")
        if header is None:
            return False
        state = header.get("state")
        now = datetime.now(timezone.utc).timestamp()
        if state == "staging" and float(header.get("staging_expires_at", 0)) > now:
            return False
        if state not in {"staging", "failed"}:
            return False
        try:
            self._table.update_item(
                Key=header_key,
                UpdateExpression="SET #state = :failed",
                ConditionExpression="#state = :observed",
                ExpressionAttributeNames={"#state": "state"},
                ExpressionAttributeValues={":failed": "failed", ":observed": state},
            )
        except ClientError as exc:
            if _conditional_failure(exc):
                return False
            raise
        self._delete_version_rows(event_id, draw_version)
        return True

    def delete(self, event_id: str, draw_version: int) -> None:
        header = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": self._draw_sk(draw_version)},
            ConsistentRead=True,
        ).get("Item")
        if header is None or header.get("state") not in {"staging", "failed"}:
            return
        event = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": "META"},
            ConsistentRead=True,
        ).get("Item")
        if event is not None and int(event.get("draw_version", 0)) >= draw_version:
            return
        self._delete_version_rows(event_id, draw_version)

    def _delete_version_rows(self, event_id: str, draw_version: int) -> None:
        pk = f"EVENT#{event_id}"
        prefix = self._assignment_prefix(draw_version)
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {":pk": pk, ":prefix": prefix},
            "ConsistentRead": True,
        }
        keys = []
        while True:
            page = self._table.query(**request)
            keys.extend({"PK": row["PK"], "SK": row["SK"]} for row in page.get("Items", []))
            key = page.get("LastEvaluatedKey")
            if key is None:
                break
            request["ExclusiveStartKey"] = key
        for offset in range(0, len(keys), 25):
            with self._table.batch_writer() as batch:
                for key in keys[offset:offset + 25]:
                    batch.delete_item(Key=key)
        self._table.delete_item(
            Key={"PK": pk, "SK": self._draw_sk(draw_version)},
            ConditionExpression="#state IN (:staging, :failed)",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={":staging": "staging", ":failed": "failed"},
        )

    def publish_draw(
        self,
        draw: StoredDraw,
        expected_version: int,
        expected_participant_revision: int | None = None,
    ) -> bool:
        """Atomically publish staged version and advance EVENT/META."""
        event_pk = f"EVENT#{draw.event_id}"
        revision_condition = ""
        expression_values = {
            ":drawn": "drawn", ":open": "open",
            ":event": "EVENT", ":expected": expected_version,
            ":next": draw.draw_version,
        }
        if expected_participant_revision is not None:
            revision_condition = (
                " AND (participant_revision = :participant_revision OR "
                "attribute_not_exists(participant_revision))"
                if expected_participant_revision == 0
                else " AND participant_revision = :participant_revision"
            )
            expression_values[":participant_revision"] = expected_participant_revision
        actions = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": event_pk, "SK": "META"},
                "UpdateExpression": "SET #status = :drawn, draw_version = :next",
                "ConditionExpression": (
                    "entity_type = :event AND #status = :open AND draw_version = :expected"
                    + revision_condition
                ),
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": expression_values,
            }},
            self._publish_state_action(
                draw.event_id, draw.draw_version, "drawn", len(draw.participant_ids)
            ),
        ]
        try:
            self._client.transact_write_items(TransactItems=actions)
            return True
        except ClientError as exc:
            if _conditional_failure(exc):
                return False
            raise

    def publish_recovery(
        self, draw: StoredDraw, *, expected_version: int, expected_status: str,
        participant_id: str, withdrawal: StoredWithdrawal,
    ) -> bool:
        """Publish recovery and withdraw member in one small transaction."""
        event_pk = f"EVENT#{draw.event_id}"
        state = "revealed" if draw.revealed else "drawn"
        actions = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": event_pk, "SK": "META"},
                "UpdateExpression": "SET draw_version = :next, active_participant_count = :count, updated_at = :now",
                "ConditionExpression": "entity_type = :event AND #status = :status AND draw_version = :expected AND active_participant_count = :old_count",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {
                    ":event": "EVENT", ":status": expected_status,
                    ":expected": expected_version, ":next": draw.draw_version,
                    ":count": len(draw.participant_ids),
                    ":old_count": len(draw.participant_ids) + 1,
                    ":now": datetime.now().astimezone().isoformat(),
                },
            }},
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": event_pk, "SK": f"MEMBER#{participant_id}"},
                "UpdateExpression": "SET #status = :withdrawn, updated_at = :now, withdrawn_at = :now",
                "ConditionExpression": "#status = :active",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {
                    ":withdrawn": "withdrawn", ":active": "active",
                    ":now": datetime.now().astimezone().isoformat(),
                },
            }},
            self._publish_state_action(
                draw.event_id, draw.draw_version, state, len(draw.participant_ids)
            ),
            self._supersede_action(draw.event_id, expected_version, draw.draw_version),
            {"Put": {
                "TableName": self._table_name,
                "Item": self._withdrawal_item(withdrawal),
                "ConditionExpression": "attribute_not_exists(PK)",
            }},
        ]
        try:
            self._client.transact_write_items(TransactItems=actions)
            return True
        except ClientError as exc:
            if _conditional_failure(exc):
                return False
            raise

    def _publish_state_action(
        self, event_id: str, version: int, state: str, assignment_count: int
    ) -> dict:
        return {"Update": {
            "TableName": self._table_name,
            "Key": {"PK": f"EVENT#{event_id}", "SK": self._draw_sk(version)},
            "UpdateExpression": "SET #state = :state, revealed = :revealed",
            "ConditionExpression": "#state = :staging AND assignment_count = :count AND participant_count = :count",
            "ExpressionAttributeNames": {"#state": "state"},
            "ExpressionAttributeValues": {
                ":state": state, ":revealed": state == "revealed",
                ":staging": "staging", ":count": assignment_count,
            },
        }}

    def _supersede_action(self, event_id: str, version: int, next_version: int) -> dict:
        return {"Update": {
            "TableName": self._table_name,
            "Key": {"PK": f"EVENT#{event_id}", "SK": self._draw_sk(version)},
            "UpdateExpression": "SET #state = :superseded, superseded_by_version = :next",
            "ConditionExpression": "#state IN (:drawn, :revealed)",
            "ExpressionAttributeNames": {"#state": "state"},
            "ExpressionAttributeValues": {
                ":superseded": "superseded", ":next": next_version,
                ":drawn": "drawn", ":revealed": "revealed",
            },
        }}

    @staticmethod
    def _withdrawal_item(withdrawal: StoredWithdrawal) -> dict:
        return {
            "PK": f"EVENT#{withdrawal.event_id}",
            "SK": f"RECOVERY#{withdrawal.participant_id}",
            "entity_type": "RECOVERY",
            "event_id": withdrawal.event_id,
            "participant_id": withdrawal.participant_id,
            "user_id": withdrawal.user_id,
            "expected_draw_version": withdrawal.expected_draw_version,
            "response_json": withdrawal.response.model_dump_json(),
        }

    def set_revealed(self, event_id: str, draw_version: int, revealed: bool) -> bool:
        if not revealed:
            return False
        try:
            self._client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": self._table_name,
                    "Key": {"PK": f"EVENT#{event_id}", "SK": "META"},
                    "UpdateExpression": "SET #status = :revealed",
                    "ConditionExpression": "#status = :drawn AND draw_version = :version",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {
                        ":revealed": "revealed", ":drawn": "drawn",
                        ":version": draw_version,
                    },
                }},
                {"Update": {
                    "TableName": self._table_name,
                    "Key": {"PK": f"EVENT#{event_id}", "SK": self._draw_sk(draw_version)},
                    "UpdateExpression": "SET #state = :revealed, revealed = :true",
                    "ConditionExpression": "#state = :drawn",
                    "ExpressionAttributeNames": {"#state": "state"},
                    "ExpressionAttributeValues": {
                        ":revealed": "revealed", ":drawn": "drawn",
                        ":true": True,
                    },
                }},
            ])
            return True
        except ClientError as exc:
            if _conditional_failure(exc):
                return False
            raise

    def mark_superseded(self, event_id: str, draw_version: int, superseded_by_version: int) -> bool:
        try:
            self._client.update_item(
                TableName=self._table_name,
                Key={"PK": {"S": f"EVENT#{event_id}"}, "SK": {"S": self._draw_sk(draw_version)}},
                UpdateExpression="SET #state = :superseded, superseded_by_version = :next",
                ConditionExpression="#state IN (:drawn, :revealed)",
                ExpressionAttributeNames={"#state": "state"},
                ExpressionAttributeValues={
                    ":superseded": {"S": "superseded"}, ":next": {"N": str(superseded_by_version)},
                    ":drawn": {"S": "drawn"}, ":revealed": {"S": "revealed"},
                },
            )
            return True
        except ClientError as exc:
            if _conditional_failure(exc):
                return False
            raise

    def clear_superseded(self, event_id: str, draw_version: int) -> None:
        # Historical records are immutable once superseded in persistent mode.
        return None

    def save_withdrawal(self, withdrawal: StoredWithdrawal) -> None:
        self._table.put_item(
            Item={
                "PK": f"EVENT#{withdrawal.event_id}",
                "SK": f"RECOVERY#{withdrawal.participant_id}",
                "entity_type": "RECOVERY",
                "event_id": withdrawal.event_id,
                "participant_id": withdrawal.participant_id,
                "user_id": withdrawal.user_id,
                "expected_draw_version": withdrawal.expected_draw_version,
                "response_json": withdrawal.response.model_dump_json(),
            },
            ConditionExpression="attribute_not_exists(PK)",
        )

    def get_withdrawal(self, event_id: str, participant_id: str) -> StoredWithdrawal | None:
        import json
        from app.schemas.draws import RecoveryResponse

        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": f"RECOVERY#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        if item is None:
            return None
        return StoredWithdrawal(
            event_id=event_id,
            participant_id=participant_id,
            user_id=str(item["user_id"]),
            expected_draw_version=int(item["expected_draw_version"]),
            response=RecoveryResponse.model_validate(json.loads(str(item["response_json"]))),
        )

    def delete_withdrawal(self, event_id: str, participant_id: str) -> None:
        self._table.delete_item(
            Key={"PK": f"EVENT#{event_id}", "SK": f"RECOVERY#{participant_id}"}
        )


def _conditional_failure(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConditionalCheckFailedException", "TransactionCanceledException",
    }
