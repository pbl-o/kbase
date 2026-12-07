"""Single entry point for model calls, with an ordered fallback chain.

@05 CA1-CA12. Chains come from `server/chains.yaml`; providers are injected.
Error messages are for developers only and never include `messages`/`tools`.
"""

# @05 CA13
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from providers.base import Provider, ProviderError, failure_reason, retry_reason

TIERS: tuple[str, ...] = ("fast", "smart")
FAILOVER_MODES: tuple[str, ...] = ("transient", "any")  # @14 CA3

_TOP_KEYS = frozenset({"providers", "chains"})
_PROVIDER_KEYS = frozenset({"no_training"})
# @14 CA1 CA2 CA3 optional chain parameters (defaults reproduce @05)
_CHAIN_KEYS = frozenset(
    {"first_token_timeout_s", "require_no_training", "failover", *TIERS}
)
_ENTRY_KEYS = frozenset({"provider", "model"})


class ChainConfigError(Exception):
    """@05 CA2 CA3 CA5 invalid chain config; developer-facing, never shown to users."""


@dataclass(frozen=True)
class ChainEntry:
    """@05 CA1 one provider/model attempt."""

    provider: str
    model: str


@dataclass(frozen=True)
class Chain:
    """@05 CA1 ordered entries per tier and one first-token timeout (P3)."""

    name: str
    tiers: Mapping[str, tuple[ChainEntry, ...]]
    first_token_timeout_s: float
    require_no_training: bool = True  # @14 CA1 CA2
    failover: str = "transient"  # @14 CA3


@dataclass(frozen=True)
class Attempt:
    """@05 CA9 CA11 CA12 a failed retryable attempt."""

    provider: str
    model: str
    reason: str


class GatewayUnavailable(Exception):
    """@05 CA9 CA11 CA12 every entry of the tier failed with a retryable error."""

    def __init__(self, attempts: Sequence[Attempt]) -> None:
        self.attempts = tuple(attempts)
        summary = ", ".join(f"{a.provider}/{a.model}: {a.reason}" for a in attempts)
        super().__init__(f"all providers failed ({summary})")


@dataclass(frozen=True)
class Restart:
    """@05 CA12 marker: provider switched after tokens were already yielded."""


RESTART: Restart = Restart()

_EMPTY = object()  # first-token sentinel: stream ended without tokens


# --- load_chains -----------------------------------------------------------


def _fail(path: Path, detail: str) -> ChainConfigError:
    return ChainConfigError(f"{path}: {detail}")


def _check_keys(path: Path, where: str, data: Mapping, allowed: frozenset) -> None:
    unknown = sorted(str(k) for k in data if k not in allowed)
    if unknown:
        raise _fail(path, f"{where}: unknown keys {unknown}")


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _load_providers(path: Path, raw: Any) -> dict[str, bool]:
    if not isinstance(raw, dict):
        raise _fail(path, "'providers' must be a mapping")
    providers: dict[str, bool] = {}
    for name, spec in raw.items():
        where = f"provider '{name}'"
        if not _non_empty_str(name):
            raise _fail(path, f"{where}: name must be non-empty text")
        if not isinstance(spec, dict):
            raise _fail(path, f"{where}: must be a mapping")
        _check_keys(path, where, spec, _PROVIDER_KEYS)
        no_training = spec.get("no_training")
        if not isinstance(no_training, bool):
            raise _fail(path, f"{where}: 'no_training' must be true or false")
        providers[name] = no_training
    return providers


def _load_entry(
    path: Path,
    where: str,
    raw: Any,
    providers: Mapping[str, bool],
    require_no_training: bool = True,
) -> ChainEntry:
    """@05 CA3 @14 CA1 CA2 the no_training check applies unless the chain relaxes it."""
    if not isinstance(raw, dict):
        raise _fail(path, f"{where}: entry must be a mapping")
    _check_keys(path, where, raw, _ENTRY_KEYS)
    provider, model = raw.get("provider"), raw.get("model")
    if not _non_empty_str(provider) or not _non_empty_str(model):
        raise _fail(path, f"{where}: 'provider' and 'model' must be non-empty text")
    if provider not in providers:
        raise _fail(path, f"{where}: provider '{provider}' is not declared")
    if require_no_training and providers[provider] is not True:
        # @05 CA3 · rule 8: never route content to providers that may train on it
        raise _fail(path, f"{where}: provider '{provider}' lacks no_training: true")
    return ChainEntry(provider, model)


def _load_chain(
    path: Path, name: Any, raw: Any, providers: Mapping[str, bool]
) -> Chain:
    where = f"chain '{name}'"
    if not _non_empty_str(name):
        raise _fail(path, f"{where}: name must be non-empty text")
    if not isinstance(raw, dict):
        raise _fail(path, f"{where}: must be a mapping")
    _check_keys(path, where, raw, _CHAIN_KEYS)

    timeout = raw.get("first_token_timeout_s")
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        raise _fail(path, f"{where}: 'first_token_timeout_s' must be a number")
    if timeout <= 0:
        raise _fail(path, f"{where}: 'first_token_timeout_s' must be > 0")

    # @14 CA1 CA2
    require_no_training = raw.get("require_no_training", True)
    if not isinstance(require_no_training, bool):
        raise _fail(path, f"{where}: 'require_no_training' must be true or false")
    # @14 CA3
    failover = raw.get("failover", "transient")
    if not isinstance(failover, str) or failover not in FAILOVER_MODES:
        raise _fail(path, f"{where}: 'failover' must be one of {list(FAILOVER_MODES)}")

    tiers: dict[str, tuple[ChainEntry, ...]] = {}
    for tier in TIERS:
        entries = raw.get(tier)
        tier_where = f"{where} tier '{tier}'"
        if not isinstance(entries, list) or not entries:
            raise _fail(path, f"{tier_where}: must be a non-empty list")
        tiers[tier] = tuple(
            _load_entry(path, f"{tier_where} #{i}", e, providers, require_no_training)
            for i, e in enumerate(entries)
        )
    return Chain(
        name=name,
        tiers=tiers,
        first_token_timeout_s=float(timeout),
        require_no_training=require_no_training,
        failover=failover,
    )


def load_chains(path: Path) -> dict[str, Chain]:
    """@05 CA1 CA2 CA3 CA4 load and strictly validate the chains file (D6)."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise _fail(path, f"cannot read file ({type(exc).__name__})") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        raise _fail(path, "invalid YAML") from None

    if not isinstance(data, dict):
        raise _fail(path, "top level must be a mapping")
    _check_keys(path, "top level", data, _TOP_KEYS)
    if "providers" not in data or "chains" not in data:
        raise _fail(path, "'providers' and 'chains' are required")

    providers = _load_providers(path, data["providers"])
    raw_chains = data["chains"]
    if not isinstance(raw_chains, dict) or not raw_chains:
        raise _fail(path, "'chains' must be a non-empty mapping")
    return {
        name: _load_chain(path, name, raw, providers)
        for name, raw in raw_chains.items()
    }


# --- Gateway ---------------------------------------------------------------


def _close(iterator: Any) -> None:
    close = getattr(iterator, "close", None)
    if callable(close):
        close()


class Gateway:
    """@05 CA5-CA12 tries the chain entries of a tier in order (D2, D5)."""

    def __init__(self, chain: Chain, providers: Mapping[str, Provider]) -> None:
        """@05 CA5 every provider used by the chain must be registered."""
        missing = sorted(
            {e.provider for es in chain.tiers.values() for e in es} - set(providers)
        )
        if missing:
            raise ChainConfigError(
                f"chain '{chain.name}': providers not registered: {missing}"
            )
        self._chain = chain
        self._providers = providers

    def call(
        self,
        tier: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str | Restart]:
        """@05 CA5 CA6 CA7 CA8 CA9 CA10 CA11 CA12 fixed gateway contract."""
        if tier not in TIERS:
            raise ValueError(f"unknown tier {tier!r}; expected one of {TIERS}")
        entries = self._chain.tiers[tier]
        attempts: list[Attempt] = []
        if not stream:
            return self._complete(entries, messages, tools, attempts)

        opened = self._open(entries, 0, messages, tools, attempts)
        if opened is None:
            raise GatewayUnavailable(attempts)
        return self._stream(entries, opened, messages, tools, attempts)

    def _reason(self, error: BaseException) -> str | None:
        """@14 CA4 CA5 CA6 CA7 single failover rule; None means propagate."""
        if self._chain.failover == "any":
            return failure_reason(error) if isinstance(error, ProviderError) else None
        return retry_reason(error)

    def _kwargs(self, entry: ChainEntry, messages, tools) -> dict[str, Any]:
        return {
            "model": entry.model,
            "messages": messages,
            "tools": tools,
            "timeout_s": self._chain.first_token_timeout_s,
        }

    def _complete(self, entries, messages, tools, attempts: list[Attempt]) -> str:
        """@05 CA6 CA7 CA8 CA9 non-streaming fallback."""
        for entry in entries:
            provider = self._providers[entry.provider]
            try:
                return provider.complete(**self._kwargs(entry, messages, tools))
            except Exception as error:
                reason = self._reason(error)
                if reason is None:
                    raise
                attempts.append(Attempt(entry.provider, entry.model, reason))
        raise GatewayUnavailable(attempts)

    def _open(self, entries, start: int, messages, tools, attempts: list[Attempt]):
        """@05 CA10 CA11 open entries from `start` and read the first token eagerly.

        Returns (index, iterator, first_token_or_EMPTY), or None if every entry
        failed with a retryable error. Non-retryable errors propagate.
        """
        for index in range(start, len(entries)):
            entry = entries[index]
            provider = self._providers[entry.provider]
            iterator = None
            try:
                iterator = provider.stream(**self._kwargs(entry, messages, tools))
                try:
                    first = next(iterator)
                except StopIteration:
                    first = _EMPTY
            except Exception as error:
                if iterator is not None:
                    _close(iterator)
                reason = self._reason(error)
                if reason is None:
                    raise
                attempts.append(Attempt(entry.provider, entry.model, reason))
                continue
            return index, iterator, first
        return None

    def _stream(
        self, entries, opened, messages, tools, attempts: list[Attempt]
    ) -> Iterator[str | Restart]:
        """@05 CA10 CA12 yield tokens; RESTART only once a fallback is confirmed (D8)."""
        index, current, first = opened
        pending_restart = False
        try:
            while True:
                if pending_restart:
                    yield RESTART
                if first is _EMPTY:
                    return
                yield first
                while True:
                    try:
                        token = next(current)
                    except StopIteration:
                        return
                    except ProviderError as error:
                        failure = error
                        break
                    yield token

                _close(current)
                current = None
                reason = self._reason(failure)
                if reason is None:
                    raise failure
                failed = entries[index]
                attempts.append(Attempt(failed.provider, failed.model, reason))
                opened = self._open(entries, index + 1, messages, tools, attempts)
                if opened is None:
                    raise GatewayUnavailable(attempts)
                index, current, first = opened
                pending_restart = True
        finally:
            if current is not None:
                _close(current)
