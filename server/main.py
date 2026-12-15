"""FastAPI app: session routes and POST /chat/stream as text/event-stream.

@01 CA2 module-level `app`. @12 CA1 CA2 CA9 CA10: the chat route validates the
body by hand and streams `ChatService.events` with `format_sse`. Without a
service (see @15 bootstrap: missing key or invalid config) it answers 503.
@25 CA1-CA8: `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/me`;
the POST routes check `Origin` first and /chat/stream requires a session.
@30 CA13: the read-only /v1/admin/* routes live in `admin.py`.
"""

# @12 CA11
from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from admin import AdminData, register_admin_routes
from auth import (
    SESSION_ABSOLUTE_TTL,
    SESSION_COOKIE,
    Auth,
    AuthUnavailable,
    CurrentUser,
    InvalidLogin,
    LoginThrottled,
)
from bootstrap import (
    build_admin,
    build_allowed_origins,
    build_auth,
    build_service,
)
from chat import ChatService, InvalidQuestion, format_sse, validate_question
from deps import (
    INVALID_BODY,
    ApiError,
    chat_user,
    client_ip,
    current_user,
    read_json_body,
    require_auth,
    require_chat_auth,
    require_origin,
)

_CHAT_UNAVAILABLE = {"error": "chat_unavailable"}
_INVALID_QUESTION = {"error": "invalid_question"}
_INVALID_LOGIN = {"error": "invalid_login"}
_AUTH_UNAVAILABLE = {"error": "auth_unavailable"}

DEFAULT_ALLOWED_ORIGINS: frozenset[str] = frozenset({"http://localhost:3000"})


def _set_session_cookie(response: Response, token: str, max_age: int) -> None:
    """@25 CA1 CA4 kb_session with fixed attributes (also used to clear it)."""
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        path="/",
        httponly=True,
        secure=True,
        samesite="lax",
    )


def _me_body(user: CurrentUser) -> dict[str, Any]:
    """@25 CA1 CA3 only access_id and sorted roles; never email, UUID or token."""
    return {"access_id": user.access_id, "roles": sorted(user.roles)}


def create_app(
    service: ChatService | None = None,
    auth: Auth | None = None,
    admin: AdminData | None = None,
    *,
    allowed_origins: frozenset[str] = DEFAULT_ALLOWED_ORIGINS,
) -> FastAPI:
    """@12 CA9 @25 CA7 CA8 @30 CA13 factory; auth, admin and origins in app.state."""
    application = FastAPI()
    application.state.auth = auth
    application.state.admin = admin
    application.state.allowed_origins = allowed_origins

    @application.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        """@25 CA7 every ApiError becomes `{"error": ...}`, never `{"detail": ...}`."""
        return JSONResponse(exc.body, status_code=exc.status_code)

    @application.post("/v1/auth/login", response_model=None)
    def login(
        request: Request,
        auth: Annotated[Auth, Depends(require_auth)],
        _origin: Annotated[None, Depends(require_origin)],
        body: Annotated[object, Depends(read_json_body)],
    ) -> Response:
        """@25 CA1 CA2 CA5 CA7 CA8 POST /v1/auth/login (runs in the threadpool)."""
        if body is INVALID_BODY or not isinstance(body, dict):
            return JSONResponse(_INVALID_LOGIN, status_code=422)
        email, password = body.get("email"), body.get("password")
        if not isinstance(email, str) or not isinstance(password, str):
            return JSONResponse(_INVALID_LOGIN, status_code=422)
        try:
            result = auth.login(
                email,
                password,
                previous_token=request.cookies.get(SESSION_COOKIE),
                ip=client_ip(request),
            )
        except InvalidLogin:
            return JSONResponse(_INVALID_LOGIN, status_code=422)
        except LoginThrottled as exc:  # @28 CA6 same body for account or IP block
            return JSONResponse(
                {
                    "error": "too_many_attempts",
                    "message": auth.too_many_attempts_message,
                },
                status_code=429,
                headers={"Retry-After": str(exc.retry_after)},
            )
        except AuthUnavailable:
            return JSONResponse(_AUTH_UNAVAILABLE, status_code=503)
        if result is None:
            return JSONResponse(
                {
                    "error": "invalid_credentials",
                    "message": auth.invalid_credentials_message,
                },
                status_code=401,
            )
        user, token = result
        response = JSONResponse(_me_body(user))
        _set_session_cookie(response, token, int(SESSION_ABSOLUTE_TTL.total_seconds()))
        return response

    @application.post("/v1/auth/logout", response_model=None)
    def logout(
        request: Request,
        auth: Annotated[Auth, Depends(require_auth)],
        _origin: Annotated[None, Depends(require_origin)],
    ) -> Response:
        """@25 CA4 CA5 CA7 CA8 POST /v1/auth/logout: 204 and a clearing cookie."""
        try:
            auth.logout(request.cookies.get(SESSION_COOKIE), ip=client_ip(request))
        except AuthUnavailable:
            return JSONResponse(_AUTH_UNAVAILABLE, status_code=503)
        response = Response(status_code=204)
        _set_session_cookie(response, "", 0)
        return response

    @application.get("/v1/me", response_model=None)
    def me(user: Annotated[CurrentUser, Depends(current_user)]) -> Response:
        """@25 CA3 CA7 CA8 GET /v1/me: roles come only from the session."""
        return JSONResponse(_me_body(user))

    @application.post("/chat/stream", response_model=None)
    async def chat_stream(
        request: Request,
        _auth: Annotated[Auth, Depends(require_chat_auth)],
        _origin: Annotated[None, Depends(require_origin)],
        user: Annotated[CurrentUser, Depends(chat_user)],
    ) -> Any:
        """@12 CA1 CA2 CA9 CA10 @25 CA5 CA6 CA7 POST /chat/stream (SSE)."""
        # @12 CA9b no service -> 503 before reading the body (after @25 checks)
        if service is None:
            return JSONResponse(_CHAT_UNAVAILABLE, status_code=503)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001 - any unreadable body is invalid_question (CA1a)
            return JSONResponse(_INVALID_QUESTION, status_code=422)
        if not isinstance(body, dict):
            return JSONResponse(_INVALID_QUESTION, status_code=422)
        try:
            question = validate_question(body.get("question"))
        except InvalidQuestion as exc:
            if exc.code == "question_too_long":
                return JSONResponse(
                    {"error": exc.code, "message": service.too_long_message},
                    status_code=422,
                )
            return JSONResponse(_INVALID_QUESTION, status_code=422)
        # @25 CA6 opaque access_id from the session (never from the client)
        return StreamingResponse(
            (
                format_sse(event)
                for event in service.events(question, access_id=user.access_id)
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    register_admin_routes(application)  # @30 CA2
    return application


# @01 CA2 @15 CA8 @25 CA8 @30 CA13 real parts from os.environ (never .env); None -> 503
app = create_app(
    build_service(),
    build_auth(),
    build_admin(),
    allowed_origins=build_allowed_origins(),
)
