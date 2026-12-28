"""Token checks, with tokens signed by a local key."""

import base64
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.middleware import auth
from app.services import loan_service

USER_ID = "860dc360-609f-4b7d-9e70-ec93fe6414d3"


@pytest.fixture
def call(client, issuer, monkeypatch):
    """Call a protected route; returns the response and the user IDs it saw."""
    seen = []
    monkeypatch.setattr(loan_service, "list_loans", lambda user_id: seen.append(user_id) or [])

    def call(token=None, header=None):
        headers = {"Authorization": header if header is not None else f"Bearer {token}"}
        return client.get("/api/loans", headers=headers), seen

    return call


def test_valid_token_supplies_the_user_id(call, issuer):
    response, seen = call(issuer.token(USER_ID))
    assert response.status_code == 200 and seen == [USER_ID]


@pytest.mark.parametrize("overrides", [
    {"exp": int(time.time()) - 60},
    {"exp": None},
    {"iat": None},
    {"iss": "https://evil.example"},
    {"iss": None},
    {"aud": "https://evil.example"},
    {"aud": None},
    {"sub": None},
    {"sub": "not-a-uuid"},
    {"banned": True},
    {"emailVerified": False},
])
def test_bad_claims_are_rejected(call, issuer, overrides):
    token = issuer.token(**{"user_id": USER_ID, **overrides})
    response, seen = call(token)
    assert response.status_code == 401 and seen == []


def test_issuer_is_the_origin_not_the_full_auth_url(call, issuer, monkeypatch):
    response, _ = call(issuer.token(USER_ID, iss=auth.auth_base_url(), aud=auth.auth_base_url()))
    assert response.status_code == 401


def test_signature_from_another_key_is_rejected(call, issuer):
    response, seen = call(issuer.token(USER_ID, key=Ed25519PrivateKey.generate()))
    assert response.status_code == 401 and seen == []


def _unsigned(header, issuer):
    payload = issuer.token(USER_ID).split(".")[1]
    encoded = base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=").decode()
    return f"{encoded}.{payload}."


def test_other_algorithms_are_rejected(call, issuer):
    assert call(_unsigned({"alg": "none", "kid": "key-1"}, issuer))[0].status_code == 401
    # HMAC signed with the public key, the classic algorithm-confusion attack.
    claims = jwt.decode(issuer.token(USER_ID), options={"verify_signature": False})
    forged = jwt.encode(claims, issuer.jwks()["keys"][0]["x"], algorithm="HS256", headers={"kid": "key-1"})
    response, seen = call(forged)
    assert response.status_code == 401 and seen == []


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "Basic abc", "Bearer not.a.jwt", "Bearer x"])
def test_missing_or_malformed_headers(call, header):
    assert call(header=header)[0].status_code == 401


def test_keys_are_cached_and_rotation_is_picked_up(call, issuer, monkeypatch):
    for _ in range(3):
        assert call(issuer.token(USER_ID))[0].status_code == 200
    assert issuer.jwks_requests == 1

    issuer.keys = {"key-2": Ed25519PrivateKey.generate()}
    # Within the refresh limit an unknown key is refused without another fetch.
    assert call(issuer.token(USER_ID, kid="key-2"))[0].status_code == 401
    assert issuer.jwks_requests == 1
    monkeypatch.setattr(auth, "JWKS_MIN_REFRESH_SECONDS", 0)
    assert call(issuer.token(USER_ID, kid="key-2"))[0].status_code == 200
    # The retired key no longer works.
    issuer_old = Ed25519PrivateKey.generate()
    assert call(issuer.token(USER_ID, kid="key-1", key=issuer_old))[0].status_code == 401


def test_unreachable_keys_fail_closed(call, issuer, monkeypatch):
    def fail():
        raise ConnectionError("down")
    monkeypatch.setattr(auth, "_fetch_jwks", fail)
    response, seen = call(issuer.token(USER_ID))
    assert response.status_code == 503 and seen == []


def test_expired_key_cache_fails_closed(call, issuer, monkeypatch):
    token = issuer.token(USER_ID)
    assert call(token)[0].status_code == 200
    def fail():
        raise ConnectionError("down")
    monkeypatch.setattr(auth, "_fetch_jwks", fail)
    monkeypatch.setattr(auth, "JWKS_MIN_REFRESH_SECONDS", 0)
    assert call(token)[0].status_code == 200  # still cached
    monkeypatch.setattr(auth, "JWKS_TTL_SECONDS", 0)
    assert call(token)[0].status_code == 503


@pytest.mark.parametrize("url", ["", "http://auth.example.test/neondb/auth", "auth.example.test"])
def test_missing_or_insecure_auth_url_fails_closed(call, issuer, monkeypatch, url):
    token = issuer.token(USER_ID)
    monkeypatch.setenv("NEON_AUTH_BASE_URL", url)
    assert call(token)[0].status_code == 503


@pytest.mark.parametrize("method,path", [
    ("get", "/api/me"), ("put", "/api/me/username"), ("delete", "/api/me"),
    ("get", "/api/profile"), ("put", "/api/profile"),
    ("get", "/api/loans"), ("put", f"/api/loans/{USER_ID}"), ("delete", f"/api/loans/{USER_ID}"),
    ("post", "/api/plan/generate"), ("get", "/api/plan/generate/status"),
    ("get", "/api/plans"), ("get", f"/api/plans/{USER_ID}"), ("delete", f"/api/plans/{USER_ID}"),
    ("post", "/api/events"), ("post", "/api/feedback"), ("get", "/api/admin/stats"),
    ("get", "/api/stock-of-the-day"), ("get", "/api/stock-of-the-day/history"),
    ("get", "/api/stock-of-the-day/performance"),
])
def test_every_protected_route_needs_a_token(client, issuer, method, path):
    assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize("method,path", [
    ("post", "/api/dashboard/complete-picture"), ("post", "/api/investments/holdings"),
    ("post", "/api/investments/transactions"), ("post", "/api/investments/analyze"),
])
def test_removed_routes_are_gone(client, method, path):
    assert getattr(client, method)(path, json={}).status_code == 404
