"""Request size and rate limits that keep one client from tying up the API."""

import ipaddress
import os
import threading
import time
from typing import Dict, Optional, Tuple

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Room for 50 loans whose 120-character names arrive as JSON unicode escapes.
MAX_BODY_BYTES = 128 * 1024


class BodySizeLimitMiddleware:
    """Refuse large bodies with 413. The bytes are counted as they arrive, so
    chunked uploads and a false Content-Length are covered too."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        too_large = declared.isdigit() and int(declared[:20]) > MAX_BODY_BYTES
        body = bytearray()
        more = not too_large
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY_BYTES:
                too_large, more = True, False
        if too_large:
            response = JSONResponse({"detail": "That request is too large."}, 413, {"Connection": "close"})
            await response(scope, receive, send)
            return

        buffered: Optional[Message] = {"type": "http.request", "body": bytes(body), "more_body": False}

        async def replay() -> Message:
            nonlocal buffered
            if buffered is not None:
                message, buffered = buffered, None
                return message
            return await receive()

        await self.app(scope, replay, send)


# Generous, because a whole campus or household can share one address.
PUBLIC_REQUESTS_PER_MINUTE = 120
MAX_TRACKED_CLIENTS = 10_000

_windows: Dict[str, Tuple[int, int]] = {}  # client -> (minute, requests)
_windows_lock = threading.Lock()


def client_address(request: Request) -> str:
    """The address to count against.

    Vercel's edge replaces any X-Real-IP the caller sends, so it is trusted
    there and nowhere else. X-Forwarded-For is never used. A missing, repeated
    or malformed value falls into one shared bucket.
    """
    if os.getenv("VERCEL"):
        values = request.headers.getlist("x-real-ip")
        raw = values[0] if len(values) == 1 else ""
    else:
        raw = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(raw.strip())
    except ValueError:
        return "unknown"
    if address.version == 6:
        # One subscriber normally controls a whole /64.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


async def limit_public_requests(request: Request) -> None:
    """Dependency for signed-out compute and market routes. Counts per API
    process, so several running copies each allow the full number. Never use it on AI plan generation, which has no limits."""
    now = time.time()
    minute = int(now // 60)
    client = client_address(request)
    with _windows_lock:
        if len(_windows) >= MAX_TRACKED_CLIENTS and client not in _windows:
            for key in [key for key, (seen, _) in _windows.items() if seen != minute]:
                del _windows[key]
            if len(_windows) >= MAX_TRACKED_CLIENTS:
                client = "unknown"
        seen, count = _windows.get(client, (minute, 0))
        count = count + 1 if seen == minute else 1
        _windows[client] = (minute, count)
    if count > PUBLIC_REQUESTS_PER_MINUTE:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a minute and try again.",
            headers={"Retry-After": str(60 - int(now % 60))},
        )
