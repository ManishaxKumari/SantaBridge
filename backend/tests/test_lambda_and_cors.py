"""The Lambda entry point serves the app, and CORS admits only configured origins."""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _http_api_event(method: str, path: str, headers: dict[str, str] | None = None) -> dict:
    """Minimal API Gateway HTTP API (payload v2.0) event."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "example.execute-api.ap-south-1.amazonaws.com", **(headers or {})},
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "example",
            "domainName": "example.execute-api.ap-south-1.amazonaws.com",
            "domainPrefix": "example",
            "http": {"method": method, "path": path, "protocol": "HTTP/1.1", "sourceIp": "203.0.113.1", "userAgent": "test"},
            "requestId": "req",
            "routeKey": "$default",
            "stage": "$default",
            "time": "19/Dec/2026:00:00:00 +0000",
            "timeEpoch": 0,
        },
        "isBase64Encoded": False,
    }


def _run(code: str, env: dict[str, str]) -> dict:
    """Run in a fresh interpreter so settings/middleware are built from `env`."""
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**os.environ, "STORAGE_BACKEND": "memory", **env},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_lambda_handler_serves_health_and_protects_api():
    code = f"""
import json
from app.lambda_handler import handler
health = handler({_http_api_event("GET", "/health")!r}, None)
events = handler({_http_api_event("POST", "/api/v1/events")!r}, None)
print(json.dumps([health["statusCode"], events["statusCode"]]))
"""
    assert _run(code, {}) == [200, 401]


def test_cors_allows_only_configured_origin():
    code = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
def pre(origin):
    r = c.options("/api/v1/events", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                             "Access-Control-Request-Headers": "authorization,content-type"})
    return r.headers.get("access-control-allow-origin")
print(json.dumps([pre("https://main.example.amplifyapp.com"), pre("https://evil.example.com")]))
"""
    allowed, denied = _run(code, {"CORS_ALLOWED_ORIGINS": "https://main.example.amplifyapp.com/"})
    assert allowed == "https://main.example.amplifyapp.com"
    assert denied is None


def test_cors_preflight_allows_invitation_revocation():
    code = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
r = c.options("/api/v1/events/evt_test/invitations/inv_test", headers={
    "Origin": "https://main.example.amplifyapp.com",
    "Access-Control-Request-Method": "DELETE",
    "Access-Control-Request-Headers": "authorization",
})
print(json.dumps({"status": r.status_code, "methods": r.headers.get("access-control-allow-methods")}))
"""
    result = _run(code, {"CORS_ALLOWED_ORIGINS": "https://main.example.amplifyapp.com"})
    assert result["status"] == 200
    assert "DELETE" in result["methods"]
