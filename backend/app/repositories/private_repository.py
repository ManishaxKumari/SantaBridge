"""Private user data repository for profiles, addresses, and event consent."""

from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Protocol
from uuid import uuid4

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError


class PrivateRepositoryConflictError(RuntimeError):
    """A private record was missing, stale, or changed concurrently."""


class PrivateRepositoryNotFoundError(LookupError):
    """An address is not owned by the authenticated user."""


class AddressInUseError(PrivateRepositoryConflictError):
    """An address is currently selected by an active event consent."""


class PrivateRepository(Protocol):
    def get_profile(self, subject: str) -> dict[str, object] | None: ...
    def save_profile(self, subject: str, full_name: str, mobile_number: str) -> dict[str, object]: ...
    def create_address(self, subject: str, fields: dict[str, object]) -> dict[str, object]: ...
    def list_addresses(self, subject: str) -> list[dict[str, object]]: ...
    def get_address(self, subject: str, address_id: str) -> dict[str, object] | None: ...
    def update_address(
        self, subject: str, address_id: str, expected_version: int,
        fields: dict[str, object],
    ) -> dict[str, object]: ...
    def delete_address(self, subject: str, address_id: str) -> bool: ...
    def get_privacy(self, subject: str, event_id: str) -> dict[str, object] | None: ...
    def save_privacy(
        self, subject: str, event_id: str, expected_revision: int,
        share_phone: bool, share_address: bool, address_id: str | None,
        address_version: int | None,
    ) -> dict[str, object]: ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _privacy_sk(event_id: str) -> str:
    return f"EVENT#{event_id}#PRIVACY"


class InMemoryPrivateRepository:
    """Process-local private records for tests and lightweight development."""

    def __init__(self) -> None:
        self._profiles: dict[str, dict[str, object]] = {}
        self._addresses: dict[tuple[str, str], dict[str, object]] = {}
        self._privacy: dict[tuple[str, str], dict[str, object]] = {}
        self._lock = RLock()

    def get_profile(self, subject: str) -> dict[str, object] | None:
        with self._lock:
            profile = self._profiles.get(subject)
            return deepcopy(profile) if profile else None

    def save_profile(self, subject: str, full_name: str, mobile_number: str) -> dict[str, object]:
        with self._lock:
            now = _now()
            old = self._profiles.get(subject)
            profile = {
                "full_name": full_name,
                "mobile_number": mobile_number,
                "onboarding_complete": True,
                "created_at": old["created_at"] if old else now,
                "updated_at": now,
                "address_revision": int(old.get("address_revision", 0)) if old else 0,
            }
            self._profiles[subject] = profile
            return deepcopy(profile)

    def create_address(self, subject: str, fields: dict[str, object]) -> dict[str, object]:
        with self._lock:
            self._require_profile(subject)
            address_id = f"addr_{uuid4().hex}"
            now = _now()
            if fields["is_default"]:
                self._clear_default(subject)
            result = {
                **deepcopy(fields), "address_id": address_id, "version": 1,
                "created_at": now, "updated_at": now,
            }
            self._addresses[(subject, address_id)] = result
            return deepcopy(result)

    def list_addresses(self, subject: str) -> list[dict[str, object]]:
        with self._lock:
            return sorted(
                (deepcopy(row) for (owner, _), row in self._addresses.items() if owner == subject),
                key=lambda row: (not bool(row["is_default"]), str(row["label"]).casefold()),
            )

    def get_address(self, subject: str, address_id: str) -> dict[str, object] | None:
        with self._lock:
            item = self._addresses.get((subject, address_id))
            return deepcopy(item) if item else None

    def update_address(
        self, subject: str, address_id: str, expected_version: int,
        fields: dict[str, object],
    ) -> dict[str, object]:
        with self._lock:
            current = self._addresses.get((subject, address_id))
            if current is None:
                raise PrivateRepositoryNotFoundError("Address not found.")
            if int(current["version"]) != expected_version:
                raise PrivateRepositoryConflictError("Address version is stale.")
            if fields["is_default"]:
                self._clear_default(subject)
            updated = {
                **deepcopy(fields), "address_id": address_id,
                "version": expected_version + 1,
                "created_at": current["created_at"], "updated_at": _now(),
            }
            self._addresses[(subject, address_id)] = updated
            # Existing consent pins a version. Address edits therefore require
            # the owner to reselect/reconfirm it before a giver can read it.
            return deepcopy(updated)

    def delete_address(self, subject: str, address_id: str) -> bool:
        with self._lock:
            if (subject, address_id) not in self._addresses:
                return False
            if any(
                owner == subject and row["share_address"] and row["selected_address_id"] == address_id
                for (owner, _), row in self._privacy.items()
            ):
                raise AddressInUseError("Revoke event address sharing before deleting this address.")
            del self._addresses[(subject, address_id)]
            return True

    def get_privacy(self, subject: str, event_id: str) -> dict[str, object] | None:
        with self._lock:
            row = self._privacy.get((subject, event_id))
            return deepcopy(row) if row else None

    def save_privacy(
        self, subject: str, event_id: str, expected_revision: int,
        share_phone: bool, share_address: bool, address_id: str | None,
        address_version: int | None,
    ) -> dict[str, object]:
        with self._lock:
            self._require_profile(subject)
            key = (subject, event_id)
            old = self._privacy.get(key)
            current_revision = int(old["revision"]) if old else 0
            if current_revision != expected_revision:
                raise PrivateRepositoryConflictError("Privacy settings changed; reload and try again.")
            if share_address:
                address = self._addresses.get((subject, str(address_id)))
                if address is None or int(address["version"]) != address_version:
                    raise PrivateRepositoryConflictError("Selected address changed; select it again.")
            result = {
                "event_id": event_id,
                "share_phone": share_phone,
                "share_address": share_address,
                "selected_address_id": address_id if share_address else None,
                "consent_address_version": address_version if share_address else None,
                "revision": current_revision + 1,
                "changed_at": _now(),
            }
            self._privacy[key] = result
            return deepcopy(result)

    def _require_profile(self, subject: str) -> dict[str, object]:
        profile = self._profiles.get(subject)
        if profile is None:
            raise PrivateRepositoryConflictError("Complete profile onboarding first.")
        return profile

    def _clear_default(self, subject: str, except_id: str | None = None) -> None:
        for key, row in self._addresses.items():
            if key[0] == subject and key[1] != except_id and row["is_default"]:
                row["is_default"] = False


class DynamoDBPrivateRepository:
    """Private-table adapter; sensitive authorization reads can use a two-table snapshot."""

    def __init__(self, private_table, core_table) -> None:
        self._table = private_table
        self._client = private_table.meta.client
        self._table_name = private_table.name
        self._core_table_name = core_table.name
        self._serializer = TypeSerializer()
        self._deserializer = TypeDeserializer()

    @staticmethod
    def _pk(subject: str) -> str:
        return f"USER#{subject}"

    @staticmethod
    def _address_sk(address_id: str) -> str:
        return f"ADDRESS#{address_id}"

    def get_profile(self, subject: str) -> dict[str, object] | None:
        return self._get(self._pk(subject), "PROFILE")

    def save_profile(self, subject: str, full_name: str, mobile_number: str) -> dict[str, object]:
        now = _now()
        try:
            self._table.update_item(
                Key={"PK": self._pk(subject), "SK": "PROFILE"},
                UpdateExpression=(
                    "SET entity_type = :type, full_name = :name, mobile_number = :mobile, "
                    "onboarding_complete = :complete, updated_at = :now, "
                    "created_at = if_not_exists(created_at, :now), "
                    "address_revision = if_not_exists(address_revision, :zero)"
                ),
                ExpressionAttributeValues={
                    ":type": "PROFILE", ":name": full_name, ":mobile": mobile_number,
                    ":complete": True, ":now": now, ":zero": 0,
                },
            )
        except ClientError as exc:
            raise PrivateRepositoryConflictError("Profile could not be saved.") from exc
        return self.get_profile(subject) or {}

    def create_address(self, subject: str, fields: dict[str, object]) -> dict[str, object]:
        profile = self.get_profile(subject)
        if profile is None:
            raise PrivateRepositoryConflictError("Complete profile onboarding first.")
        address_id = f"addr_{uuid4().hex}"
        now = _now()
        version = int(profile.get("address_revision", 0)) + 1
        address = {
            "PK": self._pk(subject), "SK": self._address_sk(address_id),
            "entity_type": "ADDRESS", "address_id": address_id,
            **deepcopy(fields), "version": 1, "created_at": now, "updated_at": now,
        }
        actions = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": "PROFILE"},
                "UpdateExpression": "SET address_revision = :next",
                "ConditionExpression": "address_revision = :old",
                "ExpressionAttributeValues": {":next": version, ":old": int(profile.get("address_revision", 0))},
            }},
            {"Put": {
                "TableName": self._table_name, "Item": address,
                "ConditionExpression": "attribute_not_exists(PK)",
            }},
        ]
        self._update_default_action(subject, fields, actions)
        self._transact(actions)
        return self._public_address(address)

    def list_addresses(self, subject: str) -> list[dict[str, object]]:
        response = self._table.query(
            KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
            ExpressionAttributeValues={":pk": self._pk(subject), ":prefix": "ADDRESS#"},
            ConsistentRead=True,
        )
        items = response.get("Items", [])
        return sorted(
            (self._public_address(row) for row in items),
            key=lambda row: (not bool(row["is_default"]), str(row["label"]).casefold()),
        )

    def get_address(self, subject: str, address_id: str) -> dict[str, object] | None:
        row = self._get(self._pk(subject), self._address_sk(address_id))
        return self._public_address(row) if row and row.get("entity_type") == "ADDRESS" else None

    def update_address(
        self, subject: str, address_id: str, expected_version: int,
        fields: dict[str, object],
    ) -> dict[str, object]:
        current = self.get_address(subject, address_id)
        if current is None:
            raise PrivateRepositoryNotFoundError("Address not found.")
        if int(current["version"]) != expected_version:
            raise PrivateRepositoryConflictError("Address version is stale.")
        profile = self.get_profile(subject)
        if profile is None:
            raise PrivateRepositoryConflictError("Profile not found.")
        next_revision = int(profile.get("address_revision", 0)) + 1
        values = {
            ":name": fields["recipient_name"], ":label": fields["label"],
            ":lines": fields["address_lines"], ":city": fields["city"],
            ":state": fields["state"], ":postal": fields["postal_code"],
            ":country": fields["country_code"], ":default": fields["is_default"],
            ":version": expected_version + 1, ":now": _now(), ":old": expected_version,
        }
        actions = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": "PROFILE"},
                "UpdateExpression": "SET address_revision = :next",
                "ConditionExpression": "address_revision = :old",
                "ExpressionAttributeValues": {
                    ":next": next_revision, ":old": int(profile.get("address_revision", 0)),
                },
            }},
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": self._address_sk(address_id)},
                "UpdateExpression": (
                    "SET #label = :label, recipient_name = :name, address_lines = :lines, "
                    "city = :city, #state = :state, postal_code = :postal, "
                    "country_code = :country, is_default = :default, version = :version, updated_at = :now"
                ),
                "ConditionExpression": "entity_type = :type AND version = :old",
                "ExpressionAttributeNames": {"#label": "label", "#state": "state"},
                "ExpressionAttributeValues": {**values, ":type": "ADDRESS"},
            }},
        ]
        self._update_default_action(subject, fields, actions, except_id=address_id)
        self._transact(actions)
        return self.get_address(subject, address_id) or {}

    def delete_address(self, subject: str, address_id: str) -> bool:
        address = self.get_address(subject, address_id)
        if address is None:
            return False
        for consent in self._list_privacy(subject):
            if consent.get("share_address") and consent.get("selected_address_id") == address_id:
                raise AddressInUseError("Revoke event address sharing before deleting this address.")
        profile = self.get_profile(subject)
        if profile is None:
            return False
        next_revision = int(profile.get("address_revision", 0)) + 1
        self._transact([
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": "PROFILE"},
                "UpdateExpression": "SET address_revision = :next",
                "ConditionExpression": "address_revision = :old",
                "ExpressionAttributeValues": {
                    ":next": next_revision, ":old": int(profile.get("address_revision", 0)),
                },
            }},
            {"Delete": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": self._address_sk(address_id)},
                "ConditionExpression": "entity_type = :type AND version = :version",
                "ExpressionAttributeValues": {":type": "ADDRESS", ":version": int(address["version"])},
            }},
        ])
        return True

    def get_privacy(self, subject: str, event_id: str) -> dict[str, object] | None:
        return self._get(self._pk(subject), _privacy_sk(event_id))

    def save_privacy(
        self, subject: str, event_id: str, expected_revision: int,
        share_phone: bool, share_address: bool, address_id: str | None,
        address_version: int | None,
    ) -> dict[str, object]:
        profile = self.get_profile(subject)
        if profile is None:
            raise PrivateRepositoryConflictError("Complete profile onboarding first.")
        old = self.get_privacy(subject, event_id)
        current_revision = int(old["revision"]) if old else 0
        if current_revision != expected_revision:
            raise PrivateRepositoryConflictError("Privacy settings changed; reload and try again.")
        now = _now()
        item = {
            "PK": self._pk(subject), "SK": _privacy_sk(event_id),
            "entity_type": "EVENT_PRIVACY", "event_id": event_id,
            "share_phone": share_phone, "share_address": share_address,
            "selected_address_id": address_id if share_address else None,
            "consent_address_version": address_version if share_address else None,
            "revision": current_revision + 1, "changed_at": now,
        }
        condition = "attribute_not_exists(PK)" if old is None else "revision = :expected"
        put_values = {":expected": expected_revision} if old is not None else None
        next_address_revision = int(profile.get("address_revision", 0)) + 1
        actions = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": "PROFILE"},
                "UpdateExpression": "SET address_revision = :next",
                "ConditionExpression": "address_revision = :old",
                "ExpressionAttributeValues": {
                    ":next": next_address_revision,
                    ":old": int(profile.get("address_revision", 0)),
                },
            }},
            {"Put": {
                "TableName": self._table_name, "Item": item,
                "ConditionExpression": condition,
                **({"ExpressionAttributeValues": put_values} if put_values is not None else {}),
            }},
        ]
        if share_address and address_id:
            actions.append({"ConditionCheck": {
                "TableName": self._table_name,
                "Key": {"PK": self._pk(subject), "SK": self._address_sk(address_id)},
                "ConditionExpression": "entity_type = :type AND version = :version",
                "ExpressionAttributeValues": {":type": "ADDRESS", ":version": address_version},
            }})
        self._transact(actions)
        return item

    def get_authorized_delivery_address(
        self, event_id: str, draw_version: int, giver_id: str,
        recipient_id: str, recipient_subject: str, address_id: str,
        address_version: int,
    ) -> dict[str, object] | None:
        """Read Core authorization state and Private consent/address atomically."""
        event_pk = f"EVENT#{event_id}"
        giver_key = {"PK": event_pk, "SK": f"MEMBER#{giver_id}"}
        recipient_key = {"PK": event_pk, "SK": f"MEMBER#{recipient_id}"}
        lookup_key = {"PK": f"PARTICIPANT#{recipient_id}", "SK": "MEMBERSHIP"}
        draw_sk = f"DRAW#{draw_version:010d}"
        assignment_sk = f"{draw_sk}#GIVER#{giver_id}"
        keys = [
            (self._core_table_name, {"PK": event_pk, "SK": "META"}),
            (self._core_table_name, giver_key),
            (self._core_table_name, recipient_key),
            (self._core_table_name, lookup_key),
            (self._core_table_name, {"PK": event_pk, "SK": draw_sk}),
            (self._core_table_name, {"PK": event_pk, "SK": assignment_sk}),
            (self._table_name, {"PK": self._pk(recipient_subject), "SK": "PROFILE"}),
            (self._table_name, {"PK": self._pk(recipient_subject), "SK": _privacy_sk(event_id)}),
            (self._table_name, {"PK": self._pk(recipient_subject), "SK": self._address_sk(address_id)}),
        ]
        response = self._client.transact_get_items(TransactItems=[
            {
                "Get": {
                    "TableName": table_name,
                    # This client comes from a boto3 Resource, so its DynamoDB
                    # transformation hooks serialize native key values for us.
                    "Key": key,
                }
            }
            for table_name, key in keys
        ])
        rows = [self._deserialize(item.get("Item")) for item in response.get("Responses", [])]
        event, giver, recipient, lookup, draw, assignment, profile, consent, address = rows
        if not all((event, giver, recipient, lookup, draw, assignment, profile, consent, address)):
            return None
        if (
            event.get("status") != "revealed"
            or int(event.get("draw_version", -1)) != draw_version
            or giver.get("status") != "active"
            or recipient.get("status") != "active"
            or lookup.get("user_id") != recipient_subject
            or draw.get("state") != "revealed"
            or draw.get("superseded_by_version") is not None
            or assignment.get("recipient_id") != recipient_id
            or not consent.get("share_address")
            or consent.get("selected_address_id") != address_id
            or int(consent.get("consent_address_version", -1)) != address_version
            or int(address.get("version", -1)) != address_version
            or address.get("entity_type") != "ADDRESS"
        ):
            return None
        return self._public_address(address)

    def _list_privacy(self, subject: str) -> list[dict[str, object]]:
        response = self._table.query(
            KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
            ExpressionAttributeValues={":pk": self._pk(subject), ":prefix": "EVENT#"},
            ConsistentRead=True,
        )
        return response.get("Items", [])

    def _update_default_action(
        self, subject: str, fields: dict[str, object], actions: list[dict],
        except_id: str | None = None,
    ) -> None:
        if not fields.get("is_default"):
            return
        for row in self.list_addresses(subject):
            if row["is_default"] and row["address_id"] != except_id:
                actions.append({"Update": {
                    "TableName": self._table_name,
                    "Key": {"PK": self._pk(subject), "SK": self._address_sk(str(row["address_id"]))},
                    "UpdateExpression": "SET is_default = :false, version = version + :one, updated_at = :now",
                    "ConditionExpression": "version = :version AND is_default = :true",
                    "ExpressionAttributeValues": {
                        ":false": False, ":true": True, ":one": 1,
                        ":now": _now(), ":version": int(row["version"]),
                    },
                }})

    def _get(self, pk: str, sk: str) -> dict[str, object] | None:
        return self._table.get_item(
            Key={"PK": pk, "SK": sk}, ConsistentRead=True
        ).get("Item")

    def _transact(self, actions: list[dict]) -> None:
        try:
            self._client.transact_write_items(TransactItems=actions)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in {"ConditionalCheckFailedException", "TransactionCanceledException"}:
                raise PrivateRepositoryConflictError(
                    "Private data changed concurrently; reload and retry."
                ) from exc
            raise

    def _serialize(self, row: dict[str, object]) -> dict[str, object]:
        return {key: self._serializer.serialize(value) for key, value in row.items()}

    def _deserialize(self, row: dict[str, object] | None) -> dict[str, object] | None:
        if row is None:
            return None
        # Resource clients return native Python values after applying their
        # response transformation; raw low-level clients return AttributeValue
        # maps. Accept both so the repository works with either adapter.
        dynamo_types = {"S", "N", "B", "BOOL", "NULL", "M", "L", "SS", "NS", "BS"}
        return {
            key: self._deserializer.deserialize(value)
            if isinstance(value, dict) and len(value) == 1 and next(iter(value)) in dynamo_types
            else value
            for key, value in row.items()
        }

    @staticmethod
    def _public_address(row: dict[str, object]) -> dict[str, object]:
        return {
            key: row[key] for key in (
                "address_id", "label", "recipient_name", "address_lines", "city",
                "state", "postal_code", "country_code", "is_default", "version",
                "created_at", "updated_at",
            )
        }
