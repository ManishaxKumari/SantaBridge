"""Schedule idempotent event deadline milestones with EventBridge Scheduler."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from app.schemas.events import EventResponse


class DeadlineScheduler:
    """Create one-time UTC schedules for an event's existing deadlines.

    Deadline rules remain enforced synchronously by the API. The scheduled
    handler records a durable milestone for observability/future workflows; it
    does not close an event or generate a draw.
    """

    def __init__(self, client, target_arn: str, role_arn: str) -> None:
        self._client = client
        self._target_arn = target_arn
        self._role_arn = role_arn

    def schedule_event(self, event: EventResponse) -> None:
        now = datetime.now(timezone.utc)
        for kind, deadline in (
            ("join", event.join_deadline),
            ("wishlist", event.wishlist_deadline),
        ):
            if deadline <= now:
                continue
            name = f"santabridge-{event.event_id}-{kind}"[:64]
            token = hashlib.sha256(name.encode("utf-8")).hexdigest()[:64]
            # Scheduler has minute-level precision. The small grace also makes
            # sure EventService can persist the event before the callback.
            scheduled_at = deadline.astimezone(timezone.utc) + timedelta(minutes=1)
            self._client.create_schedule(
                Name=name,
                ClientToken=token,
                GroupName="default",
                Description=f"SantaBridge {kind} deadline milestone for {event.event_id}",
                ScheduleExpression=f"at({scheduled_at.strftime('%Y-%m-%dT%H:%M:%S')})",
                ScheduleExpressionTimezone="UTC",
                FlexibleTimeWindow={"Mode": "OFF"},
                ActionAfterCompletion="DELETE",
                Target={
                    "Arn": self._target_arn,
                    "RoleArn": self._role_arn,
                    "Input": json.dumps({
                        "event_id": event.event_id,
                        "deadline_kind": kind,
                        "deadline_at": deadline.astimezone(timezone.utc).isoformat(),
                    }),
                },
            )
