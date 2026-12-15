"""Read-only, path-confined access to the wiki index and pages by page id.

@06 CA1-CA11. Everything is read once at construction; no model calls,
no logging, no writes. Exception messages never include absolute paths.
"""

# @06 CA11
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

PAGE_ID_RE: re.Pattern[str] = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
INDEX_FILENAME: str = "_index.md"
DRAFT_TITLE_FORMAT: str = "{title} (draft)"  # @06 CA2 (D6), fixed dev marker
_FRONTMATTER_DELIMITER = "---"


class WikiUnavailable(Exception):
    """@06 CA9 wiki_dir does not exist or is not a directory."""


class WikiIndexMissing(Exception):
    """@06 CA4 CA8 _index.md missing, a symlink, or not valid UTF-8."""


class PageNotFound(Exception):
    """@06 CA3 CA7 invalid, unknown or duplicated page id."""


@dataclass(frozen=True)
class PageMeta:
    """@06 CA1 listing entry; path is relative to wiki_dir (POSIX)."""

    id: str
    title: str
    path: str


@dataclass(frozen=True)
class Page:
    """@06 CA2 page content without frontmatter."""

    id: str
    title: str
    path: str
    text: str


@dataclass(frozen=True)
class SkippedFile:
    """@06 CA4 CA5 CA7 file left out of the wiki, with the reason."""

    path: str
    reason: str


class _Skip(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _parse_page(raw: bytes, rel: str) -> Page:
    """@06 CA2 CA5 CA6 parse one page file; access is not evaluated (D5)."""
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _Skip("not_utf8") from None
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != _FRONTMATTER_DELIMITER:
        raise _Skip("no_frontmatter")
    close = next(
        (
            i
            for i in range(1, len(lines))
            if lines[i].rstrip("\r\n") == _FRONTMATTER_DELIMITER
        ),
        None,
    )
    if close is None:
        raise _Skip("no_frontmatter")
    try:
        meta = yaml.safe_load("".join(lines[1:close]))
    except Exception:  # noqa: BLE001 - @29 CA13 PyYAML raises more than YAMLError
        raise _Skip("invalid_frontmatter") from None
    if not isinstance(meta, dict):
        raise _Skip("invalid_frontmatter")
    page_id = meta.get("id")
    if not isinstance(page_id, str) or not PAGE_ID_RE.fullmatch(page_id):
        raise _Skip("invalid_id")
    title = meta.get("title")
    if not isinstance(title, str) or not title.strip():
        raise _Skip("missing_title")
    if meta.get("status") == "draft":
        title = DRAFT_TITLE_FORMAT.format(title=title)
    return Page(id=page_id, title=title, path=rel, text="".join(lines[close + 1 :]))


class WikiReader:
    """@06 CA1 CA4 CA5 CA6 CA7 CA9 CA10 snapshot of the wiki taken at construction."""

    def __init__(self, wiki_dir: Path) -> None:
        if not Path(wiki_dir).is_dir():
            raise WikiUnavailable("wiki directory is not available")
        root = Path(wiki_dir).resolve()
        skipped: list[SkippedFile] = []
        parsed: list[Page] = []

        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            current = Path(dirpath)
            kept_dirs = []
            for name in sorted(dirnames):
                if name.startswith("."):
                    continue
                full = current / name
                if full.is_symlink():
                    skipped.append(
                        SkippedFile(full.relative_to(root).as_posix(), "symlink")
                    )
                else:
                    kept_dirs.append(name)
            dirnames[:] = kept_dirs

            for name in sorted(filenames):
                if (
                    name.startswith(".")
                    or not name.endswith(".md")
                    or name == INDEX_FILENAME
                ):
                    continue
                full = current / name
                rel = full.relative_to(root).as_posix()
                if full.is_symlink() or not full.resolve().is_relative_to(root):
                    skipped.append(SkippedFile(rel, "symlink"))
                    continue
                try:
                    parsed.append(_parse_page(full.read_bytes(), rel))
                except _Skip as skip:
                    skipped.append(SkippedFile(rel, skip.reason))

        counts = Counter(page.id for page in parsed)
        self._pages: dict[str, Page] = {}
        for page in parsed:
            if counts[page.id] > 1:
                skipped.append(SkippedFile(page.path, "duplicate_id"))
            else:
                self._pages[page.id] = page

        self._skipped = tuple(sorted(skipped, key=lambda s: (s.path, s.reason)))
        self._index = self._load_index(root)

    @staticmethod
    def _load_index(root: Path) -> str | None:
        """@06 CA4 CA8 read _index.md once; symlinks and non-UTF-8 count as missing."""
        index = root / INDEX_FILENAME
        if index.is_symlink() or not index.is_file():
            return None
        try:
            return index.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return None

    @property
    def skipped(self) -> tuple[SkippedFile, ...]:
        """@06 CA4 CA5 CA7 omitted files, sorted by path."""
        return self._skipped

    def list_pages(self) -> tuple[PageMeta, ...]:
        """@06 CA1 CA2 CA6 readable pages sorted by id."""
        return tuple(
            PageMeta(p.id, p.title, p.path)
            for p in sorted(self._pages.values(), key=lambda p: p.id)
        )

    def read_page(self, page_id: str) -> Page:
        """@06 CA2 CA3 CA6 CA7 CA10 lookup by frontmatter id only; never builds a path."""
        if not isinstance(page_id, str) or not PAGE_ID_RE.fullmatch(page_id):
            raise PageNotFound("invalid page id")
        page = self._pages.get(page_id)
        if page is None:
            raise PageNotFound(f"page not found: {page_id}")
        return page

    def read_index(self) -> str:
        """@06 CA8 CA10 _index.md content as read at construction (D7: unfiltered)."""
        if self._index is None:
            raise WikiIndexMissing("wiki index is not available")
        return self._index
