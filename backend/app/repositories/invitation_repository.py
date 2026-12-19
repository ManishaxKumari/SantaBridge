"""Secure invitation-code repository adapters for SantaBridgeCore."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol

from botocore.exceptions import ClientError


class InvitationRecord(dict):
    """Internal invitation fields; raw invitation codes are never stored."""


class InvitationRepository(Protocol):
    def create(self, invitation: dict[str, object]) -> None: ...
    def get_by_digest(self, digest: str) -> dict[str, object] | None: ...
    def list_for_event(self, event_id: str) -> list[dict[str, object]]: ...
    def revoke(self, event_id: str, invitation_id: str) -> bool: ...


class InMemoryInvitationRepository:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, object]] = {}
        self._event_index: dict[tuple[str, str], str] = {}

    def create(self, invitation: dict[str, object]) -> None:
        digest = str(invitation["code_digest"])
        self._items[digest] = dict(invitation)
        self._event_index[(str(invitation["event_id"]), str(invitation["invitation_id"]))] = digest

    def get_by_digest(self, digest: str) -> dict[str, object] | None:
        item = self._items.get(digest)
        return dict(item) if item else None

    def list_for_event(self, event_id: str) -> list[dict[str, object]]:
        records: list[dict[str, object]] = []
        for (record_event_id, _), digest in self._event_index.items():
            if record_event_id != event_id:
                continue
            item = self._items.get(digest)
            if item is None:
                continue
            records.append({
                "invitation_id": item["invitation_id"],
                "event_id": item["event_id"],
                "created_at": item["created_at"],
                "expires_at": item["expires_at"],
                "revoked": bool(item.get("revoked", False)),
            })
        return sorted(records, key=lambda item: str(item["created_at"]), reverse=True)

    def revoke(self, event_id: str, invitation_id: str) -> bool:
        digest = self._event_index.get((event_id, invitation_id))
        if digest is None or self._items[digest].get("revoked"):
            return False
        self._items[digest]["revoked"] = True
        return True


class DynamoDBInvitationRepository:
    def __init__(self, table) -> None:
        self._table = table
        self._client = table.meta.client
        self._table_name = table.name

    def create(self, invitation: dict[str, object]) -> None:
        event_id = str(invitation["event_id"])
        invitation_id = str(invitation["invitation_id"])
        digest = str(invitation["code_digest"])
        primary = {
            "PK": f"INVITE#{digest}", "SK": "META", "entity_type": "INVITATION",
            **invitation,
        }
        event_row = {
            "PK": f"EVENT#{event_id}", "SK": f"INVITATION#{invitation_id}",
            "entity_type": "EVENT_INVITATION", "invitation_id": invitation_id,
            "event_id": event_id, "code_digest": digest,
            "expires_at_epoch": invitation["expires_at_epoch"], "revoked": False,
            "created_at": invitation["created_at"],
        }
        self._client.transact_write_items(TransactItems=[
            {"Put": {"TableName": self._table_name, "Item": primary,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self._table_name, "Item": event_row,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
        ])

    def get_by_digest(self, digest: str) -> dict[str, object] | None:
        result = self._table.get_item(Key={"PK": f"INVITE#{digest}", "SK": "META"}, ConsistentRead=True)
        item = result.get("Item")
        return dict(item) if item else None

    def list_for_event(self, event_id: str) -> list[dict[str, object]]:
        records: list[dict[str, object]] = []
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {
                ":pk": f"EVENT#{event_id}",
                ":prefix": "INVITATION#",
            },
            # Deliberately exclude code_digest; this is a metadata-only query.
            "ProjectionExpression": "invitation_id, event_id, created_at, expires_at_epoch, revoked",
            "ConsistentRead": True,
        }
        while True:
            page = self._table.query(**request)
            for item in page.get("Items", []):
                expires_at = datetime.fromtimestamp(
                    float(item["expires_at_epoch"]), tz=timezone.utc
                )
                records.append({
                    "invitation_id": item["invitation_id"],
                    "event_id": item["event_id"],
                    "created_at": item["created_at"],
                    "expires_at": expires_at.isoformat(),
                    "revoked": bool(item.get("revoked", False)),
                })
            last_key = page.get("LastEvaluatedKey")
            if last_key is None:
                break
            request["ExclusiveStartKey"] = last_key
        return sorted(records, key=lambda item: str(item["created_at"]), reverse=True)

    def revoke(self, event_id: str, invitation_id: str) -> bool:
        index_key = {"PK": f"EVENT#{event_id}", "SK": f"INVITATION#{invitation_id}"}
        row = self._table.get_item(Key=index_key, ConsistentRead=True).get("Item")
        if row is None or row.get("revoked"):
            return False
        digest = str(row["code_digest"])
        try:
            self._client.transact_write_items(TransactItems=[
                {"Update": {"TableName": self._table_name,
                    "Key": {"PK": f"INVITE#{digest}", "SK": "META"},
                    "UpdateExpression": "SET revoked = :yes",
                    "ConditionExpression": "event_id = :event AND revoked = :no AND expires_at_epoch > :now",
                    "ExpressionAttributeValues": {":yes": True, ":no": False,
                        ":event": event_id, ":now": Decimal(str(datetime.now(timezone.utc).timestamp()))}}},
                {"Update": {"TableName": self._table_name, "Key": index_key,
                    "UpdateExpression": "SET revoked = :yes",
                    "ConditionExpression": "code_digest = :digest AND revoked = :no",
                    "ExpressionAttributeValues": {":yes": True, ":no": False, ":digest": digest}}},
            ])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"ConditionalCheckFailedException", "TransactionCanceledException"}:
                return False
            raise
        return True
