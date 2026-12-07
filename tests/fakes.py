"""Test doubles: FakeGateway and simulated provider errors.

@04 CA8 CA9 CA10 CA11. No network, no provider SDKs.
"""

# @04 CA12
from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

VALID_TIERS = ("fast", "smart")


class FakeProviderError(Exception):
    """@04 CA11 base simulated provider error."""

    def __init__(self, status: int | None = None) -> None:
        super().__init__(status)
        self.status = status


class FakeRateLimit(FakeProviderError):
    """@04 CA11 429."""

    def __init__(self) -> None:
        super().__init__(429)


class FakeServerError(FakeProviderError):
    """@04 CA11 5xx (500-599 inclusive)."""

    def __init__(self, status: int = 500) -> None:
        if not 500 <= status <= 599:
            raise ValueError(f"server error status must be 500-599, got {status}")
        super().__init__(status)


class FakeBadRequest(FakeProviderError):
    """@04 CA11 400."""

    def __init__(self) -> None:
        super().__init__(400)


class FakeAuthError(FakeProviderError):
    """@04 CA11 401."""

    def __init__(self) -> None:
        super().__init__(401)


class FakeTimeout(FakeProviderError):
    """@04 CA11 timeout, no status."""

    def __init__(self) -> None:
        super().__init__(None)


@dataclass(frozen=True)
class Reply:
    """@04 CA8 successful reply as a list of tokens."""

    tokens: list[str]


@dataclass(frozen=True)
class Fail:
    """@04 CA10 raise `error` on call."""

    error: BaseException


@dataclass(frozen=True)
class FailMidStream:
    """@04 CA10 yield `tokens`, then raise `error`."""

    tokens: list[str]
    error: BaseException


Step = Reply | Fail | FailMidStream


def _stream(tokens: list[str], error: BaseException | None) -> Iterator[str]:
    yield from tokens
    if error is not None:
        raise error


class FakeGateway:
    """@04 CA8 CA9 CA10 scripted double of gateway.call(tier, messages, tools, stream)."""

    def __init__(self, script: Iterable[Step] = ()) -> None:
        self._script = list(script)
        self.calls: list[dict] = []

    def call(
        self,
        tier: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        if tier not in VALID_TIERS:
            raise ValueError(f"invalid tier: {tier!r}")
        self.calls.append(
            {
                "tier": tier,
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "stream": stream,
            }
        )
        if not self._script:
            raise AssertionError("FakeGateway: script exhausted")
        step = self._script.pop(0)

        if isinstance(step, Fail):
            raise step.error
        if isinstance(step, FailMidStream):
            if not stream:
                raise step.error
            return _stream(list(step.tokens), step.error)
        if stream:
            return _stream(list(step.tokens), None)
        return "".join(step.tokens)
