"""User-facing message catalog loaded from messages/es-CL.yaml.

@04 CA5 CA6 CA7. Errors never include message text.
"""

# @04 CA12
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import yaml

REQUIRED_KEYS: tuple[str, ...] = ("no_answer",)


class MessageCatalogError(Exception):
    """@04 CA6 invalid or unreadable catalog file."""


class MissingMessageError(KeyError):
    """@04 CA5 requested key is not in the catalog."""


class MessageCatalog:
    """@04 CA5 CA7 read-only key -> text lookup, no interpolation."""

    def __init__(self, entries: Mapping[str, str]) -> None:
        self._entries = dict(entries)

    def get(self, key: str) -> str:
        try:
            return self._entries[key]
        except KeyError:
            raise MissingMessageError(f"message key not found: {key!r}") from None


def load_messages(path: Path) -> MessageCatalog:
    """@04 CA5 CA6 CA7 load and validate a YAML catalog with safe_load."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MessageCatalogError(f"cannot read message catalog: {path}") from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise MessageCatalogError(f"invalid YAML in message catalog: {path}") from exc

    if not isinstance(data, dict):
        raise MessageCatalogError(f"message catalog must be a mapping: {path}")

    entries: dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(key, str):
            raise MessageCatalogError(
                f"non-string key {key!r} in message catalog: {path}"
            )
        if value is None:
            entries[key] = ""  # @04 D7
        elif isinstance(value, str):
            entries[key] = value
        else:
            raise MessageCatalogError(f"value is not text for key {key!r} in {path}")

    for key in REQUIRED_KEYS:
        if key not in entries:
            raise MessageCatalogError(f"missing required key {key!r} in {path}")

    return MessageCatalog(entries)
