"""Verify Neon Auth access tokens (EdDSA JWTs) against the branch's public keys.

Everything fails closed: a token is accepted only when its signature, issuer,
audience, expiry and user ID all check out.
"""

import hmac
import os
import threading
import time
from typing import Any, Dict, Optional
from urllib.parse import urlsplit
from uuid import UUID

import jwt
import requests
from fastapi import HTTPException, Request

ALGORITHM = "EdDSA"
JWKS_TTL_SECONDS = 3600
# Limits how often unknown key IDs or a failing endpoint can trigger a fetch.
JWKS_MIN_REFRESH_SECONDS = 10
JWKS_TIMEOUT_SECONDS = 5
CLOCK_SKEW_SECONDS = 10


class AuthUnavailableError(Exception):
    """The signing keys cannot be loaded, so no token can be checked."""


def auth_base_url() -> str:
    url = (os.getenv("NEON_AUTH_BASE_URL") or "").rstrip("/")
    parts = urlsplit(url)
    if not parts.netloc or (parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1")):
        raise AuthUnavailableError("NEON_AUTH_BASE_URL is missing or is not https")
    return url


def auth_origin() -> str:
    parts = urlsplit(auth_base_url())
    return f"{parts.scheme}://{parts.netloc}"


def _fetch_jwks() -> Dict[str, Any]:
    response = requests.get(f"{auth_base_url()}/.well-known/jwks.json", timeout=JWKS_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


class SigningKeys:
    """Caches public keys by key ID and refetches when Neon rotates them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._keys: Dict[str, Any] = {}
        self._loaded_at: Optional[float] = None
        self._attempted_at: Optional[float] = None

    def _is_fresh(self) -> bool:
        return self._loaded_at is not None and time.monotonic() - self._loaded_at < JWKS_TTL_SECONDS

    def _refresh(self) -> None:
        now = time.monotonic()
        if self._attempted_at is not None and now - self._attempted_at < JWKS_MIN_REFRESH_SECONDS:
            return
        self._attempted_at = now
        try:
            keys = {
                entry["kid"]: jwt.PyJWK.from_dict(entry, algorithm=ALGORITHM).key
                for entry in _fetch_jwks()["keys"]
                if entry.get("kty") == "OKP" and entry.get("crv") == "Ed25519" and entry.get("kid")
            }
        except Exception as e:
            print(f"[ERROR] Could not load Neon Auth signing keys: {type(e).__name__}")
            return
        self._keys = keys
        self._loaded_at = now

    def get(self, kid: str) -> Any:
        """Return the public key, or None when the key ID is unknown."""
        with self._lock:
            if not self._is_fresh() or kid not in self._keys:
                self._refresh()
            if not self._is_fresh():
                raise AuthUnavailableError("Signing keys are unavailable")
            return self._keys.get(kid)


signing_keys = SigningKeys()


def decode_token(token: str) -> Dict[str, Any]:
    """Return the verified claims. Raises jwt.InvalidTokenError or AuthUnavailableError."""
    origin = auth_origin()
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if header.get("alg") != ALGORITHM or not isinstance(kid, str):
        raise jwt.InvalidTokenError("Unexpected token header")
    key = signing_keys.get(kid)
    if key is None:
        raise jwt.InvalidTokenError("Unknown signing key")
    claims = jwt.decode(
        token,
        key=key,
        algorithms=[ALGORITHM],
        issuer=origin,
        audience=origin,
        leeway=CLOCK_SKEW_SECONDS,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )
    if claims.get("banned") is True:
        raise jwt.InvalidTokenError("Account is banned")
    if claims.get("emailVerified") is False:
        raise jwt.InvalidTokenError("Email is not verified")
    try:
        claims["sub"] = str(UUID(claims["sub"]))
    except ValueError:
        raise jwt.InvalidTokenError("Unexpected subject") from None
    return claims


# A plain function, so FastAPI runs the key fetch in its thread pool.
def verify_user_token(request: Request) -> str:
    """FastAPI dependency: the signed-in user's ID, taken only from the token."""
    scheme, _, token = (request.headers.get("Authorization") or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
    try:
        return decode_token(token.strip())["sub"]
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None
    except AuthUnavailableError as e:
        print(f"[ERROR] Token verification unavailable: {e}")
        raise HTTPException(status_code=503, detail="Sign-in could not be checked. Please try again shortly.") from None


def verify_scheduler(request: Request) -> None:
    """FastAPI dependency: only Vercel's scheduler, which sends CRON_SECRET, may
    start a job. Without the setting every call is refused."""
    secret = os.getenv("CRON_SECRET")
    sent = request.headers.get("Authorization") or ""
    if not secret or not hmac.compare_digest(sent.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(status_code=401, detail="Not authorized.")
