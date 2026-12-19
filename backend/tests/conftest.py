"""Compatibility identity adapter for existing business/API tests.

Authentication tests deliberately remove this override and exercise the real
Bearer-token dependency. This fixture only preserves the pre-auth test setup.
"""

import pytest
from fastapi import Request

from app.api.dependencies import get_current_user_id
from app.main import app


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
    yield
    app.dependency_overrides.clear()
