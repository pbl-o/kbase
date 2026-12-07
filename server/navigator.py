"""Wiki navigator: `retrieve()` in two fixed model steps (select, assess).

@08 CA1-CA12. Step 1 picks page ids from the catalog; step 2 reads those
pages and reports which ones cover the question and what is missing.
Coverage is classified in `coverage.py`. No logging, no writes; errors
carry only a fixed `reason` (never paths, status codes, model text or the
question).
"""

# @08 CA12
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol, TypedDict

from coverage import classify_coverage
from gateway import Attempt, GatewayUnavailable
from providers.base import ProviderError
from wiki_tools import PAGE_ID_RE, Page, PageMeta, WikiIndexMissing, WikiReader

NAV_TIER: str = "fast"  # P1: provisional, validated in functional tests (R6)
MAX_PAGES: int = 3  # P2: provisional, validated in functional tests (R6)
MAX_MISSING: int = 5
MAX_MISSING_CHARS: int = 200
SELECT_PROMPT: str = "navigator-select.md"
ASSESS_PROMPT: str = "navigator-assess.md"
ALLOWED_ROLES: tuple[str, ...] = ("tester",)

_SELECT_KEYS: tuple[str, ...] = ("pages",)
_ASSESS_KEYS: tuple[str, ...] = ("covered_by", "missing")
_FENCE_RE = re.compile(r"^```(?:json)?\n(.*)\n```$", re.DOTALL)


class NavigatorError(Exception):
    """@08 CA7 CA8 CA10 prefabricated error with a fixed reason (D7)."""

    def __init__(self, reason: str, attempts: Sequence[Attempt] = ()) -> None:
        super().__init__(f"navigation failed: {reason}")
        self.reason = reason
        self.attempts = tuple(attempts)

    def __repr__(self) -> str:
        return f"NavigatorError({self.reason!r})"


class RetrievalResult(TypedDict):
    """@08 CA3 fixed contract {coverage, pages, missing} (D9)."""

    coverage: str
    pages: tuple[Page, ...]
    missing: tuple[str, ...]


class GatewayLike(Protocol):
    def call(
        self,
        tier: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = False,
    ) -> Any: ...


def _none_result(missing: tuple[str, ...] = ()) -> RetrievalResult:
    return {"coverage": "none", "pages": (), "missing": missing}


def build_select_message(
    question: str, index_text: str | None, catalog: Sequence[PageMeta]
) -> str:
    """@08 CA1 CA11 step 1 user message; the index section is omitted when None."""
    lines = ["PREGUNTA:", question, ""]
    if index_text is not None:
        lines += ["ÍNDICE:", index_text, ""]
    lines.append("PÁGINAS DISPONIBLES:")
    lines += [f"- {meta.id}: {meta.title}" for meta in catalog]
    return "\n".join(lines)


def build_assess_message(question: str, pages: Sequence[Page]) -> str:
    """@08 CA2 step 2 user message: one delimited block per page, selection order."""
    blocks = [
        f"<<<PAGE id={p.id} title={p.title}>>>\n{p.text}\n<<<END PAGE id={p.id}>>>"
        for p in pages
    ]
    return "\n\n".join([f"PREGUNTA:\n{question}", *blocks])


def parse_reply(reply: object, keys: tuple[str, ...]) -> dict[str, list[str]]:
    """@08 CA7 strict JSON object with exactly `keys`, each a list of str."""
    if not isinstance(reply, str):
        raise NavigatorError("invalid_reply") from None
    text = reply.strip()
    if text.startswith("```"):
        match = _FENCE_RE.match(text)
        if match is None:
            raise NavigatorError("invalid_reply") from None
        text = match.group(1)
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise NavigatorError("invalid_reply") from None
    if not isinstance(data, dict) or set(data) != set(keys):
        raise NavigatorError("invalid_reply") from None
    for value in data.values():
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise NavigatorError("invalid_reply") from None
    return data


def _load_prompt(prompts_dir: Path, name: str) -> str:
    """@08 CA10 read once; drop single-line HTML comments, then strip (D10)."""
    path = prompts_dir / name
    if path.is_symlink() or not path.is_file():
        raise NavigatorError("prompt_unavailable") from None
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise NavigatorError("prompt_unavailable") from None
    kept = [
        line
        for line in raw.splitlines()
        if not (line.strip().startswith("<!--") and line.strip().endswith("-->"))
    ]
    text = "\n".join(kept).strip()
    if not text:
        raise NavigatorError("prompt_unavailable") from None
    return text


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _sanitize_missing(missing: list[str]) -> tuple[str, ...]:
    """@08 CA6 strip, drop empty, cut, dedupe the cut value, take MAX_MISSING."""
    cut = [m.strip()[:MAX_MISSING_CHARS] for m in missing if m.strip()]
    return tuple(_unique(cut)[:MAX_MISSING])


class Navigator:
    """@08 CA1-CA11 retrieve() over an injected gateway and wiki reader (D1)."""

    def __init__(
        self, gateway: GatewayLike, reader: WikiReader, prompts_dir: Path
    ) -> None:
        """@08 CA10 prompts are loaded and processed once, here."""
        prompts_dir = Path(prompts_dir)
        if not prompts_dir.is_dir():
            raise NavigatorError("prompt_unavailable") from None
        self._gateway = gateway
        self._reader = reader
        self._select_prompt = _load_prompt(prompts_dir, SELECT_PROMPT)
        self._assess_prompt = _load_prompt(prompts_dir, ASSESS_PROMPT)

    def _call(self, system: str, user: str) -> object:
        """@08 CA8 gateway errors become prefabricated NavigatorError."""
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        try:
            return self._gateway.call(NAV_TIER, messages, tools=None, stream=False)
        except GatewayUnavailable as error:
            raise NavigatorError("gateway_unavailable", error.attempts) from None
        except ProviderError:
            raise NavigatorError("provider_error") from None

    def retrieve(self, question: str, role: str = "tester") -> RetrievalResult:
        """@08 CA1-CA9 CA11 select pages, assess coverage, classify."""
        if not isinstance(question, str) or not question.strip():
            raise ValueError("invalid question")
        if not isinstance(role, str) or role not in ALLOWED_ROLES:
            raise ValueError("invalid role")

        catalog = self._reader.list_pages()
        if not catalog:
            return _none_result()
        try:
            index_text: str | None = self._reader.read_index()
        except WikiIndexMissing:
            index_text = None

        # Step 1: selection (@08 CA1 CA5)
        reply = self._call(
            self._select_prompt, build_select_message(question, index_text, catalog)
        )
        known = {meta.id for meta in catalog}
        requested = parse_reply(reply, _SELECT_KEYS)["pages"]
        selected = _unique(
            [i for i in requested if PAGE_ID_RE.fullmatch(i) and i in known]
        )[:MAX_PAGES]
        if not selected:
            return _none_result()
        pages = tuple(self._reader.read_page(i) for i in selected)

        # Step 2: assessment (@08 CA2 CA6)
        reply = self._call(self._assess_prompt, build_assess_message(question, pages))
        data = parse_reply(reply, _ASSESS_KEYS)
        read_ids = set(selected)
        covered = _unique([i for i in data["covered_by"] if i in read_ids])
        missing = _sanitize_missing(data["missing"])

        coverage = classify_coverage(covered, missing)
        covered_set = set(covered)
        return {
            "coverage": coverage,
            "pages": tuple(p for p in pages if p.id in covered_set),
            "missing": missing,
        }
