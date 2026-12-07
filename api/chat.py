"""Chat orchestration: retrieve -> decide -> answer -> logs, as SSE events.

@12 CA1-CA10. Pure module (no FastAPI): `ChatService.events` joins
`retrieve` (@08), `coverage.decide` (@10), the answerer (@11) and
`LogWriter` (@09) and yields `ChatEvent`s with the fixed SSE contract.
The answer / no_answer decision stays in `coverage.decide` (CLAUDE.md
rule 4). Events never carry page text, paths, `missing`, providers,
error reasons or exception messages; user texts come from the catalog.
"""

# @12 CA11
from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any, NamedTuple, Protocol

import coverage
import gaplog
from answer import AnswerError, AnswerEvent
from coverage import CoverageDecision, EmptyMessageError, MessageLookup
from gaplog import LogWriter
from navigator import NavigatorError, RetrievalResult

# @12 CA2 CA10 fixed SSE contract (CLAUDE.md)
SSE_EVENTS: tuple[str, ...] = ("status", "token", "restart", "sources", "done", "error")
STAGES: tuple[str, ...] = ("retrieving", "answering")

# @12 CA1 CA9
CHAT_ERROR_KEY: str = "chat_error"
QUESTION_TOO_LONG_KEY: str = "question_too_long"
MAX_QUESTION_CHARS: int = gaplog.MAX_QUESTION_CHARS  # 1000

_INVALID_QUESTION = "invalid_question"
_QUESTION_TOO_LONG = "question_too_long"

# @12 CA5 CA6 CA8 trace error codes
_CITATION_VIOLATION = "citation_violation"
_CLIENT_DISCONNECTED = "client_disconnected"
_INTERNAL_ERROR = "internal_error"
_INVALID_RESULT = "invalid_result"
_MESSAGE_UNAVAILABLE = "message_unavailable"


class ChatEvent(NamedTuple):
    """@12 CA2 CA10 one SSE event: name in SSE_EVENTS, data is the exact JSON."""

    name: str
    data: dict[str, Any]


class InvalidQuestion(ValueError):
    """@12 CA1 rejected question; `code` is "invalid_question" or "question_too_long"."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Retriever(Protocol):
    def retrieve(self, question: str, role: str = "tester") -> RetrievalResult: ...


class AnswererLike(Protocol):
    def stream(
        self, question: str, result: RetrievalResult, decision: CoverageDecision
    ) -> Iterable[AnswerEvent]: ...


def validate_question(question: object) -> str:
    """@12 CA1 shape -> blank -> length; returns the question untouched."""
    if not isinstance(question, str) or not question.strip():
        raise InvalidQuestion(_INVALID_QUESTION)
    if len(question) > MAX_QUESTION_CHARS:
        raise InvalidQuestion(_QUESTION_TOO_LONG)
    return question


def format_sse(event: ChatEvent) -> str:
    """@12 CA2 `event: <name>` + compact JSON `data:` line + blank line."""
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event.name}\ndata: {data}\n\n"


def _require_text(catalog: MessageLookup, key: str) -> str:
    """@12 CA9a MissingMessageError propagates; blank text -> EmptyMessageError."""
    text = catalog.get(key)
    if not isinstance(text, str) or not text.strip():
        raise EmptyMessageError(f"{key} message is empty")
    return text


def _error_code(exc: BaseException, stage: str) -> str:
    """@12 CA6 fixed trace code from the exception type and the failing stage."""
    if isinstance(exc, NavigatorError) and stage == "retrieve":
        code = "retrieve_" + str(exc.reason)
    elif isinstance(exc, AnswerError) and stage == "answer":
        code = "answer_" + str(exc.reason)
    elif isinstance(exc, EmptyMessageError) and stage == "decide":
        code = _MESSAGE_UNAVAILABLE
    elif isinstance(exc, ValueError) and stage in ("retrieve", "decide"):
        code = _INVALID_RESULT
    else:
        code = _INTERNAL_ERROR
    return code if gaplog.ERROR_RE.fullmatch(code) else _INTERNAL_ERROR


def _page_paths(result: object) -> list[str]:
    try:
        return [str(page.path) for page in result["pages"]]  # type: ignore[index]
    except Exception:  # noqa: BLE001 - malformed result: trace without pages (CA7)
        return []


def _missing(result: object) -> list[str]:
    try:
        return [str(item) for item in result["missing"]]  # type: ignore[index]
    except Exception:  # noqa: BLE001 - malformed result: trace without missing (CA7)
        return []


def _sources(result: RetrievalResult, outcome: Any) -> list[dict[str, str]]:
    """@12 CA2 cited pages in result order, without repeats; [] unless answered."""
    if outcome.status != "answered":
        return []
    cited = set(outcome.cited)
    seen: set[str] = set()
    pages: list[dict[str, str]] = []
    for page in result["pages"]:
        if page.id in cited and page.id not in seen:
            seen.add(page.id)
            pages.append({"id": page.id, "title": page.title})
    return pages


def _close(*objs: Any) -> None:
    """@12 CA6 CA8 close each distinct object that has close(); never raises."""
    seen: list[Any] = []
    for obj in objs:
        if obj is None or any(obj is other for other in seen):
            continue
        seen.append(obj)
        close = getattr(obj, "close", None)
        if callable(close):
            with contextlib.suppress(Exception):
                close()


class ChatService:
    """@12 CA1-CA10 orchestrates one question into a sequence of ChatEvents."""

    def __init__(
        self,
        retriever: Retriever,
        answerer: AnswererLike,
        catalog: MessageLookup,
        log_writer: LogWriter,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # @12 CA9a resolved once, before any request
        self._error_message = _require_text(catalog, CHAT_ERROR_KEY)
        self.too_long_message = _require_text(catalog, QUESTION_TOO_LONG_KEY)
        self._retriever = retriever
        self._answerer = answerer
        self._catalog = catalog
        self._log_writer = log_writer
        self._clock = clock

    def _write_logs(
        self,
        *,
        access_id: str | None,
        question: str,
        t0: float,
        result: object,
        decision: CoverageDecision | None,
        error: str | None,
        with_gap: bool,
    ) -> None:
        """@12 CA3 CA4 CA7 CA8 optional gap, then exactly one trace; never raises."""
        paths = _page_paths(result)
        missing = _missing(result)
        cov = decision.coverage if decision is not None else None
        gap_id: str | None = None
        if with_gap and decision is not None and decision.log_gap:
            with contextlib.suppress(Exception):
                gap_id = (
                    self._log_writer.record_gap(
                        access_id=access_id,
                        question=question,
                        coverage=decision.coverage,
                        pages=paths,
                        missing=missing,
                    )
                    or None
                )
        latency_ms = 0
        with contextlib.suppress(Exception):
            latency_ms = max(0, int((self._clock() - t0) * 1000))
        with contextlib.suppress(Exception):
            self._log_writer.record_trace(
                access_id=access_id,
                question=question,
                coverage=cov,
                pages=paths,
                missing=missing,
                provider=None,
                latency_ms=latency_ms,
                error=error,
                gap_id=gap_id,
            )

    def events(
        self, question: str, access_id: str | None = None
    ) -> Iterator[ChatEvent]:
        """@12 CA2-CA8 status -> tokens/restart -> sources -> done, or error."""
        t0 = self._clock()
        result: object = None
        decision: CoverageDecision | None = None
        stream: Any = None
        iterator: Any = None
        stage = "start"
        logged = False

        def log(error: str | None, with_gap: bool) -> None:
            nonlocal logged
            logged = True
            self._write_logs(
                access_id=access_id,
                question=question,
                t0=t0,
                result=result,
                decision=decision,
                error=error,
                with_gap=with_gap,
            )

        try:
            yield ChatEvent("status", {"stage": "retrieving"})
            stage = "retrieve"
            result = self._retriever.retrieve(question, role="tester")
            stage = "decide"
            decision = coverage.decide(result, self._catalog)  # type: ignore[arg-type]
            stage = "answer"
            if decision.decision == "answer":
                yield ChatEvent("status", {"stage": "answering"})
            stream = self._answerer.stream(question, result, decision)  # type: ignore[arg-type]
            iterator = iter(stream)
            for event in iterator:
                if event.kind == "token":
                    yield ChatEvent("token", {"text": event.text})
                elif event.kind == "restart":
                    yield ChatEvent("restart", {})
                else:
                    raise RuntimeError("unknown answer event")
            outcome = getattr(stream, "outcome", None)
            if outcome is None:
                raise RuntimeError("answer stream without outcome")
            stage = "sources"
            pages = _sources(result, outcome)  # type: ignore[arg-type]
            yield ChatEvent("sources", {"pages": pages})
            error = (
                _CITATION_VIOLATION if outcome.status == _CITATION_VIOLATION else None
            )
            log(error, with_gap=error is None)
            yield ChatEvent("done", {"coverage": decision.coverage})
        except GeneratorExit:
            # @12 CA8 client went away: no gap, trace with client_disconnected
            _close(iterator, stream)
            if not logged:
                log(_CLIENT_DISCONNECTED, with_gap=False)
            return
        except Exception as exc:
            # @12 CA6 fixed error event, no gap
            _close(iterator, stream)
            if logged:
                raise
            log(_error_code(exc, stage), with_gap=False)
            yield ChatEvent("error", {"message": self._error_message})


__all__ = [
    "CHAT_ERROR_KEY",
    "MAX_QUESTION_CHARS",
    "QUESTION_TOO_LONG_KEY",
    "SSE_EVENTS",
    "STAGES",
    "AnswererLike",
    "ChatEvent",
    "ChatService",
    "InvalidQuestion",
    "Retriever",
    "format_sse",
    "validate_question",
]
