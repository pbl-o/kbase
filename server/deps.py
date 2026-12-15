"""FastAPI dependencies for the session routes and /chat/stream.

@25 CA1-CA8. Every dependency is a module-level function whose signature is
exactly `(request: Request)`: it reads `auth` and `allowed_origins` from
`request.app.state`, so FastAPI never exposes a query parameter (CA8). Errors
travel as `ApiError` and `create_app` turns them into `{"error": ...}` bodies.
"""

# No `from __future__ import annotations`: CA8 inspects the real annotations.
import json
from typing import Final

from fastapi import Request

from auth import SESSION_COOKIE, Auth, AuthUnavailable, CurrentUser
from ratelimit import parse_trusted_proxies, resolve_client_ip

INVALID_BODY: Final = object()  # @25 CA2 CA5 sentinel: the body is not JSON


class ApiError(Exception):
    """@25 CA7 error with a fixed status and `{"error": ...}` body."""

    def __init__(self, status_code: int, body: dict[str, str]) -> None:
        super().__init__(body.get("error", ""))
        self.status_code = status_code
        self.body = body


def client_ip(request: Request) -> str | None:
    """@25 CA1 CA4 @28 CA8 D7 real client IP: the peer, or X-Forwarded-For from a trusted proxy."""
    peer = request.client.host if request.client is not None else None
    auth = request.app.state.auth
    if auth is None:
        return peer
    trusted = getattr(auth, "trusted_proxies", None)
    if not isinstance(trusted, tuple):
        trusted = parse_trusted_proxies(None)
    values = request.headers.getlist("x-forwarded-for")
    forwarded_for = ",".join(values) if values else None
    return resolve_client_ip(peer, forwarded_for, trusted)


def require_auth(request: Request) -> Auth:
    """@25 CA7 the app's Auth, or 503 auth_unavailable."""
    auth = request.app.state.auth
    if auth is None:
        raise ApiError(503, {"error": "auth_unavailable"})
    return auth


def require_chat_auth(request: Request) -> Auth:
    """@25 CA6 CA7 the app's Auth for /chat/stream, or 503 chat_unavailable."""
    auth = request.app.state.auth
    if auth is None:
        raise ApiError(503, {"error": "chat_unavailable"})
    return auth


def require_origin(request: Request) -> None:
    """@25 CA5 exact match of Origin against app.state.allowed_origins, else 403."""
    origin = request.headers.get("origin")
    if origin is None or origin not in request.app.state.allowed_origins:
        raise ApiError(403, {"error": "csrf_rejected"})


async def read_json_body(request: Request) -> object:
    """@25 CA2 CA5 decoded JSON body, or INVALID_BODY (read only after the origin check)."""
    try:
        return json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        return INVALID_BODY


def _resolve_user(request: Request, unavailable_code: str) -> CurrentUser:
    """@25 CA3 CA6 CA7 session cookie -> CurrentUser; 401 or 503 otherwise."""
    auth = request.app.state.auth
    if auth is None:
        raise ApiError(503, {"error": unavailable_code})
    try:
        user = auth.resolve(request.cookies.get(SESSION_COOKIE))
    except AuthUnavailable:
        raise ApiError(503, {"error": unavailable_code}) from None
    if user is None:
        raise ApiError(401, {"error": "session_required"})
    return user


def current_user(request: Request) -> CurrentUser:
    """@25 CA3 CA7 session user for /v1/me (503 auth_unavailable)."""
    return _resolve_user(request, "auth_unavailable")


def chat_user(request: Request) -> CurrentUser:
    """@25 CA6 CA7 session user for /chat/stream (503 chat_unavailable)."""
    return _resolve_user(request, "chat_unavailable")
