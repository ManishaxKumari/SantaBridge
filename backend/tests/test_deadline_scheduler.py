from datetime import datetime, timedelta, timezone

from app.schemas.events import EventResponse
from app.services.deadline_scheduler import DeadlineScheduler


class FakeSchedulerClient:
    def __init__(self):
        self.schedules = []

    def create_schedule(self, **kwargs):
        self.schedules.append(kwargs)


def test_schedules_each_future_deadline_with_stable_idempotency_token():
    now = datetime.now(timezone.utc)
    event = EventResponse(
        event_id="evt_scheduler_test",
        name="Test event",
        organizer_id="user-1",
        budget={"amount": "1000", "currency": "INR"},
        join_deadline=now + timedelta(hours=1),
        wishlist_deadline=now + timedelta(hours=2),
        created_at=now,
    )
    client = FakeSchedulerClient()
    DeadlineScheduler(client, "arn:deadline", "arn:role").schedule_event(event)
    assert [item["Name"] for item in client.schedules] == [
        "santabridge-evt_scheduler_test-join",
        "santabridge-evt_scheduler_test-wishlist",
    ]
    assert client.schedules[0]["Target"]["RoleArn"] == "arn:role"
    assert client.schedules[0]["ScheduleExpressionTimezone"] == "UTC"
    assert client.schedules[0]["ActionAfterCompletion"] == "DELETE"
    retry_client = FakeSchedulerClient()
    DeadlineScheduler(retry_client, "arn:deadline", "arn:role").schedule_event(event)
    assert retry_client.schedules[0]["ClientToken"] == client.schedules[0]["ClientToken"]


def test_skips_deadlines_that_have_already_passed():
    now = datetime.now(timezone.utc)
    event = EventResponse(
        event_id="evt_scheduler_past",
        name="Past event",
        organizer_id="user-1",
        budget={"amount": "1000", "currency": "INR"},
        join_deadline=now - timedelta(minutes=1),
        wishlist_deadline=now - timedelta(seconds=1),
        created_at=now,
    )
    client = FakeSchedulerClient()
    DeadlineScheduler(client, "arn:deadline", "arn:role").schedule_event(event)
    assert client.schedules == []

