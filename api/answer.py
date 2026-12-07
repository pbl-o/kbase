"""Cited answer generation over the pages returned by `retrieve()`.

@11 CA1-CA11. With decision == "answer" the model writes only from the
delivered pages and cites them with [[p:<id>]] markers; citations are
validated while streaming. On a violation the emitted text is discarded
(`restart`) and the no_answer message is sent. The answer / no_answer
decision itself comes from @10 `CoverageDecision` (CLAUDE.md rule 4).
No logging, no writes, no SSE; errors carry only a fixed `reason`.
"""

# @11 CA11
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from coverage import (
    DECISIONS,
    CitationCheck,
    CoverageDecision,
    MessageLookup,
    require_no_answer,
    validate_citations,
)
from gateway import Attempt, GatewayUnavailable, Restart
from navigator import GatewayLike, RetrievalResult, build_assess_message
from providers.base import ProviderError
from wiki_tools import Page

ANSWER_TIER: str = (
    "smart"  # P1: provisional like NAV_TIER; fallback "fast" if latency hurts the demo
)
ANSWER_PROMPT: str = "answer.md"
EVENT_KINDS: tuple[str, ...] = ("token", "restart")  # subset of the fixed SSE events
ANSWER_STATUSES: tuple[str, ...] = ("answered", "no_answer", "citation_violation")

_PARAGRAPH_BREAK = "\n\n"
_INVALID_QUESTION = "invalid question"
_INVALID_INPUT = "invalid answer input"


class AnswerError(Exception):
    """@11 CA8 CA10 prefabricated error: str(exc) == f"answer failed: {reason}"."""

    def __init__(self, reason: str, attempts: Sequence[Attempt] = ()) -> None:
        super().__init__(f"answer failed: {reason}")
        self.reason = reason
        self.attempts = tuple(attempts)

    def __repr__(self) -> str:
        return f"AnswerError({self.reason!r})"


class AnswerEvent(NamedTuple):
    """@11 CA1 CA2 CA5 one streamed event: kind in EVENT_KINDS."""

    kind: str  # "token" | "restart"
    text: str | None  # None if kind == "restart"


class AnswerOutcome(NamedTuple):
    """@11 CA1 CA2 CA5 CA6 final status; reason only for citation_violation."""

    status: str  # one of ANSWER_STATUSES
    reason: str | None
    cited: tuple[str, ...]
    unknown: tuple[str, ...]


def _token(text: str) -> AnswerEvent:
    return AnswerEvent("token", text)


_RESTART_EVENT = AnswerEvent("restart", None)


def _non_blank(text: str) -> bool:
    """@11 CA6 "texto no vacío": the single rule that decides `restart`."""
    return text.strip() != ""


def build_answer_message(question: str, pages: Sequence[Page]) -> str:
    """@11 CA2 same delimited format as @08 build_assess_message."""
    return build_assess_message(question, pages)


def _load_prompt(prompts_dir: Path, name: str) -> str:
    """@11 CA10 same rule as @08 navigator._load_prompt (D10); unify later (R3)."""
    path = prompts_dir / name
    if path.is_symlink() or not path.is_file():
        raise AnswerError("prompt_unavailable") from None
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise AnswerError("prompt_unavailable") from None
    kept = [
        line
        for line in raw.splitlines()
        if not (line.strip().startswith("<!--") and line.strip().endswith("-->"))
    ]
    text = "\n".join(kept).strip()
    if not text:
        raise AnswerError("prompt_unavailable") from None
    return text


def _close(iterator: Any) -> None:
    close = getattr(iterator, "close", None)
    if callable(close):
        close()


class AnswerStream:
    """@11 iterable of AnswerEvent; .outcome is None until fully consumed without error."""

    def __init__(
        self,
        gateway: GatewayLike,
        catalog: MessageLookup,
        system_prompt: str,
        question: str,
        result: RetrievalResult,
        decision: CoverageDecision,
    ) -> None:
        self._gateway = gateway
        self._catalog = catalog
        self._system_prompt = system_prompt
        self._question = question
        self._result = result
        self._decision = decision
        self.outcome: AnswerOutcome | None = None

    def __iter__(self) -> Iterator[AnswerEvent]:
        """@11 CA1-CA8 algorithm steps 1-7 of the plan."""
        decision = self._decision
        # @11 CA1 step 1: no model call without coverage
        if decision.decision == "no_answer":
            yield _token(decision.message)
            self.outcome = AnswerOutcome("no_answer", None, (), ())
            return

        pages = tuple(self._result["pages"])
        pages_read = tuple(p.id for p in pages)
        messages = [
            {"role": "system", "content": self._system_prompt},
            {"role": "user", "content": build_answer_message(self._question, pages)},
        ]
        # @11 CA2 CA8 step 2: open the stream on first iteration
        try:
            replies = iter(
                self._gateway.call(ANSWER_TIER, messages, tools=None, stream=True)
            )
        except GatewayUnavailable as error:
            raise AnswerError("gateway_unavailable", error.attempts) from None
        except ProviderError:
            raise AnswerError("provider_error") from None

        buffer = ""
        emitted_text = False
        check = None
        while True:
            # @11 CA8 step 7: provider failures mid-stream
            try:
                item = next(replies)
            except StopIteration:
                break
            except GatewayUnavailable as error:
                raise AnswerError("gateway_unavailable", error.attempts) from None
            except ProviderError:
                raise AnswerError("provider_error") from None

            # @11 CA7 step 3: provider switch resets the validation
            if isinstance(item, Restart):
                if emitted_text:
                    yield _RESTART_EVENT
                buffer = ""
                emitted_text = False
                continue
            if not isinstance(item, str):
                raise AnswerError("invalid_reply") from None

            buffer += item
            yield _token(item)
            emitted_text = emitted_text or _non_blank(item)
            # @11 CA5 validate the closed prefix as soon as it grows
            cut = buffer.rfind(_PARAGRAPH_BREAK)
            if cut != -1 and _non_blank(buffer[:cut]):
                check = validate_citations(buffer[:cut], pages_read)
                if not check.valid:
                    _close(replies)
                    yield from self._violation(check, emitted_text)
                    return

        # @11 CA4 CA6 step 4: final check over the whole answer
        check = validate_citations(buffer, pages_read)
        if not check.valid:
            yield from self._violation(check, emitted_text)
            return
        # @11 CA3 step 6: partial notice, only after a valid answer
        if decision.notice is not None:
            yield _token(_PARAGRAPH_BREAK + decision.notice)
        self.outcome = AnswerOutcome("answered", None, check.cited, ())

    def _violation(
        self, check: CitationCheck, emitted_text: bool
    ) -> Iterator[AnswerEvent]:
        """@11 CA5 CA6 step 5: discard what was emitted and send no_answer."""
        if emitted_text:
            yield _RESTART_EVENT
        yield _token(require_no_answer(self._catalog))
        self.outcome = AnswerOutcome(
            "citation_violation", check.reason, check.cited, check.unknown
        )


def _check_input(question: object, result: object, decision: object) -> None:
    """@11 CA9 validate question, then decision, then result (ValueError)."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError(_INVALID_QUESTION)
    if not isinstance(decision, CoverageDecision) or decision.decision not in DECISIONS:
        raise ValueError(_INVALID_INPUT)
    if (
        not isinstance(result, Mapping)
        or "coverage" not in result
        or "pages" not in result
    ):
        raise ValueError(_INVALID_INPUT)
    if decision.decision == "no_answer":
        # message must be a non-blank text (trusting @10 is not enough: it is emitted as-is)
        if not isinstance(decision.message, str) or not decision.message.strip():
            raise ValueError(_INVALID_INPUT)
        return
    pages = result["pages"]
    if not isinstance(pages, (tuple, list)) or len(pages) == 0:
        raise ValueError(_INVALID_INPUT)
    if decision.coverage == "none" or decision.coverage != result["coverage"]:
        raise ValueError(_INVALID_INPUT)


class Answerer:
    """@11 CA2 CA9 CA10 builds AnswerStreams; the prompt is read once."""

    def __init__(
        self, gateway: GatewayLike, catalog: MessageLookup, prompts_dir: Path
    ) -> None:
        self._gateway = gateway
        self._catalog = catalog
        self._system_prompt = _load_prompt(Path(prompts_dir), ANSWER_PROMPT)

    def stream(
        self, question: str, result: RetrievalResult, decision: CoverageDecision
    ) -> AnswerStream:
        """@11 CA9 validates now; the gateway is called only when iterating."""
        _check_input(question, result, decision)
        return AnswerStream(
            self._gateway,
            self._catalog,
            self._system_prompt,
            question,
            result,
            decision,
        )
