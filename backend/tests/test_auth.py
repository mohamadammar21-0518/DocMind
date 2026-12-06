from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

import auth


@pytest.fixture
def signed_session(monkeypatch):
    issuer = "https://auth.example.com"
    origin = "https://docs.example.com"
    monkeypatch.setenv("CLERK_ISSUER", issuer)
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", origin)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(auth, "clerk_keys", lambda configured_issuer: jwks)

    def sign(subject, **overrides):
        now = datetime.now(timezone.utc)
        claims = {
            "iss": issuer, "azp": origin, "sub": subject, "sid": "session",
            "iat": now, "nbf": now, "exp": now + timedelta(minutes=1),
        }
        return jwt.encode(claims | overrides, key, algorithm="RS256")

    return sign


@pytest.fixture
def client():
    app = FastAPI()

    @app.get("/session")
    def get_session(owner: auth.OwnedSession):
        return {"owner": owner}

    @app.get("/admin", dependencies=[Depends(auth.require_admin)])
    def get_admin():
        return {"ok": True}

    return TestClient(app)


def test_session_identity_comes_from_signed_subject(client, signed_session):
    def owner(subject, claimed_owner):
        return client.get(
            "/session", params={"owner": claimed_owner},
            headers={"Authorization": f"Bearer {signed_session(subject)}"},
        ).json()["owner"]

    first = owner("user_a", "arbitrary")
    assert first == owner("user_a", "different")
    assert first != owner("user_b", first)


def test_session_rejects_missing_expired_or_wrong_origin_token(client, signed_session):
    assert client.get("/session").status_code == 401
    tokens = [
        signed_session("user", azp="https://other.example.com"),
        signed_session("user", exp=datetime.now(timezone.utc) - timedelta(seconds=10)),
    ]
    for token in tokens:
        assert client.get("/session", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_admin_fails_closed(client, monkeypatch):
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.get("/admin").status_code == 403
    monkeypatch.setenv("ADMIN_API_KEY", "test-key")
    assert client.get("/admin", headers={"X-Admin-Api-Key": "wrong"}).status_code == 403
    assert client.get("/admin", headers={"X-Admin-Api-Key": "test-key"}).status_code == 200
