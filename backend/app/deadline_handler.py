"""EventBridge Scheduler target: idempotently record a due deadline milestone."""

from datetime import datetime, timezone
from typing import Any

from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.core.dynamodb import create_dynamodb_resource


def handler(event: dict[str, Any], _context: object) -> dict[str, str]:
    event_id = event.get("event_id")
    kind = event.get("deadline_kind")
    deadline_at = event.get("deadline_at")
    if not isinstance(event_id, str) or kind not in {"join", "wishlist"} or not isinstance(deadline_at, str):
        raise ValueError("Invalid SantaBridge deadline event.")

    settings = get_settings()
    if settings.storage_backend != "dynamodb":
        raise RuntimeError("Deadline handler requires DynamoDB storage.")
    table = create_dynamodb_resource(settings).Table(settings.dynamodb_table_name)
    deadline = datetime.fromisoformat(deadline_at)
    now = datetime.now(timezone.utc)
    if deadline.tzinfo is None or deadline > now:
        raise ValueError("Deadline has not elapsed or has no timezone.")

    current = table.get_item(
        Key={"PK": f"EVENT#{event_id}", "SK": "META"},
        ConsistentRead=True,
    ).get("Item")
    if current is None:
        return {"status": "event_not_found", "event_id": event_id, "deadline_kind": kind}
    field = "join_deadline" if kind == "join" else "wishlist_deadline"
    stored_deadline = datetime.fromisoformat(str(current[field]))
    if stored_deadline.astimezone(timezone.utc) != deadline.astimezone(timezone.utc):
        return {"status": "stale_schedule", "event_id": event_id, "deadline_kind": kind}

    key = {"PK": f"EVENT#{event_id}", "SK": f"DEADLINE#{kind.upper()}"}
    try:
        table.put_item(
            Item={
                **key,
                "entity_type": "EVENT_DEADLINE_MILESTONE",
                "event_id": event_id,
                "deadline_kind": kind,
                "deadline_at": deadline.isoformat(),
                "processed_at": now.isoformat(),
            },
            ConditionExpression="attribute_not_exists(PK)",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return {"status": "already_processed", "event_id": event_id, "deadline_kind": kind}
        raise
    return {"status": "processed", "event_id": event_id, "deadline_kind": kind}
