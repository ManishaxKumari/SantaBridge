from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_service, get_current_user_id
from app.core import auth
from app.core.auth import CognitoAuthService, CognitoPrincipal
from app.main import app


class FakeCognito:
    def __init__(self):
        self.calls = []

    def sign_up(self, **kwargs):
        self.calls.append(("sign_up", kwargs))
        return {"UserSub": "sub-1", "UserConfirmed": False,
                "CodeDeliveryDetails": {"DeliveryMedium": "SMS", "Destination": "+91*****1234"}}

    def confirm_sign_up(self, **kwargs):
        self.calls.append(("confirm_sign_up", kwargs))
        return {}

    def initiate_auth(self, **kwargs):
        self.calls.append(("initiate_auth", kwargs))
        return {"ChallengeName": "SMS_OTP", "Session": "private-session-value"}

    def respond_to_auth_challenge(self, **kwargs):
        self.calls.append(("respond_to_auth_challenge", kwargs))
        return {"AuthenticationResult": {"AccessToken": "access-secret", "IdToken": "id-secret",
                "RefreshToken": "refresh-secret", "ExpiresIn": 3600}}

    def update_user_attributes(self, **kwargs):
        self.calls.append(("update_user_attributes", kwargs))
        return {"CodeDeliveryDetails": {"DeliveryMedium": "EMAIL", "Destination": "a***@example.com"}}

    def verify_user_attribute(self, **kwargs):
        self.calls.append(("verify_user_attribute", kwargs))
        return {}


@pytest.fixture
def auth_service(monkeypatch):
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "ap-south-1_TestPool")
    monkeypatch.setenv("COGNITO_APP_CLIENT_ID", "test-client")
    from app.core.config import get_settings
    get_settings.cache_clear()
    client = FakeCognito()
    service = CognitoAuthService(client=client)
    app.dependency_overrides[get_auth_service] = lambda: service
    yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_phone_registration_and_confirmation(auth_service):
    with TestClient(app) as client:
        response = client.post("/api/v1/auth/register/phone", json={
            "phone_number": "+919876543210", "name": "Asha"
        })
        assert response.status_code == 202
        assert response.json() == {
            "confirmation_required": True,
            "delivery_medium": "SMS",
            "destination": "+91*****1234",
        }
        assert "code" not in response.text.lower()
        confirm = client.post("/api/v1/auth/register/phone/confirm", json={
            "phone_number": "+919876543210", "code": "123456"
        })
        assert confirm.status_code == 200
    assert "Password" not in auth_service.calls[0][1]
    assert auth_service.calls[0][1]["UserAttributes"][0]["Value"] == "+919876543210"


def test_phone_login_uses_sms_otp_and_returns_tokens(auth_service):
    with TestClient(app) as client:
        started = client.post("/api/v1/auth/login/phone", json={"phone_number": "+919876543210"})
        assert started.status_code == 202
        assert started.json()["challenge"] == "SMS_OTP"
        completed = client.post("/api/v1/auth/login/phone/verify", json={
            "phone_number": "+919876543210", "session": started.json()["session"], "code": "654321"
        })
        assert completed.status_code == 200
        assert completed.json()["access_token"] == "access-secret"
    assert auth_service.calls[0][1]["AuthFlow"] == "USER_AUTH"
    assert auth_service.calls[0][1]["AuthParameters"]["PREFERRED_CHALLENGE"] == "SMS_OTP"


def test_email_addition_requires_verified_access_context(auth_service):
    app.dependency_overrides[auth.get_current_principal] = lambda: CognitoPrincipal(
        subject="subject-a", access_token="opaque-access-token", claims={"sub": "subject-a"}
    )
    with TestClient(app) as client:
        added = client.post("/api/v1/auth/me/email", json={"email": "asha@example.com"})
        verified = client.post("/api/v1/auth/me/email/verify", json={"code": "123456"})
        assert added.status_code == 202
        assert verified.status_code == 200
    assert auth_service.calls[0][1]["AccessToken"] == "opaque-access-token"
    assert auth_service.calls[0][1]["UserAttributes"] == [{"Name": "email", "Value": "asha@example.com"}]


def test_identity_endpoint_returns_only_verified_subject(auth_service):
    app.dependency_overrides[auth.get_current_principal] = lambda: CognitoPrincipal(
        subject="cognito-subject", access_token="not-returned", claims={"sub": "cognito-subject"}
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json() == {"sub": "cognito-subject"}
    assert "access_token" not in response.text
    app.dependency_overrides.clear()


def test_protected_business_api_rejects_missing_bearer_token():
    app.dependency_overrides.pop(get_current_user_id, None)
    with TestClient(app) as client:
        response = client.post("/api/v1/events", json={
            "name": "Event", "budget": {"amount": 100, "currency": "INR"},
            "join_deadline": "2027-01-01T00:00:00Z", "wishlist_deadline": "2027-01-02T00:00:00Z"
        })
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_access_token_checks_signature_issuer_client_and_token_use(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool"
    monkeypatch.setattr(auth, "_cognito_config", lambda: (
        "ap-south-1_TestPool", "test-client", issuer
    ))
    monkeypatch.setattr(auth, "_jwks_client", lambda _: SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=private_key.public_key())
    ))

    def token(**changes):
        claims = {
            "sub": "verified-subject", "iss": issuer, "token_use": "access",
            "client_id": "test-client", "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
        claims.update(changes)
        return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})

    principal = auth.authenticate_access_token(token())
    assert principal.subject == "verified-subject"
    with pytest.raises(Exception):
        auth.authenticate_access_token(token(token_use="id"))
    with pytest.raises(Exception):
        auth.authenticate_access_token(token(client_id="wrong-client"))
    with pytest.raises(Exception):
        auth.authenticate_access_token(token(iss="https://wrong-issuer"))


def test_verified_sub_is_used_instead_of_a_client_supplied_user_id(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool"
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "ap-south-1_TestPool")
    monkeypatch.setenv("COGNITO_APP_CLIENT_ID", "test-client")
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setattr(auth, "_jwks_client", lambda _: SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=private_key.public_key())
    ))
    token = jwt.encode({
        "sub": "verified-organizer", "iss": issuer, "token_use": "access",
        "client_id": "test-client", "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }, private_key, algorithm="RS256", headers={"kid": "test-key"})
    app.dependency_overrides.pop(get_current_user_id, None)
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        identity = client.get("/api/v1/auth/me", headers=headers)
        assert identity.status_code == 200
        assert identity.json() == {"sub": "verified-organizer"}
        event = client.post("/api/v1/events", headers=headers, json={
            "name": "JWT identity event",
            "budget": {"amount": 100, "currency": "INR"},
            "join_deadline": "2027-01-01T00:00:00Z",
            "wishlist_deadline": "2027-01-02T00:00:00Z",
        })
        assert event.status_code == 201
        assert event.json()["organizer_id"] == "verified-organizer"
        invitation = client.post(
            f"/api/v1/events/{event.json()['event_id']}/invitations",
            headers=headers,
            json={"expires_in_hours": 24},
        )
        assert invitation.status_code == 201
        joined = client.post(
            f"/api/v1/events/{event.json()['event_id']}/join",
            headers=headers,
            json={"code": invitation.json()["code"], "display_name": "Asha"},
        )
        assert joined.status_code == 201
        roster = client.get(
            f"/api/v1/events/{event.json()['event_id']}/participants", headers=headers
        )
        assert roster.status_code == 200
        memberships = client.get(
            "/api/v1/events/me?user_id=spoofed-client-id", headers=headers
        )
        assert memberships.status_code == 200
        assert [item["event_id"] for item in memberships.json()["items"]] == [
            event.json()["event_id"]
        ]
    get_settings.cache_clear()
