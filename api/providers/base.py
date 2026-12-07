"""Provider protocol and error taxonomy shared by the gateway and adapters.

@05 CA7 CA8. Adapters translate HTTP errors into these classes and raise
`ProviderTimeout` when no response or first token arrives within `timeout_s`.
"""

# @05 CA13
from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol


class ProviderError(Exception):
    """@05 CA7 CA8 base provider error; `status` is the HTTP status or None."""

    def __init__(self, status: int | None = None) -> None:
        super().__init__(f"provider error (status={status})")
        self.status = status


class ProviderRateLimit(ProviderError):
    """@05 CA7 HTTP 429."""

    def __init__(self) -> None:
        super().__init__(429)


class ProviderServerError(ProviderError):
    """@05 CA7 HTTP 5xx."""

    def __init__(self, status: int = 500) -> None:
        if not 500 <= status <= 599:
            raise ValueError(f"server error status must be 5xx, got {status}")
        super().__init__(status)


class ProviderBadRequest(ProviderError):
    """@05 CA8 HTTP 400."""

    def __init__(self) -> None:
        super().__init__(400)


class ProviderAuthError(ProviderError):
    """@05 CA8 HTTP 401 or 403."""

    def __init__(self, status: int = 401) -> None:
        if status not in (401, 403):
            raise ValueError(f"auth error status must be 401 or 403, got {status}")
        super().__init__(status)


class ProviderTimeout(ProviderError):
    """@05 CA7 no response or first token in time; retryable by type."""

    def __init__(self) -> None:
        super().__init__(None)


class ProviderConnectionError(ProviderError):
    """@14 CA7 CA12 no response and no timeout (e.g. connection refused)."""

    def __init__(self) -> None:
        super().__init__(None)


class ProviderInvalidResponse(ProviderError):
    """@14 CA7 CA13 body or stream event is not JSON or has an unexpected shape."""

    def __init__(self) -> None:
        super().__init__(None)


def retry_reason(error: BaseException) -> str | None:
    """@05 CA7 CA8 CA9 single rule (D7): timeout by type, otherwise by status."""
    if isinstance(error, ProviderTimeout):
        return "timeout"
    if isinstance(error, ProviderError) and isinstance(error.status, int):
        if error.status == 429:
            return "rate_limit"
        if 500 <= error.status <= 599:
            return "server_error"
    return None


def is_retryable(error: BaseException) -> bool:
    """@05 CA7 CA8 only timeout, 429 and 5xx switch provider (D5)."""
    return retry_reason(error) is not None


def failure_reason(error: ProviderError) -> str:
    """@14 CA7 reason for any provider failure (failover: any); metadata only."""
    reason = retry_reason(error)
    if reason is not None:
        return reason
    if isinstance(error, ProviderBadRequest):
        return "bad_request"
    if isinstance(error, ProviderAuthError):
        return "auth"
    if error.status == 404:
        return "not_found"
    if isinstance(error, ProviderConnectionError):
        return "connection"
    if isinstance(error, ProviderInvalidResponse):
        return "invalid_response"
    return "other"


class Provider(Protocol):
    """@05 CA6 what the gateway needs from an adapter."""

    def complete(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout_s: float,
    ) -> str: ...

    def stream(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout_s: float,
    ) -> Iterator[str]: ...
