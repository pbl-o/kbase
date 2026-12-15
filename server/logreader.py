"""Read-only access to `traces.jsonl` and `gaps.jsonl` for the Admin routes.

@30 CA8 CA9 CA11 CA18. Never writes. Each line is checked before it is used: a
line that is not valid is skipped and counted, so a damaged or hand-edited log
cannot break the response. `coverage` and `pages` are checked by content; the other
listed fields are returned as they are in the file. Any other key is dropped, and
the errors of this module never carry a path.
"""

from __future__ import annotations

import errno
import json
import math
import os
import stat
from collections import deque
from collections.abc import Collection, Iterator, Sequence
from pathlib import Path
from typing import Any, BinaryIO

from gaplog import PAGE_PATH_RE, TRACE_COVERAGE

DEFAULT_LIMIT: int = 50
MAX_LIMIT: int = 200

# @30 CA8 CA9 the only keys that reach a response (contract of @09)
TRACE_FIELDS: tuple[str, ...] = (
    "ts",
    "access_id",
    "question",
    "coverage",
    "pages",
    "missing",
    "missing_count",
    "provider",
    "latency_ms",
    "error",
    "gap_id",
)
GAP_FIELDS: tuple[str, ...] = (
    "id",
    "ts",
    "access_id",
    "question",
    "coverage",
    "pages",
    "missing",
    "missing_count",
)

TRACE_COVERAGES: tuple[str | None, ...] = (*TRACE_COVERAGE, None)

# O_NOFOLLOW rejects a symlink; O_NONBLOCK keeps a FIFO without writer from blocking
_OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_MISSING_ERRNOS = frozenset({errno.ENOENT, errno.ELOOP, errno.ENXIO})
_NESTING_MARGIN = 20  # levels the response may add around a line


class LogUnreadable(Exception):
    """@30 CA18 the log exists but cannot be read; the message is only the code."""

    def __init__(self) -> None:
        super().__init__("log_unreadable")


def open_log(path: Path) -> BinaryIO | None:
    """@30 CA18 the open regular file, or None if missing, a symlink or not regular."""
    try:
        fd = os.open(path, _OPEN_FLAGS)
    except OSError as error:
        if error.errno in _MISSING_ERRNOS:
            return None
        raise LogUnreadable from None
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            return os.fdopen(fd, "rb")
    except OSError:
        os.close(fd)
        raise LogUnreadable from None
    os.close(fd)
    return None


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("not finite")
    return value


def _reject_constant(_text: str) -> Any:
    raise ValueError("not finite")


def _valid_pages(pages: object) -> bool:
    """@30 CA8 a list of relative .md paths, as `gaplog` writes them."""
    return isinstance(pages, list) and all(
        isinstance(page, str)
        and PAGE_PATH_RE.fullmatch(page) is not None
        and not any(part in (".", "..") for part in page.split("/"))
        for page in pages
    )


def _parse_line(raw: bytes, coverages: Collection[str | None]) -> dict[str, Any] | None:
    """@30 CA8 CA9 the decoded record, or None if the line is not valid."""
    try:
        record = json.loads(
            raw.decode("utf-8"), parse_float=_finite, parse_constant=_reject_constant
        )
        # same encoding as the response: rejects lone surrogates and excessive nesting
        probe: Any = record
        for _ in range(_NESTING_MARGIN):
            probe = [probe]
        json.dumps(probe, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        return None
    if not isinstance(record, dict):
        return None
    if "coverage" not in record or record["coverage"] not in coverages:
        return None
    if "pages" in record and not _valid_pages(record["pages"]):
        return None
    return record


def _records(
    path: Path, coverages: Collection[str | None]
) -> Iterator[dict[str, Any] | None]:
    """@30 CA8 CA9 CA18 one item per non-blank line, in file order; None = invalid."""
    handle = open_log(path)
    if handle is None:
        return
    try:
        with handle:
            for raw in handle:
                if raw.strip():
                    yield _parse_line(raw, coverages)
    except OSError:
        raise LogUnreadable from None


def read_recent(
    path: Path,
    fields: Sequence[str],
    limit: int,
    coverages: Collection[str | None],
) -> tuple[list[dict[str, Any]], int]:
    """@30 CA8 CA9 last `limit` valid lines, newest first, and the invalid count."""
    recent: deque[dict[str, Any]] = deque(maxlen=limit)
    invalid = 0
    for record in _records(path, coverages):
        if record is None:
            invalid += 1
        else:
            recent.append({field: record.get(field) for field in fields})
    return list(reversed(recent)), invalid


def coverage_totals(path: Path) -> tuple[dict[str, int], int]:
    """@30 CA9 D2 valid traces per coverage over the whole file (`error` = null)."""
    totals = {**dict.fromkeys(TRACE_COVERAGE, 0), "error": 0}
    invalid = 0
    for record in _records(path, TRACE_COVERAGES):
        if record is None:
            invalid += 1
        else:
            totals[record["coverage"] or "error"] += 1
    return totals, invalid
