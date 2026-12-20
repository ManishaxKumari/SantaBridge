"""Participant repository contract plus memory and DynamoDB adapters."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol

from botocore.exceptions import ClientError

from app.schemas.participants import ParticipantResponse


class DuplicateMembershipError(ValueError):
    """The user already has a membership record in this event."""


class ParticipantRepositoryConflictError(RuntimeError):
    """A participant write conflicted with persisted event/member state."""


class ParticipantStatusConflictError(ValueError):
    """The participant status changed before a conditional update completed."""


def _participant_from_item(item: dict[str, object]) -> ParticipantResponse:
    return ParticipantResponse(
        participant_id=str(item["participant_id"]),
        event_id=str(item["event_id"]),
        display_name=str(item["display_name"]),
        status=str(item["status"]),
        joined_at=datetime.fromisoformat(str(item["joined_at"])),
    )


def _is_conditional_failure(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConditionalCheckFailedException",
        "TransactionCanceledException",
    }


class ParticipantRepository(Protocol):
    def add(self, participant: ParticipantResponse, user_id: str, invitation_digest: str | None = None) -> None: ...

    def get_by_user(self, event_id: str, user_id: str) -> ParticipantResponse | None: ...

    def get_user_id_by_participant(self, participant_id: str) -> str | None: ...

    def get_by_participant_id(self, participant_id: str) -> ParticipantResponse | None: ...

    def list_by_event(self, event_id: str) -> list[ParticipantResponse]: ...

    def set_status(self, participant_id: str, status: str) -> ParticipantResponse | None: ...

    def list_by_user(self, user_id: str) -> list[dict[str, object]]: ...


class InMemoryParticipantRepository:
    """Process-local participant records; all records disappear on restart."""

    updates_active_participant_count = False

    def __init__(self) -> None:
        self._participants: dict[str, ParticipantResponse] = {}
        self._user_by_participant: dict[str, str] = {}

    def add(self, participant: ParticipantResponse, user_id: str, invitation_digest: str | None = None) -> None:
        if self.get_by_user(participant.event_id, user_id) is not None:
            raise DuplicateMembershipError("User has already joined this event.")
        self._participants[participant.participant_id] = participant
        self._user_by_participant[participant.participant_id] = user_id

    def get_by_user(self, event_id: str, user_id: str) -> ParticipantResponse | None:
        return next(
            (p for p in self._participants.values()
             if p.event_id == event_id and self._user_by_participant[p.participant_id] == user_id),
            None,
        )

    def get_user_id_by_participant(self, participant_id: str) -> str | None:
        return self._user_by_participant.get(participant_id)

    def get_by_participant_id(self, participant_id: str) -> ParticipantResponse | None:
        return self._participants.get(participant_id)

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

    def list_by_user(self, user_id: str) -> list[dict[str, object]]:
        rows = []
        for participant_id, participant in self._participants.items():
            if self._user_by_participant[participant_id] == user_id:
                rows.append({**participant.model_dump(mode="python"), "user_id": user_id})
        return sorted(rows, key=lambda row: row["joined_at"], reverse=True)


class DynamoDBParticipantRepository:
    """DynamoDB adapter using the existing repository methods.

    Event members live in the event partition for strongly consistent roster
    queries. Companion rows provide strongly consistent event/user uniqueness
    and participant-ID lookup without relying on eventually consistent GSIs.
    """

    updates_active_participant_count = True

    def __init__(self, table) -> None:
        self._table = table
        self._client = table.meta.client
        self._table_name = table.name

    def add(self, participant: ParticipantResponse, user_id: str, invitation_digest: str | None = None) -> None:
        event_pk = f"EVENT#{participant.event_id}"
        participant_pk = f"PARTICIPANT#{participant.participant_id}"
        member = {
            "PK": event_pk,
            "SK": f"MEMBER#{participant.participant_id}",
            "entity_type": "PARTICIPANT",
            "participant_id": participant.participant_id,
            "event_id": participant.event_id,
            "user_id": user_id,
            "display_name": participant.display_name,
            "status": participant.status,
            "joined_at": participant.joined_at.isoformat(),
            "updated_at": participant.joined_at.isoformat(),
        }
        user_guard = {
            "PK": event_pk,
            "SK": f"USER#{user_id}",
            "entity_type": "MEMBERSHIP_GUARD",
            "event_id": participant.event_id,
            "user_id": user_id,
            "participant_id": participant.participant_id,
        }
        id_lookup = {
            "PK": participant_pk,
            "SK": "MEMBERSHIP",
            "entity_type": "PARTICIPANT_LOOKUP",
            "participant_id": participant.participant_id,
            "event_id": participant.event_id,
            "user_id": user_id,
        }
        user_event = {
            "PK": f"USER#{user_id}",
            "SK": f"EVENT#{participant.event_id}",
            "entity_type": "USER_EVENT_MEMBERSHIP",
            "event_id": participant.event_id,
            "participant_id": participant.participant_id,
            "user_id": user_id,
            "display_name": participant.display_name,
            "status": participant.status,
            "joined_at": participant.joined_at.isoformat(),
        }
        membership_transaction = [
            {"Put": {"TableName": self._table_name, "Item": member,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self._table_name, "Item": user_guard,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self._table_name, "Item": id_lookup,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Put": {"TableName": self._table_name, "Item": user_event,
                     "ConditionExpression": "attribute_not_exists(PK)"}},
        ]
        if invitation_digest:
            membership_transaction.append({"ConditionCheck": {
                "TableName": self._table_name,
                "Key": {"PK": f"INVITE#{invitation_digest}", "SK": "META"},
                "ConditionExpression": (
                    "event_id = :event_id AND revoked = :not_revoked "
                    "AND expires_at_epoch > :now"
                ),
                "ExpressionAttributeValues": {
                    ":event_id": participant.event_id,
                    ":not_revoked": False,
                    ":now": Decimal(str(participant.joined_at.timestamp())),
                },
            }})
        membership_transaction.append(
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": event_pk, "SK": "META"},
                "UpdateExpression": (
                    "SET active_participant_count = "
                    "if_not_exists(active_participant_count, :zero) + :one, "
                    "participant_revision = if_not_exists(participant_revision, :zero) + :one, "
                    "updated_at = :joined_at"
                ),
                "ConditionExpression": (
                    "attribute_exists(PK) AND entity_type = :event "
                    "AND #status = :open AND join_deadline_epoch >= :joined_at_epoch"
                ),
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {
                    ":zero": 0, ":one": 1, ":event": "EVENT", ":open": "open",
                    ":joined_at": participant.joined_at.isoformat(),
                    ":joined_at_epoch": Decimal(str(participant.joined_at.timestamp())),
                },
            }}
        )
        try:
            self._client.transact_write_items(
                TransactItems=membership_transaction
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                existing = self._table.get_item(
                    Key={"PK": event_pk, "SK": f"USER#{user_id}"},
                    ConsistentRead=True,
                ).get("Item")
                if existing is not None:
                    raise DuplicateMembershipError(
                        "User has already joined this event."
                    ) from exc
                raise ParticipantRepositoryConflictError(
                    "Event state changed or participant persistence was rejected."
                ) from exc
            raise

    def get_by_user(self, event_id: str, user_id: str) -> ParticipantResponse | None:
        event_pk = f"EVENT#{event_id}"
        guard = self._table.get_item(
            Key={"PK": event_pk, "SK": f"USER#{user_id}"},
            ConsistentRead=True,
        ).get("Item")
        if guard is None:
            return None
        item = self._table.get_item(
            Key={"PK": event_pk, "SK": f"MEMBER#{guard['participant_id']}"},
            ConsistentRead=True,
        ).get("Item")
        return _participant_from_item(item) if item else None

    def get_user_id_by_participant(self, participant_id: str) -> str | None:
        lookup = self._table.get_item(
            Key={"PK": f"PARTICIPANT#{participant_id}", "SK": "MEMBERSHIP"},
            ConsistentRead=True,
        ).get("Item")
        return str(lookup["user_id"]) if lookup and lookup.get("user_id") else None

    def get_by_participant_id(self, participant_id: str) -> ParticipantResponse | None:
        lookup = self._table.get_item(
            Key={"PK": f"PARTICIPANT#{participant_id}", "SK": "MEMBERSHIP"},
            ConsistentRead=True,
        ).get("Item")
        if lookup is None:
            return None
        member = self._table.get_item(
            Key={"PK": f"EVENT#{lookup['event_id']}", "SK": f"MEMBER#{participant_id}"},
            ConsistentRead=True,
        ).get("Item")
        return _participant_from_item(member) if member else None

    def list_by_event(self, event_id: str) -> list[ParticipantResponse]:
        items: list[dict[str, object]] = []
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :member_prefix)",
            "ExpressionAttributeValues": {
                ":pk": f"EVENT#{event_id}",
                ":member_prefix": "MEMBER#",
            },
            "ConsistentRead": True,
        }
        while True:
            page = self._table.query(**request)
            items.extend(page.get("Items", []))
            last_key = page.get("LastEvaluatedKey")
            if last_key is None:
                break
            request["ExclusiveStartKey"] = last_key
        participants = [_participant_from_item(item) for item in items]
        return sorted(participants, key=lambda participant: participant.joined_at)

    def list_by_user(self, user_id: str) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        request = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :event_prefix)",
            "ExpressionAttributeValues": {":pk": f"USER#{user_id}", ":event_prefix": "EVENT#"},
            "ConsistentRead": True,
        }
        while True:
            page = self._table.query(**request)
            rows.extend(page.get("Items", []))
            last_key = page.get("LastEvaluatedKey")
            if last_key is None:
                break
            request["ExclusiveStartKey"] = last_key
        return sorted(rows, key=lambda row: str(row["joined_at"]), reverse=True)

    def set_status(
        self, participant_id: str, status: str
    ) -> ParticipantResponse | None:
        if status not in {"active", "withdrawn"}:
            raise ValueError("Participant status must be active or withdrawn.")
        lookup = self._table.get_item(
            Key={"PK": f"PARTICIPANT#{participant_id}", "SK": "MEMBERSHIP"},
            ConsistentRead=True,
        ).get("Item")
        if lookup is None:
            return None

        event_id = str(lookup["event_id"])
        event_pk = f"EVENT#{event_id}"
        member_key = {"PK": event_pk, "SK": f"MEMBER#{participant_id}"}
        current = self._table.get_item(Key=member_key, ConsistentRead=True).get("Item")
        if current is None:
            return None
        if current["status"] == status:
            return _participant_from_item(current)

        current_status = "active" if status == "withdrawn" else "withdrawn"
        operation = "- :one" if status == "withdrawn" else "+ :one"
        count_condition = "active_participant_count >= :one" if status == "withdrawn" else "attribute_exists(PK)"
        changed_at = datetime.now(timezone.utc).isoformat()
        member_update = "SET #status = :new_status, updated_at = :changed_at"
        if status == "withdrawn":
            member_update += ", withdrawn_at = :changed_at"
        else:
            member_update += " REMOVE withdrawn_at"
        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": member_key,
                            "UpdateExpression": member_update,
                            "ConditionExpression": "#status = :old_status",
                            "ExpressionAttributeNames": {"#status": "status"},
                            "ExpressionAttributeValues": {
                                ":new_status": status,
                                ":old_status": current_status,
                                ":changed_at": changed_at,
                            },
                        }
                    },
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": {"PK": event_pk, "SK": "META"},
                            "UpdateExpression": (
                                "SET active_participant_count = active_participant_count "
                                f"{operation}, participant_revision = "
                                "if_not_exists(participant_revision, :zero) + :one, "
                                "updated_at = :changed_at"
                            ),
                            "ConditionExpression": (
                                f"attribute_exists(PK) AND entity_type = :event AND ({count_condition})"
                            ),
                            "ExpressionAttributeValues": {
                                ":one": 1,
                                ":zero": 0,
                                ":event": "EVENT",
                                ":changed_at": changed_at,
                            },
                        }
                    },
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": {
                                "PK": f"USER#{lookup['user_id']}",
                                "SK": f"EVENT#{event_id}",
                            },
                            "UpdateExpression": "SET #status = :new_status",
                            "ConditionExpression": "participant_id = :participant_id",
                            "ExpressionAttributeNames": {"#status": "status"},
                            "ExpressionAttributeValues": {
                                ":new_status": status,
                                ":participant_id": participant_id,
                            },
                        }
                    },
                ]
            )
        except ClientError as exc:
            if not _is_conditional_failure(exc):
                raise
            refreshed = self._table.get_item(
                Key=member_key, ConsistentRead=True
            ).get("Item")
            if refreshed is not None and refreshed.get("status") == status:
                return _participant_from_item(refreshed)
            raise ParticipantStatusConflictError(
                "Participant status changed before the update completed."
            ) from exc

        updated = dict(current)
        updated["status"] = status
        return _participant_from_item(updated)
