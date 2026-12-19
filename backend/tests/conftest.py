"""Compatibility identity adapter for existing business/API tests.

Authentication tests deliberately remove this override and exercise the real
Bearer-token dependency. This fixture only preserves the pre-auth test setup.
"""

import pytest
from fastapi import Request

from app.api.dependencies import get_current_user_id, get_rate_limit_repository
from app.main import app
from app.repositories.rate_limit_repository import InMemoryRateLimitRepository


def create_test_invitation(client, event_id: str, organizer_id: str = "local-organizer") -> str:
    response = client.post(
        f"/api/v1/events/{event_id}/invitations",
        params={"user_id": organizer_id},
        json={"expires_in_hours": 24},
    )
    assert response.status_code == 201, response.text
    return response.json()["code"]


def join_with_test_invitation(
    client, event_id: str, user_id: str, display_name: str
):
    code = create_test_invitation(client, event_id)
    return client.post(
        f"/api/v1/events/{event_id}/join",
        params={"user_id": user_id},
        json={"code": code, "display_name": display_name},
    )


@pytest.fixture(autouse=True)
def legacy_test_identity():
    async def identity_from_test_request(request: Request) -> str:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if isinstance(body, dict) and isinstance(body.get("user_id"), str):
            return body["user_id"]
        query_user_id = request.query_params.get("user_id")
        return query_user_id or "local-organizer"

    app.dependency_overrides[get_current_user_id] = identity_from_test_request
    app.dependency_overrides[get_rate_limit_repository] = lambda: InMemoryRateLimitRepository()
    yield
    app.dependency_overrides.clear()
