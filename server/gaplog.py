"""Append-only writer for `logs/gaps.jsonl` and `logs/traces.jsonl`.

@09 CA1-CA9. Only metadata is written (access id, question, page paths,
coverage, provider, latency, plus technical fields id/ts/error/gap_id).
`missing` is the one declared exception (P2, P8): free text bounded by
count, per-item length and a total threshold above which only its count is
kept. The module never reads the log files, never logs to console and
never puts the question or `missing` text in exception messages.
"""

# @09 CA7
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GAPS_FILENAME: str = "gaps.jsonl"
TRACES_FILENAME: str = "traces.jsonl"
GAP_COVERAGE: tuple[str, ...] = ("partial", "none")  # P3
TRACE_COVERAGE: tuple[str, ...] = ("full", "partial", "none")  # = @08 COVERAGE_VALUES
MAX_QUESTION_CHARS: int = 1000  # P5 (D6)
MAX_PAGES_LOGGED: int = 20
MAX_PATH_CHARS: int = 200
MAX_MISSING_LOGGED: int = 5  # P2; = @08 MAX_MISSING
MAX_MISSING_CHARS: int = 200  # P2; = @08 MAX_MISSING_CHARS
MAX_MISSING_TOTAL_CHARS: int = 1000  # P8: above it, only missing_count (D7)
ACCESS_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")  # P6: opaque id (e.g. hex hash)
PAGE_PATH_RE = re.compile(
    r"^(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*[A-Za-z0-9_-][A-Za-z0-9._-]*\.md$"
)
PROVIDER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
ERROR_RE = re.compile(r"^[a-z][a-z_]{0,39}$")
GAP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_OPEN_FLAGS = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW


def _is_sequence(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes))


def _validate_question(question: object) -> str:
    """@09 CA4 CA5 non-empty str, kept as is but cut to MAX_QUESTION_CHARS."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("invalid question")
    return question[:MAX_QUESTION_CHARS]


def _validate_optional(
    value: object, pattern: re.Pattern[str], field: str
) -> str | None:
    """@09 CA4 None or a str matching `pattern`."""
    if value is None:
        return None
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"invalid {field}")
    return value


def _validate_pages(pages: object) -> list[str]:
    """@09 CA4 relative POSIX .md paths only; never page objects or text."""
    if not _is_sequence(pages) or len(pages) > MAX_PAGES_LOGGED:  # type: ignore[arg-type]
        raise ValueError("invalid pages")
    result: list[str] = []
    for path in pages:  # type: ignore[union-attr]
        if (
            not isinstance(path, str)
            or len(path) > MAX_PATH_CHARS
            or not PAGE_PATH_RE.fullmatch(path)
            or any(part in (".", "..") for part in path.split("/"))
        ):
            raise ValueError("invalid pages")
        result.append(path)
    return result


def _validate_missing(missing: object) -> tuple[list[str] | None, int]:
    """@09 CA4 CA9 shape first, then the P8 total threshold, then per-item caps."""
    if not _is_sequence(missing):
        raise ValueError("invalid missing")
    items = list(missing)  # type: ignore[call-overload]
    if any(not isinstance(item, str) or not item.strip() for item in items):
        raise ValueError("invalid missing")
    if sum(len(item) for item in items) > MAX_MISSING_TOTAL_CHARS:
        return None, len(items)
    if len(items) > MAX_MISSING_LOGGED or any(
        len(item) > MAX_MISSING_CHARS for item in items
    ):
        raise ValueError("invalid missing")
    return items, len(items)


def _validate_latency(latency_ms: object) -> int:
    """@09 CA4 int (not bool) >= 0."""
    if (
        isinstance(latency_ms, bool)
        or not isinstance(latency_ms, int)
        or latency_ms < 0
    ):
        raise ValueError("invalid latency_ms")
    return latency_ms


def _default_now() -> datetime:
    return datetime.now(UTC)


def _default_new_id() -> str:
    return uuid.uuid4().hex


class LogWriter:
    """@09 CA1 CA8 append-only writer with injectable clock and id factory."""

    def __init__(
        self,
        logs_dir: Path,
        now: Callable[[], datetime] | None = None,
        new_id: Callable[[], str] | None = None,
    ) -> None:
        self._logs_dir = Path(logs_dir)
        self._now = now or _default_now
        self._new_id = new_id or _default_new_id
        self._lock = threading.Lock()

    def record_gap(
        self,
        *,
        access_id: str | None,
        question: str,
        coverage: str,
        pages: Sequence[str],
        missing: Sequence[str],
    ) -> str | None:
        """@09 CA1 CA2 CA4 CA5 CA6 CA8 CA9 append one gap line; return its id or None on disk failure."""
        if coverage not in GAP_COVERAGE:
            raise ValueError("invalid coverage")
        clean_access_id = _validate_optional(access_id, ACCESS_ID_RE, "access_id")
        clean_question = _validate_question(question)
        clean_pages = _validate_pages(pages)
        clean_missing, missing_count = _validate_missing(missing)
        gap_id = self._new_id()
        record = {
            "id": gap_id,
            "ts": self._timestamp(),
            "access_id": clean_access_id,
            "question": clean_question,
            "coverage": coverage,
            "pages": clean_pages,
            "missing": clean_missing,
            "missing_count": missing_count,
        }
        return gap_id if self._append_line(GAPS_FILENAME, record) else None

    def record_trace(
        self,
        *,
        access_id: str | None,
        question: str,
        coverage: str | None,
        pages: Sequence[str],
        missing: Sequence[str],
        provider: str | None,
        latency_ms: int,
        error: str | None,
        gap_id: str | None,
    ) -> bool:
        """@09 CA3 CA4 CA5 CA6 CA9 append one trace line (always with the question, P4)."""
        if coverage is not None and coverage not in TRACE_COVERAGE:
            raise ValueError("invalid coverage")
        clean_access_id = _validate_optional(access_id, ACCESS_ID_RE, "access_id")
        clean_question = _validate_question(question)
        clean_pages = _validate_pages(pages)
        clean_missing, missing_count = _validate_missing(missing)
        clean_provider = _validate_optional(provider, PROVIDER_RE, "provider")
        clean_latency = _validate_latency(latency_ms)
        clean_error = _validate_optional(error, ERROR_RE, "error")
        clean_gap_id = _validate_optional(gap_id, GAP_ID_RE, "gap_id")
        record = {
            "ts": self._timestamp(),
            "access_id": clean_access_id,
            "question": clean_question,
            "coverage": coverage,
            "pages": clean_pages,
            "missing": clean_missing,
            "missing_count": missing_count,
            "provider": clean_provider,
            "latency_ms": clean_latency,
            "error": clean_error,
            "gap_id": clean_gap_id,
        }
        return self._append_line(TRACES_FILENAME, record)

    def _timestamp(self) -> str:
        return self._now().astimezone(UTC).isoformat(timespec="milliseconds")

    def _append_line(self, filename: str, record: dict[str, Any]) -> bool:
        """@09 CA5 CA6 CA7 one JSON line, append-only, no symlinks; only OSError is swallowed."""
        data = (
            json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        with self._lock:
            try:
                self._logs_dir.mkdir(parents=True, exist_ok=True)
                fd = os.open(self._logs_dir / filename, _OPEN_FLAGS, 0o600)
            except OSError:
                return False
            try:
                view = memoryview(data)
                while view:
                    written = os.write(fd, view)
                    view = view[written:]
            except OSError:
                return False
            finally:
                os.close(fd)
        return True
