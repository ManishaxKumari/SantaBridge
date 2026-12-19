"""Idempotently backfill membership and organizer indexes in SantaBridgeCore.

Run from `backend/` with AWS credentials for the target account and region.
The default mode is read-only; pass `--apply` to add only missing index rows.
The script never updates or deletes source event/member rows.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from typing import Any

import boto3
from botocore.exceptions import ClientError


def scan_entities(table, entity_type: str):
    request: dict[str, Any] = {
        "FilterExpression": "entity_type = :entity_type",
        "ExpressionAttributeValues": {":entity_type": entity_type},
        "ProjectionExpression": "PK, SK, entity_type, event_id, organizer_id, user_id, participant_id, display_name, #st, joined_at, created_at",
        "ExpressionAttributeNames": {"#st": "status"},
    }
    while True:
        page = table.scan(**request)
        yield from page.get("Items", [])
        last_key = page.get("LastEvaluatedKey")
        if last_key is None:
            break
        request["ExclusiveStartKey"] = last_key


def _conditional_put(table, item: dict[str, object]) -> bool:
    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
        )
        return True
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def backfill(table, *, apply: bool) -> dict[str, int]:
    counts = {"participant_rows_seen": 0, "event_rows_seen": 0, "missing": 0,
              "created": 0, "already_present": 0, "malformed": 0}
    desired: list[dict[str, object]] = []

    for member in scan_entities(table, "PARTICIPANT"):
        counts["participant_rows_seen"] += 1
        required = ("user_id", "event_id", "participant_id", "display_name", "status", "joined_at")
        if any(field not in member for field in required):
            counts["malformed"] += 1
            continue
        user_id = str(member["user_id"])
        event_id = str(member["event_id"])
        desired.append({
            "PK": f"USER#{user_id}", "SK": f"EVENT#{event_id}",
            "entity_type": "USER_EVENT_MEMBERSHIP", "event_id": event_id,
            "participant_id": str(member["participant_id"]), "user_id": user_id,
            "display_name": str(member["display_name"]), "status": str(member["status"]),
            "joined_at": str(member["joined_at"]),
        })

    for event in scan_entities(table, "EVENT"):
        counts["event_rows_seen"] += 1
        if "event_id" not in event or "organizer_id" not in event:
            counts["malformed"] += 1
            continue
        organizer_id = str(event["organizer_id"])
        event_id = str(event["event_id"])
        desired.append({
            "PK": f"USER#{organizer_id}", "SK": f"OWNED#{event_id}",
            "entity_type": "USER_OWNED_EVENT", "user_id": organizer_id,
            "event_id": event_id, "created_at": str(event.get("created_at", "")),
        })

    for item in desired:
        existing = table.get_item(
            Key={"PK": item["PK"], "SK": item["SK"]}, ConsistentRead=True
        ).get("Item")
        if existing is not None:
            counts["already_present"] += 1
            continue
        counts["missing"] += 1
        if apply and _conditional_put(table, item):
            counts["created"] += 1
        elif apply:
            counts["already_present"] += 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write missing index rows (default: dry run)")
    args = parser.parse_args()
    region = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-south-1"))
    table_name = os.getenv("DYNAMODB_TABLE_NAME", "SantaBridgeCore")
    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    description = table.meta.client.describe_table(TableName=table_name)["Table"]
    if description["TableStatus"] != "ACTIVE":
        raise SystemExit(f"Refusing to backfill: {table_name} is not ACTIVE.")
    result = backfill(table, apply=args.apply)
    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"{mode}: table={table_name}, region={region}, ran_at={datetime.now(timezone.utc).isoformat()}")
    for key, value in result.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
