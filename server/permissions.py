"""Role -> capabilities map and the role check for protected routes.

@30 CA1-CA7 CA16 CA17. The server decides: roles come only from the session
(`deps.current_user`), never from the query, headers, cookies or body.
"""

# No `from __future__ import annotations`: FastAPI reads the real annotations.
from collections.abc import Callable, Mapping
from types import MappingProxyType

from fastapi import Request

from auth import AuthUnavailable, CurrentUser
from deps import ApiError, client_ip, current_user

# @30 CA1 single source of truth; the keys are exactly repos.ROLES
ROLE_CAPABILITIES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "admin": frozenset(
            {
                "chat",
                "me",
                "admin.traces",
                "admin.coverage",
                "admin.wiki",
                "admin.audit",  # @34 CA1 CA6
            }
        ),
        "user": frozenset({"chat", "me"}),
    }
)

# @30 CA3 the only (method, path) pairs that answer without a session
PUBLIC_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {("POST", "/v1/auth/login"), ("POST", "/v1/auth/logout")}
)


def require_role(role: str) -> Callable[[Request], CurrentUser]:
    """@30 CA1 CA4 CA16 dependency: 503/401 from the session, 403 without `role`."""
    if role not in ROLE_CAPABILITIES:
        raise ValueError("unknown role")

    def dependency(request: Request) -> CurrentUser:
        """@30 CA4 CA5 CA16 CA17 session user holding the role, or ApiError."""
        user = current_user(request)
        if role in user.roles:
            return user
        try:
            request.app.state.auth.record_event(
                "access_denied",
                actor_id=user.user_id,
                target=request.scope[
                    "route"
                ].path,  # the declared path, not client text
                ip=client_ip(request),
            )
        except AuthUnavailable:
            pass  # @30 CA16 D4 a failed audit never turns the 403 into anything else
        raise ApiError(403, {"error": "forbidden"})

    return dependency


REQUIRE_ADMIN = require_role("admin")
