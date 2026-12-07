"""Deterministic coverage classification and answer / no_answer decision.

@08 CA3. The model only supplies data (covering page ids and missing
aspects); the decision lives here (CLAUDE.md rule 4).
@10 CA1-CA8. `decide` turns a retrieval result into a CoverageDecision
without calling any model or writing any file.
@11 CA4. `validate_citations` checks [[p:<id>]] markers with str methods
only (no `re`, keeping the @08 CA12 / @10 CA8 import isolation).
"""

# @08 CA12 @10 CA8
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple, Protocol

COVERAGE_VALUES: tuple[str, ...] = ("full", "partial", "none")

# @10 CA7 mirrors @07 eval_harness.DECISIONS and @09 gaplog.GAP_COVERAGE
DECISIONS: tuple[str, ...] = ("answer", "no_answer")
_GAP_COVERAGES: frozenset[str] = frozenset({"partial", "none"})

# @10 CA2 CA3 CA6
NO_ANSWER_KEY: str = "no_answer"
NO_ANSWER_FALLBACK_KEY: str = "no_answer_placeholder"
PARTIAL_NOTICE_KEY: str = "partial_notice"

_INVALID_RESULT = "invalid retrieval result"


def classify_coverage(covered: Sequence[str], missing: Sequence[str]) -> str:
    """@08 CA3 "none" without covering pages; "partial" if something is missing; else "full"."""
    if not covered:
        return "none"
    if missing:
        return "partial"
    return "full"


class EmptyMessageError(Exception):
    """@10 CA6 a required user-facing message is empty or whitespace only."""


class EmptyNoAnswerError(EmptyMessageError):
    """@10 CA6 both no_answer and no_answer_placeholder are empty."""


class MessageLookup(Protocol):
    """@10 CA8 anything with get(key) -> str, e.g. @04 MessageCatalog."""

    def get(self, key: str) -> str: ...


class CoverageDecision(NamedTuple):
    """@10 CA1 CA2 CA3 CA4 outcome of the answer / no_answer decision.

    Immutable NamedTuple instead of a frozen dataclass: keeps @08 CA12
    import isolation (collections, typing only).
    """

    decision: str  # "answer" | "no_answer"
    coverage: str  # "full" | "partial" | "none" (after the CA4 correction)
    message: str | None  # no-answer text when decision == "no_answer"
    log_gap: bool  # True if coverage in {"partial", "none"}
    notice: str | None  # partial_notice text when coverage == "partial"


def _non_blank(text: str) -> bool:
    return bool(text.strip())


def _is_valid_result(result: object) -> bool:
    """@10 CA5 Mapping with a known str coverage and tuple/list pages."""
    if not isinstance(result, Mapping):
        return False
    coverage = result.get("coverage")
    pages = result.get("pages")
    return (
        isinstance(coverage, str)
        and coverage in COVERAGE_VALUES
        and isinstance(pages, (tuple, list))
    )


def require_no_answer(catalog: MessageLookup) -> str:
    """@10 CA6 CA9 no_answer if not blank, else no_answer_placeholder, else EmptyNoAnswerError."""
    text = catalog.get(NO_ANSWER_KEY)
    if _non_blank(text):
        return text
    fallback = catalog.get(NO_ANSWER_FALLBACK_KEY)
    if _non_blank(fallback):
        return fallback
    raise EmptyNoAnswerError("no_answer message is empty")


def require_partial_notice(catalog: MessageLookup) -> str:
    """@10 CA2 CA6 partial_notice if not blank, else EmptyMessageError."""
    text = catalog.get(PARTIAL_NOTICE_KEY)
    if _non_blank(text):
        return text
    raise EmptyMessageError("partial_notice message is empty")


def decide(result: Mapping[str, object], catalog: MessageLookup) -> CoverageDecision:
    """@10 CA1-CA5 deterministic answer / no_answer decision (CLAUDE.md rule 4)."""
    # @10 CA5 validate before touching the catalog (ValueError by contract)
    if not _is_valid_result(result):
        raise ValueError(_INVALID_RESULT)
    coverage = result["coverage"]
    pages = result["pages"]

    # @10 CA4 never answer without pages
    if coverage != "none" and len(pages) == 0:
        coverage = "none"

    if coverage == "none":
        return CoverageDecision(
            "no_answer", "none", require_no_answer(catalog), True, None
        )
    if coverage == "partial":
        return CoverageDecision(
            "answer", "partial", None, True, require_partial_notice(catalog)
        )
    return CoverageDecision("answer", "full", None, False, None)


# --- @11 citation check ------------------------------------------------------

# @11 CA4
CITATION_OPEN: str = "[[p:"
CITATION_CLOSE: str = "]]"
CITATION_REASONS: tuple[str, ...] = (
    "empty_answer",
    "malformed_marker",
    "unknown_page",
    "uncited_paragraph",
)  # priority order


class CitationCheck(NamedTuple):
    """@11 CA4 result of validate_citations."""

    valid: bool
    reason: str | None  # None if valid; otherwise one of CITATION_REASONS
    cited: tuple[str, ...]  # cited ids present in pages_read
    unknown: tuple[str, ...]  # cited ids absent from pages_read


def _paragraphs(answer: str) -> list[str]:
    """@11 CA4 groups of consecutive non-blank lines; blank lines separate."""
    groups: list[list[str]] = [[]]
    for line in answer.splitlines():
        if line.strip():
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])
    return ["\n".join(group) for group in groups if group]


def _marker_ids(paragraph: str) -> list[str] | None:
    """@11 CA4 ids of the markers in a paragraph; None if any is malformed."""
    ids: list[str] = []
    start = paragraph.find(CITATION_OPEN)
    while start != -1:
        id_start = start + len(CITATION_OPEN)
        end = paragraph.find(CITATION_CLOSE, id_start)
        if end == -1:
            return None
        page_id = paragraph[id_start:end]
        if not page_id or any(ch.isspace() for ch in page_id):
            return None
        ids.append(page_id)
        start = paragraph.find(CITATION_OPEN, end + len(CITATION_CLOSE))
    return ids


def validate_citations(answer: str, pages_read: Sequence[str]) -> CitationCheck:
    """@11 CA4 pure check: every paragraph has a marker; every marker points to a page read."""
    if not answer.strip():
        return CitationCheck(False, "empty_answer", (), ())
    per_paragraph: list[list[str]] = []
    for paragraph in _paragraphs(answer):
        ids = _marker_ids(paragraph)
        if ids is None:
            return CitationCheck(False, "malformed_marker", (), ())
        per_paragraph.append(ids)
    read = set(pages_read)
    seen = list(dict.fromkeys(i for ids in per_paragraph for i in ids))
    cited = tuple(i for i in seen if i in read)
    unknown = tuple(i for i in seen if i not in read)
    if unknown:
        return CitationCheck(False, "unknown_page", cited, unknown)
    if any(not ids for ids in per_paragraph):
        return CitationCheck(False, "uncited_paragraph", cited, ())
    return CitationCheck(True, None, cited, ())
