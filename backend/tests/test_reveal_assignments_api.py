from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_current_user_id,
    get_draw_repository,
    get_event_repository,
    get_participant_repository,
    get_settings_repository,
)
from app.main import app
from app.repositories.draw_repository import InMemoryDrawRepository, StoredDraw
from app.repositories.event_repository import InMemoryEventRepository
from app.repositories.participant_repository import InMemoryParticipantRepository
from app.repositories.settings_repository import InMemorySettingsRepository


@pytest.fixture
def stores():
    values = {
        "events": InMemoryEventRepository(),
        "participants": InMemoryParticipantRepository(),
        "settings": InMemorySettingsRepository(),
        "draws": InMemoryDrawRepository(),
    }
    app.dependency_overrides[get_event_repository] = lambda: values["events"]
    app.dependency_overrides[get_participant_repository] = lambda: values["participants"]
    app.dependency_overrides[get_settings_repository] = lambda: values["settings"]
    app.dependency_overrides[get_draw_repository] = lambda: values["draws"]
    with TestClient(app) as client:
        yield client, values
    app.dependency_overrides.clear()


def create_event(client):
    now = datetime.now(timezone.utc)
    response = client.post(
        "/api/v1/events",
        json={
            "name": "Reveal test event",
            "budget": {"amount": "30.00", "currency": "INR"},
            "join_deadline": (now + timedelta(days=1)).isoformat(),
            "wishlist_deadline": (now + timedelta(days=2)).isoformat(),
        },
    )
    assert response.status_code == 201
    return response.json()["event_id"]


def join(client, event_id, user_id):
    response = client.post(
        f"/api/v1/events/{event_id}/join",
        json={"user_id": user_id, "display_name": user_id.title()},
    )
    assert response.status_code == 201
    return response.json()["participant_id"]


def setup_draw(client):
    event_id = create_event(client)
    first = join(client, event_id, "first")
    second = join(client, event_id, "second")
    created = client.post(
        f"/api/v1/events/{event_id}/draws",
        json={"expected_draw_version": 0},
    )
    assert created.status_code == 201
    return event_id, first, second


def reveal(client, event_id, version=1):
    return client.post(
        f"/api/v1/events/{event_id}/draws/{version}/reveal",
        json={"expected_draw_version": version},
    )


def test_successful_reveal_marks_current_draw_revealed(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)

    response = reveal(client, event_id)

    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id,
        "draw_version": 1,
        "status": "revealed",
    }
    assert values["events"].get(event_id).status == "revealed"


def test_unauthorized_user_cannot_reveal_draw(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)
    app.dependency_overrides[get_current_user_id] = lambda: "not-the-organizer"

    response = reveal(client, event_id)

    assert response.status_code == 403
    assert values["events"].get(event_id).status == "drawn"


def test_reveal_before_draw_completion_is_rejected(stores):
    client, values = stores
    event_id = create_event(client)
    join(client, event_id, "first")
    join(client, event_id, "second")

    response = reveal(client, event_id)

    assert response.status_code == 409
    assert values["events"].get(event_id).status == "open"


def test_missing_or_incomplete_draw_cannot_be_revealed(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)
    values["draws"].delete(event_id, 1)

    response = reveal(client, event_id)

    assert response.status_code == 409
    assert values["events"].get(event_id).status == "drawn"


def test_corrupted_incomplete_assignment_cannot_be_revealed(stores):
    client, values = stores
    event_id, first, second = setup_draw(client)
    stored = values["draws"].get(event_id, 1)
    values["draws"].delete(event_id, 1)
    values["draws"].save(
        StoredDraw(
            event_id=event_id,
            draw_version=1,
            participant_ids=stored.participant_ids,
            forbidden_pairs=stored.forbidden_pairs,
            assignment={first: second},
            generated_at=stored.generated_at,
        )
    )

    response = reveal(client, event_id)

    assert response.status_code == 409
    assert values["events"].get(event_id).status == "drawn"


def test_repeated_reveal_is_idempotent(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)

    first = reveal(client, event_id)
    repeated = reveal(client, event_id)

    assert first.status_code == repeated.status_code == 200
    assert repeated.json() == first.json()
    assert values["events"].get(event_id).draw_version == 1


def test_superseded_draw_version_cannot_be_revealed(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)
    event = values["events"].get(event_id)
    values["events"].add(event.model_copy(update={"draw_version": 2}))

    response = reveal(client, event_id, version=1)

    assert response.status_code == 409
    assert values["events"].get(event_id).status == "drawn"


def test_participant_can_retrieve_only_their_own_assignment(stores):
    client, values = stores
    event_id, first, second = setup_draw(client)
    assert reveal(client, event_id).status_code == 200
    draw = values["draws"].get(event_id, 1)

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "first"},
    )

    assert response.status_code == 200
    assert response.json()["recipient"]["participant_id"] == draw.assignment[first]
    assert response.json()["recipient"]["participant_id"] == second
    assert set(response.json()) == {"event_id", "draw_version", "recipient"}


def test_assignment_retrieval_before_reveal_is_rejected(stores):
    client, _ = stores
    event_id, _, _ = setup_draw(client)

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "first"},
    )

    assert response.status_code == 409


def test_withdrawn_participant_cannot_retrieve_assignment(stores):
    client, values = stores
    event_id, first, _ = setup_draw(client)
    assert reveal(client, event_id).status_code == 200
    values["participants"].set_status(first, "withdrawn")

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "first"},
    )

    assert response.status_code == 403


def test_outdated_draw_is_not_returned_as_current_assignment(stores):
    client, values = stores
    event_id, _, _ = setup_draw(client)
    assert reveal(client, event_id).status_code == 200
    event = values["events"].get(event_id)
    values["events"].add(event.model_copy(update={"draw_version": 2}))

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "first"},
    )

    assert response.status_code == 409


def test_participant_cannot_select_another_participant_assignment(stores):
    client, values = stores
    event_id, first, second = setup_draw(client)
    assert reveal(client, event_id).status_code == 200
    assignment = values["draws"].get(event_id, 1).assignment

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "first", "participant_id": second},
    )

    assert response.status_code == 200
    assert response.json()["recipient"]["participant_id"] == assignment[first]
    assert response.json()["recipient"]["participant_id"] != assignment[second]
    assert "assignment" not in response.json()


def test_unknown_user_cannot_retrieve_an_assignment(stores):
    client, _ = stores
    event_id, _, _ = setup_draw(client)
    assert reveal(client, event_id).status_code == 200

    response = client.get(
        f"/api/v1/events/{event_id}/assignments/me",
        params={"user_id": "not-a-participant"},
    )

    assert response.status_code == 403
