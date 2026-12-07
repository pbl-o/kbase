"""Gemini REST adapter (AI Studio API, v1beta) over httpx; no provider SDK.

@14 CA8-CA17. Errors carry only the HTTP status: never the API key, the
messages or the response body. The key travels in `x-goog-api-key`.
"""

# @14 CA17
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import httpx

from providers.base import (
    ProviderAuthError,
    ProviderBadRequest,
    ProviderConnectionError,
    ProviderError,
    ProviderInvalidResponse,
    ProviderRateLimit,
    ProviderServerError,
    ProviderTimeout,
)

# @14 CA8 CA11 · P3: v1beta
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_ROLES = {"user": "user", "assistant": "model"}


def _status_error(status: int) -> ProviderError:
    """@14 CA12 HTTP status -> provider error class."""
    if status == 429:
        return ProviderRateLimit()
    if 500 <= status <= 599:
        return ProviderServerError(status)
    if status == 400:
        return ProviderBadRequest()
    if status in (401, 403):
        return ProviderAuthError(status)
    return ProviderError(status)


def _build_body(model: str, messages: Any, tools: Any) -> dict:
    """@14 CA8 CA9 map chat messages to a Gemini request body (D1)."""
    if tools is not None:
        raise ProviderBadRequest()
    if not isinstance(model, str) or not _MODEL_RE.match(model):
        raise ProviderBadRequest()
    if not isinstance(messages, list):
        raise ProviderBadRequest()
    system: list[str] = []
    contents: list[dict] = []
    for message in messages:
        if not isinstance(message, dict):
            raise ProviderBadRequest()
        role, content = message.get("role"), message.get("content")
        if not isinstance(content, str):
            raise ProviderBadRequest()
        if role == "system":
            system.append(content)
        elif role in _ROLES:
            contents.append({"role": _ROLES[role], "parts": [{"text": content}]})
        else:
            raise ProviderBadRequest()
    body: dict = {}
    if system:
        body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system)}]}
    body["contents"] = contents
    return body


def _chunk_text(data: Any) -> str:
    """@14 CA10 CA11 CA13 text of one response object; '' when blocked or empty (D4)."""
    if not isinstance(data, dict):
        raise ProviderInvalidResponse()
    if "error" in data:
        error = data["error"]
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, int) and not isinstance(code, bool):
            raise _status_error(code)
        raise ProviderInvalidResponse()
    candidates = data.get("candidates")
    if candidates is None:
        return ""
    if not isinstance(candidates, list):
        raise ProviderInvalidResponse()
    if not candidates:
        return ""
    candidate = candidates[0]
    if not isinstance(candidate, dict):
        raise ProviderInvalidResponse()
    content = candidate.get("content")
    if content is None:
        return ""
    if not isinstance(content, dict):
        raise ProviderInvalidResponse()
    parts = content.get("parts") or []
    if not isinstance(parts, list):
        raise ProviderInvalidResponse()
    texts = []
    for part in parts:
        if not isinstance(part, dict) or part.get("thought") is True:
            continue
        text = part.get("text")
        if isinstance(text, str):
            texts.append(text)
    return "".join(texts)


class GeminiProvider:
    """@14 CA8-CA17 implements providers.base.Provider for Gemini."""

    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        """@14 CA17 the key is required; an injected client is never closed (D5)."""
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key must be non-empty text")
        self._api_key = api_key
        self._owns_client = client is None
        self._client = client if client is not None else httpx.Client()

    def __repr__(self) -> str:
        return "GeminiProvider()"

    def close(self) -> None:
        """@14 CA17 closes only the client this adapter created (D5)."""
        if self._owns_client:
            self._client.close()

    def _request(self, url: str, body: dict, timeout_s: float) -> httpx.Request:
        return self._client.build_request(
            "POST",
            url,
            json=body,
            headers={"x-goog-api-key": self._api_key},
            timeout=httpx.Timeout(timeout_s),
        )

    def complete(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout_s: float,
    ) -> str:
        """@14 CA8 CA9 CA10 CA12 CA13 CA14 CA15 one generateContent call."""
        body = _build_body_lazy(model, messages, tools)
        if isinstance(body, ProviderError):
            raise _fresh(body) from None
        url = f"{GEMINI_BASE_URL}/models/{model}:generateContent"
        error: ProviderError | None = None
        try:
            response = self._client.send(self._request(url, body, timeout_s))
            try:
                if not response.is_success:
                    error = _status_error(response.status_code)
                else:
                    try:
                        data = json.loads(response.content)
                    except ValueError:
                        error = ProviderInvalidResponse()
                    else:
                        try:
                            return _chunk_text(data)
                        except ProviderError as exc:
                            error = exc
            finally:
                response.close()
        except httpx.TimeoutException:
            error = ProviderTimeout()
        except httpx.TransportError:
            error = ProviderConnectionError()
        raise _fresh(error) from None

    def stream(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout_s: float,
    ) -> Iterator[str]:
        """@14 CA8 CA9 CA11-CA16 streamGenerateContent (SSE); request on first next()."""
        body = _build_body_lazy(model, messages, tools)
        if isinstance(body, ProviderError):
            return self._stream("", body, timeout_s)
        url = f"{GEMINI_BASE_URL}/models/{model}:streamGenerateContent?alt=sse"
        return self._stream(url, body, timeout_s)

    def _stream(self, url: str, body: Any, timeout_s: float) -> Iterator[str]:
        if isinstance(body, ProviderError):
            raise _fresh(body) from None
        error: ProviderError | None = None
        response = None
        try:
            try:
                response = self._client.send(
                    self._request(url, body, timeout_s), stream=True
                )
                if not response.is_success:
                    error = _status_error(response.status_code)
                else:
                    for line in response.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[5:].strip())
                        except ValueError:
                            error = ProviderInvalidResponse()
                            break
                        try:
                            text = _chunk_text(data)
                        except ProviderError as exc:
                            error = exc
                            break
                        if text:
                            yield text
            except httpx.TimeoutException:
                error = ProviderTimeout()
            except httpx.TransportError:
                error = ProviderConnectionError()
        finally:
            if response is not None:
                response.close()
        if error is not None:
            raise _fresh(error) from None


def _build_body_lazy(model: str, messages: Any, tools: Any) -> Any:
    """@14 CA9 validation errors surface on the first next() of stream."""
    try:
        return _build_body(model, messages, tools)
    except ProviderError as exc:
        return exc


def _fresh(error: ProviderError | None) -> ProviderError:
    """@14 CA15 raise without traceback context (no key, messages or body)."""
    if error is None:
        return ProviderInvalidResponse()
    error.__cause__ = None
    error.__context__ = None
    return error
