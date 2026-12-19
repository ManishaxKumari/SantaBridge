"""In-memory storage for private participant preferences and restrictions."""

from typing import Protocol

from botocore.exceptions import ClientError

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


class SettingsRepositoryConflictError(RuntimeError):
    """Event or membership state changed before the private settings write."""


class DynamoDBSettingsRepository:
    """Private preferences/restrictions stored under their event partition."""

    def __init__(self, table) -> None:
        self._table = table
        self._client = table.meta.client
        self._table_name = table.name

    @staticmethod
    def _preferences_sk(participant_id: str) -> str:
        return f"SETTINGS#PREFERENCES#{participant_id}"

    @staticmethod
    def _restrictions_sk(participant_id: str) -> str:
        return f"SETTINGS#RESTRICTIONS#{participant_id}"

    def get_preferences(self, event_id: str, participant_id: str) -> PreferencesResponse | None:
        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": self._preferences_sk(participant_id)},
            ConsistentRead=True,
        ).get("Item")
        if item is None:
            return None
        return PreferencesResponse(
            event_id=event_id,
            participant_id=participant_id,
            preferred_giver_ids=list(item["preferred_giver_ids"]),
            updated_at=item.get("updated_at"),
        )

    def save_preferences(self, value: PreferencesResponse) -> None:
        self._save(
            event_id=value.event_id,
            participant_id=value.participant_id,
            sk=self._preferences_sk(value.participant_id),
            entity_type="PREFERENCES",
            attributes={"preferred_giver_ids": list(value.preferred_giver_ids)},
            updated_at=value.updated_at,
        )

    def list_preferences(self, event_id: str) -> list[PreferencesResponse]:
        items = self._query(event_id, "SETTINGS#PREFERENCES#")
        return [
            PreferencesResponse(
                event_id=event_id,
                participant_id=str(item["participant_id"]),
                preferred_giver_ids=list(item["preferred_giver_ids"]),
                updated_at=item.get("updated_at"),
            )
            for item in items
        ]

    def get_restrictions(self, event_id: str, participant_id: str) -> RestrictionsResponse | None:
        item = self._table.get_item(
            Key={"PK": f"EVENT#{event_id}", "SK": self._restrictions_sk(participant_id)},
            ConsistentRead=True,
        ).get("Item")
        if item is None:
            return None
        return RestrictionsResponse(
            event_id=event_id,
            participant_id=participant_id,
            forbidden_giver_ids=list(item["forbidden_giver_ids"]),
            forbidden_recipient_ids=list(item["forbidden_recipient_ids"]),
            updated_at=item.get("updated_at"),
        )

    def save_restrictions(self, value: RestrictionsResponse) -> None:
        self._save(
            event_id=value.event_id,
            participant_id=value.participant_id,
            sk=self._restrictions_sk(value.participant_id),
            entity_type="RESTRICTIONS",
            attributes={
                "forbidden_giver_ids": list(value.forbidden_giver_ids),
                "forbidden_recipient_ids": list(value.forbidden_recipient_ids),
            },
            updated_at=value.updated_at,
        )

    def list_restrictions(self, event_id: str) -> list[RestrictionsResponse]:
        items = self._query(event_id, "SETTINGS#RESTRICTIONS#")
        return [
            RestrictionsResponse(
                event_id=event_id,
                participant_id=str(item["participant_id"]),
                forbidden_giver_ids=list(item["forbidden_giver_ids"]),
                forbidden_recipient_ids=list(item["forbidden_recipient_ids"]),
                updated_at=item.get("updated_at"),
            )
            for item in items
        ]

    def _save(
        self, *, event_id: str, participant_id: str, sk: str, entity_type: str,
        attributes: dict[str, object], updated_at,
    ) -> None:
        item = {
            "PK": f"EVENT#{event_id}",
            "SK": sk,
            "entity_type": entity_type,
            "event_id": event_id,
            "participant_id": participant_id,
            **attributes,
        }
        if updated_at is not None:
            item["updated_at"] = updated_at.isoformat()
        try:
            self._client.transact_write_items(TransactItems=[
                {"ConditionCheck": {
                    "TableName": self._table_name,
                    "Key": {"PK": f"EVENT#{event_id}", "SK": "META"},
                    "ConditionExpression": "entity_type = :event AND #status = :open",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":event": "EVENT", ":open": "open"},
                }},
                {"ConditionCheck": {
                    "TableName": self._table_name,
                    "Key": {"PK": f"EVENT#{event_id}", "SK": f"MEMBER#{participant_id}"},
                    "ConditionExpression": "#status = :active",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {":active": "active"},
                }},
                {"Put": {"TableName": self._table_name, "Item": item}},
            ])
        except ClientError as exc:
            if _conditional_failure(exc):
                raise SettingsRepositoryConflictError(
                    "An open event and active membership are required to save participant settings."
                ) from exc
            raise

    def _query(self, event_id: str, sort_key_prefix: str) -> list[dict[str, object]]:
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "ExpressionAttributeValues": {
                ":pk": f"EVENT#{event_id}", ":prefix": sort_key_prefix,
            },
            "ConsistentRead": True,
        }
        result: list[dict[str, object]] = []
        while True:
            page = self._table.query(**request)
            result.extend(page.get("Items", []))
            key = page.get("LastEvaluatedKey")
            if key is None:
                return result
            request["ExclusiveStartKey"] = key


def _conditional_failure(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConditionalCheckFailedException", "TransactionCanceledException",
    }
