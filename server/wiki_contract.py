"""Wiki contract: offline check of a wiki folder before the app serves it.

@29 CA1-CA11. No network, no model calls, no writes. Output carries only
relative paths and fixed codes, never wiki text or absolute paths.

Usage: python -m wiki_contract <dir> [--profile official|demo]
"""

# @29 CA11 only the standard library, yaml and wiki_tools
from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import IO, Any, TextIO

import yaml

from wiki_tools import (
    INDEX_FILENAME,
    PAGE_ID_RE,
    PageMeta,
    WikiIndexMissing,
    WikiReader,
    WikiUnavailable,
)

CONTRACT_VERSION: str = "1"  # @29 CA11 (D5): goes up with every rule or code change
PROFILES: tuple[str, ...] = ("official", "demo")  # @29 CA10 (D1)
DEFAULT_PROFILE: str = "official"
ACCESS_LEVELS: tuple[str, ...] = ("public", "staff")
SPECIALIST_PREFIX: str = "specialist:"
STATUS_VALUES: tuple[str, ...] = ("draft", "approved")
TYPE_VALUES: tuple[str, ...] = ("original",)
INDEX_ENTRY_RE: re.Pattern[str] = re.compile(r"^- (\S+): (\S.*)$")  # @29 CA8
CONTRACT_CODES: tuple[str, ...] = (  # @29 CA2
    # from WikiReader.skipped (@06)
    "symlink",
    "not_utf8",
    "no_frontmatter",
    "invalid_frontmatter",
    "invalid_id",
    "missing_title",
    "duplicate_id",
    # reading: "." when WikiReader fails, the page path when the second read fails
    "reader_error",
    # frontmatter
    "missing_domain",
    "invalid_domain",
    "missing_access",
    "invalid_access",
    "missing_sources",
    "invalid_sources",
    "missing_updated",
    "invalid_updated",
    "invalid_status",
    "invalid_type",
    # index
    "index_missing",
    "index_bad_line",
    "index_unknown_id",
    "index_duplicate_id",
    "not_in_index",
)

_FRONTMATTER_DELIMITER = "---"
_WIKI_ROOT = "."
_ENTRY_PREFIXES = ("- ", "* ", "+ ")
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True)
class ContractError:
    """@29 CA2 path is POSIX and relative to wiki_dir, "_index.md" or "."."""

    path: str
    code: str


def _read_frontmatter(raw: bytes) -> dict[Any, Any]:
    """@29 CA6 full frontmatter, with the delimiter rule of WikiReader (@06)."""
    lines = raw.decode("utf-8").splitlines(keepends=True)
    marks = [
        i
        for i, line in enumerate(lines)
        if line.rstrip("\r\n") == _FRONTMATTER_DELIMITER
    ]
    if len(marks) < 2 or marks[0] != 0:
        raise ValueError("no frontmatter")
    meta = yaml.safe_load("".join(lines[1 : marks[1]]))
    if not isinstance(meta, dict):
        raise TypeError("invalid frontmatter")
    return meta


def _is_slug(value: object) -> bool:
    return isinstance(value, str) and PAGE_ID_RE.fullmatch(value) is not None


def _check_domain(meta: dict[Any, Any], profile: str) -> list[str]:
    """@29 CA5 CA10."""
    value = meta.get("domain")
    if value is None:
        return [] if profile == "demo" else ["missing_domain"]
    return [] if _is_slug(value) else ["invalid_domain"]


def _is_access_item(value: object) -> bool:
    if not isinstance(value, str):
        return False
    if value in ACCESS_LEVELS:
        return True
    return value.startswith(SPECIALIST_PREFIX) and _is_slug(
        value.removeprefix(SPECIALIST_PREFIX)
    )


def _check_access(meta: dict[Any, Any], profile: str) -> list[str]:
    """@29 CA5 CA10."""
    value = meta.get("access")
    if value is None:
        return [] if profile == "demo" else ["missing_access"]
    if isinstance(value, list) and value and all(_is_access_item(v) for v in value):
        return []
    return ["invalid_access"]


def _check_sources(meta: dict[Any, Any]) -> list[str]:
    """@29 CA6."""
    value = meta.get("sources")
    if value is None:
        return ["missing_sources"]
    if (
        isinstance(value, list)
        and value
        and all(isinstance(v, str) and v.strip() for v in value)
    ):
        return []
    return ["invalid_sources"]


def _check_updated(meta: dict[Any, Any]) -> list[str]:
    """@29 CA6 a YAML date without time, or a real YYYY-MM-DD string."""
    value = meta.get("updated")
    if value is None:
        return ["missing_updated"]
    if isinstance(value, date) and not isinstance(value, datetime):
        return []
    if isinstance(value, str) and _ISO_DATE_RE.fullmatch(value):
        try:
            date.fromisoformat(value)
        except ValueError:
            return ["invalid_updated"]
        return []
    return ["invalid_updated"]


def _check_optional(meta: dict[Any, Any]) -> list[str]:
    """@29 CA7 absent or null is valid."""
    codes = []
    status, page_type = meta.get("status"), meta.get("type")
    if status is not None and status not in STATUS_VALUES:
        codes.append("invalid_status")
    if page_type is not None and page_type not in TYPE_VALUES:
        codes.append("invalid_type")
    return codes


def _check_page(path: Path, profile: str) -> list[str]:
    """@29 CA4-CA7 second read of a page that WikiReader accepted."""
    try:
        meta = _read_frontmatter(path.read_bytes())
    except Exception:  # noqa: BLE001 - CA4 safety net, never leak the message
        return ["reader_error"]
    return [
        *_check_domain(meta, profile),
        *_check_access(meta, profile),
        *_check_sources(meta),
        *_check_updated(meta),
        *_check_optional(meta),
    ]


def _check_index(index_text: str, pages: Sequence[PageMeta]) -> list[ContractError]:
    """@29 CA8 CA9 entry lines, and their ids against the served pages."""
    errors: list[ContractError] = []
    known = {page.id for page in pages}
    seen: set[str] = set()
    for raw_line in index_text.split("\n"):
        line = raw_line.removesuffix("\r")
        if not line.lstrip().startswith(_ENTRY_PREFIXES):
            continue
        entry = INDEX_ENTRY_RE.fullmatch(line)
        if entry is None or not _is_slug(entry[1]):
            errors.append(ContractError(INDEX_FILENAME, "index_bad_line"))
            continue
        page_id = entry[1]
        if page_id in seen:
            errors.append(ContractError(INDEX_FILENAME, "index_duplicate_id"))
        elif page_id not in known:
            errors.append(ContractError(INDEX_FILENAME, "index_unknown_id"))
        seen.add(page_id)
    errors += [ContractError(p.path, "not_in_index") for p in pages if p.id not in seen]
    return errors


def check_wiki(
    wiki_dir: Path, profile: str = DEFAULT_PROFILE
) -> tuple[ContractError, ...]:
    """@29 CA2-CA10 every contract error, sorted by (path, code).

    Raises WikiUnavailable if wiki_dir is not a directory and ValueError if
    the profile is unknown.
    """
    if profile not in PROFILES:
        raise ValueError("unknown profile")
    try:
        reader = WikiReader(wiki_dir)
    except WikiUnavailable:
        raise
    except Exception:  # noqa: BLE001 - CA4 safety net, never leak the message
        return (ContractError(_WIKI_ROOT, "reader_error"),)

    pages = reader.list_pages()
    errors = [ContractError(s.path, s.reason) for s in reader.skipped]  # CA3
    for page in pages:
        codes = _check_page(Path(wiki_dir) / page.path, profile)
        errors += [ContractError(page.path, code) for code in codes]
    try:
        errors += _check_index(reader.read_index(), pages)
    except WikiIndexMissing:
        errors.append(ContractError(INDEX_FILENAME, "index_missing"))
    return tuple(sorted(errors, key=lambda e: (e.path, e.code)))


class _InvalidArguments(Exception):
    """@29 CA1 bad command line; never carries the received arguments."""


class _ArgumentParser(argparse.ArgumentParser):
    """@29 CA1 argparse that never prints usage or arguments on error."""

    def __init__(self, *, out: TextIO, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._out = out

    def error(self, message: str) -> Any:
        raise _InvalidArguments from None

    def print_help(self, file: IO[str] | None = None) -> None:
        super().print_help(self._out if file is None else file)


def _printable(path: str, out: TextIO) -> str:
    """@29 CA2 one line per error: escape what `out` cannot show as plain text."""
    text = "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
        for c in path
    )
    encoding = getattr(out, "encoding", None) or "utf-8"
    return text.encode(encoding, "backslashreplace").decode(encoding)


def main(
    argv: Sequence[str] | None = None,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """@29 CA1 0 = meets the contract, 1 = contract errors, 2 = could not check."""
    parser = _ArgumentParser(out=out, prog="wiki_contract", allow_abbrev=False)
    parser.add_argument("wiki_dir", type=Path, help="wiki folder to check")
    parser.add_argument("--profile", choices=PROFILES, default=DEFAULT_PROFILE)
    try:
        args = parser.parse_args(argv)
    except _InvalidArguments:
        err.write("wiki_contract: invalid_arguments\n")
        return 2
    except SystemExit:  # only --help gets here
        return 0
    try:
        errors = check_wiki(args.wiki_dir, args.profile)
    except WikiUnavailable:
        err.write("wiki_contract: wiki_unavailable\n")
        return 2
    out.writelines(f"{_printable(error.path, out)}: {error.code}\n" for error in errors)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
