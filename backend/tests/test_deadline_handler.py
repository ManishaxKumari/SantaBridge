from datetime import datetime, timedelta, timezone

from botocore.exceptions import ClientError

from app import deadline_handler


class FakeTable:
    def __init__(self, deadline: str, marker_exists: bool = False):
        self.deadline = deadline
        self.marker_exists = marker_exists
        self.puts = 0

    def get_item(self, **kwargs):
        if kwargs["Key"]["SK"] == "META":
            return {"Item": {"join_deadline": self.deadline, "wishlist_deadline": self.deadline}}
        return {}

    def put_item(self, **kwargs):
        self.puts += 1
        if self.marker_exists:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.marker_exists = True


class FakeResource:
    def __init__(self, table):
        self.table = table

    def Table(self, _name):
        return self.table


def _run(monkeypatch, table, payload):
    settings = type("Settings", (), {"storage_backend": "dynamodb", "dynamodb_table_name": "SantaBridgeCore"})()
    monkeypatch.setattr(deadline_handler, "get_settings", lambda: settings)
    monkeypatch.setattr(deadline_handler, "create_dynamodb_resource", lambda _settings: FakeResource(table))
    return deadline_handler.handler(payload, None)


def test_deadline_handler_records_milestone_and_is_idempotent(monkeypatch):
    deadline = (datetime.now(timezone.utc) - timedelta(seconds=3)).isoformat()
    table = FakeTable(deadline)
    payload = {"event_id": "evt_demo", "deadline_kind": "join", "deadline_at": deadline}
    assert _run(monkeypatch, table, payload)["status"] == "processed"
    assert _run(monkeypatch, table, payload)["status"] == "already_processed"
    assert table.puts == 2


def test_deadline_handler_does_not_write_for_changed_deadline(monkeypatch):
    deadline = (datetime.now(timezone.utc) - timedelta(seconds=3)).isoformat()
    other = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    table = FakeTable(other)
    result = _run(monkeypatch, table, {"event_id": "evt_demo", "deadline_kind": "join", "deadline_at": deadline})
    assert result["status"] == "stale_schedule"
    assert table.puts == 0

