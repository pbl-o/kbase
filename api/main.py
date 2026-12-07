"""FastAPI app: POST /chat/stream as text/event-stream.

@01 CA2 module-level `app`. @12 CA1 CA2 CA9 CA10: the route validates the
body by hand and streams `ChatService.events` with `format_sse`. Without a
service (see @15 bootstrap: missing key or invalid config) it answers 503 before reading the body.
"""

# @12 CA11
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from bootstrap import build_service
from chat import ChatService, InvalidQuestion, format_sse, validate_question

_CHAT_UNAVAILABLE = {"error": "chat_unavailable"}
_INVALID_QUESTION = {"error": "invalid_question"}


def create_app(service: ChatService | None = None) -> FastAPI:
    """@12 CA9 app factory; `service=None` keeps the route answering 503."""
    application = FastAPI()

    @application.post("/chat/stream")
    async def chat_stream(request: Request) -> Any:
        """@12 CA1 CA2 CA9 CA10 POST /chat/stream (SSE)."""
        # @12 CA9b (provisorio) no service -> 503 before reading the body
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
        # @12 P2 @15 D3 access_id stays None in the Beta
        return StreamingResponse(
            (format_sse(event) for event in service.events(question)),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    return application


# @01 CA2 @15 CA8 real service from os.environ (never .env); None -> 503
app = create_app(build_service())
