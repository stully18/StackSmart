"""Shared pytest fixtures for StackSmart backend tests.

Two kinds of test:
- Unit tests never touch a database; an attempt fails the test.
- Tests marked `database` run the real SQL, as the API's restricted role, against
  a Neon *test* branch. They run only when DATABASE_URL_OWNER is set (see
  .env.example), and remove the users and rows they create. Never set
  DATABASE_URL_OWNER to production.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

# Ensure `app` is importable when pytest is invoked from the backend dir.
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.middleware import auth  # noqa: E402
from app.services import db  # noqa: E402

AUTH_BASE_URL = "https://auth.example.test/neondb/auth"
AUTH_ORIGIN = "https://auth.example.test"


def pytest_configure(config):
    config.addinivalue_line("markers", "database: runs against the Neon test branch")


def pytest_collection_modifyitems(items):
    if os.getenv("DATABASE_URL") and os.getenv("DATABASE_URL_OWNER"):
        return
    skip = pytest.mark.skip(reason="DATABASE_URL and DATABASE_URL_OWNER are not set")
    for item in items:
        if "database" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def no_database_in_unit_tests(request, monkeypatch):
    if "database" not in request.keywords:
        def refuse():
            raise AssertionError("unit test tried to open a database connection")
        monkeypatch.setattr(db, "get_pool", refuse)


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    from app.middleware import limits
    limits._windows.clear()


class TokenIssuer:
    """Signs tokens the way Neon Auth does, with a local key."""

    def __init__(self):
        self.keys = {"key-1": Ed25519PrivateKey.generate()}
        self.jwks_requests = 0

    def jwks(self):
        self.jwks_requests += 1
        return {"keys": [
            {**jwt.algorithms.OKPAlgorithm.to_jwk(key.public_key(), as_dict=True), "kid": kid, "alg": "EdDSA"}
            for kid, key in self.keys.items()
        ]}

    def token(self, user_id=None, kid="key-1", key=None, **overrides):
        now = int(time.time())
        user_id = str(user_id or uuid4())
        claims = {
            "sub": user_id, "id": user_id, "role": "authenticated", "emailVerified": True, "banned": False,
            "iss": AUTH_ORIGIN, "aud": AUTH_ORIGIN, "iat": now, "exp": now + 900, **overrides,
        }
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, key or self.keys[kid], algorithm="EdDSA", headers={"kid": kid})

    def headers(self, user_id=None, **overrides):
        return {"Authorization": f"Bearer {self.token(user_id, **overrides)}"}


@pytest.fixture
def issuer(monkeypatch):
    issuer = TokenIssuer()
    monkeypatch.setenv("NEON_AUTH_BASE_URL", AUTH_BASE_URL)
    monkeypatch.setattr(auth, "_fetch_jwks", issuer.jwks)
    monkeypatch.setattr(auth, "signing_keys", auth.SigningKeys())
    return issuer


@pytest.fixture
def client(monkeypatch):
    """The API with real token checks, whatever overrides other modules installed."""
    monkeypatch.setattr(app, "dependency_overrides", {})
    return TestClient(app)


# ============= Neon test branch =============

@pytest.fixture(scope="session")
def owner():
    """Owner connection, for creating and removing test data only."""
    with psycopg.connect(os.environ["DATABASE_URL_OWNER"], autocommit=True) as conn:
        yield conn


@pytest.fixture
def make_user(owner):
    """Create made-up Neon Auth users; removes them and their events afterwards."""
    created = []

    def make(role="user", verified=True):
        user_id = uuid4()
        owner.execute(
            'INSERT INTO neon_auth."user" (id, name, email, "emailVerified", role, "createdAt", "updatedAt") '
            "VALUES (%s, 'Test User', %s, %s, %s, now(), now())",
            (user_id, f"backend-test-{user_id}@example.com", verified, role),
        )
        created.append(user_id)
        return str(user_id)

    before = {row[0] for row in owner.execute("SELECT event_id FROM app_events WHERE user_id IS NULL")}
    yield make
    owner.execute("DELETE FROM app_events WHERE user_id = ANY(%s)", (created,))
    owner.execute('DELETE FROM neon_auth."user" WHERE id = ANY(%s)', (created,))
    if getattr(make, "deleted_in_test", False):
        # These events lost their user link, so find them by elimination.
        after = [row[0] for row in owner.execute("SELECT event_id FROM app_events WHERE user_id IS NULL")]
        owner.execute("DELETE FROM app_events WHERE event_id = ANY(%s)", ([e for e in after if e not in before],))


@pytest.fixture
def api(client, issuer, make_user):
    """Call the API as a given user: api(user_id).get("/api/loans")."""
    class As:
        def __init__(self, user_id):
            self.user_id = user_id
            self.headers = issuer.headers(user_id)

        def delete(self, path, json=None):
            return client.request("DELETE", path, json=json, headers=self.headers)

        def delete_account(self):
            return self.delete("/api/me", json={"user_id": self.user_id})

        def __getattr__(self, method):
            return lambda path, **kwargs: getattr(client, method)(path, headers=self.headers, **kwargs)

    return As
