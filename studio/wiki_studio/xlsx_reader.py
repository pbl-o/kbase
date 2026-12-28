"""Safe reading of free-form .xlsx files: contract, checks and isolated run. @37 CA1–CA12

The rest of the studio only uses this module. The engine runs in a subprocess
(`xlsx_worker.py`) with memory, time and write limits; this module checks the file
before launching it, validates its JSON output and counts the limits.
"""

from __future__ import annotations

import io
import json
import math
import re
import subprocess
import sys
import threading
import zipfile
from dataclasses import dataclass, fields
from pathlib import Path

# @37 CA9 fixed messages, in English like roles.py; never the file name, path or content
ERROR_MESSAGES: dict[str, str] = {
    "unsupported_extension": "only .xlsx files are supported",
    "macros_not_allowed": "files with macros are not allowed",
    "file_too_large": "file is too large",
    "encrypted_or_legacy": "file is encrypted or uses the old Excel format",
    "too_many_entries": "file has too many internal parts",
    "uncompressed_too_large": "uncompressed content is too large",
    "too_many_sheets": "workbook has too many sheets",
    "too_many_cells": "workbook has too many cells",
    "too_many_merged_ranges": "workbook has too many merged ranges",
    "too_much_text": "workbook has too much text",
    "invalid_workbook": "file is damaged, is not a valid workbook or needs too many resources",
}
ENGINE_MISSING = "xlsx engine is not available"
WORKER: Path = Path(__file__).resolve().parent / "xlsx_worker.py"  # tests replace it

KINDS = frozenset({"text", "number", "boolean", "date", "duration", "error", "formula"})
ENGINE_NOTICES = frozenset(
    {
        "sheet_not_read",
        "hidden_sheet",
        "hidden_rows",
        "hidden_columns",
        "hyperlinks_not_read",
        "covered_by_merge",
        "formula_without_value",
    }
)
LEGACY_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
REF = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
# Parts delivered, or that bring no content (plan §2, "Avisos")
READ_PARTS = re.compile(
    r"\[content_types\]\.xml|xl/workbook\.xml|xl/(work|chart)sheets/[^/]+\.xml"
    r"|xl/sharedstrings\.xml|xl/styles\.xml"
    r"|(.*/)?_rels/.*|docprops/.*|xl/theme/.*|xl/calcchain\.xml|xl/tables/.*"
    r"|xl/printersettings/.*|.*\.vml"
)
COMMENT_PARTS = re.compile(r"xl/comments[^/]*|xl/threadedcomments/.*")


@dataclass(frozen=True)
class Limits:  # @37 CA7
    max_file_bytes: int = 1_048_576  # 1 MiB
    max_uncompressed_bytes: int = 10_485_760  # 10 MiB, sum of every entry
    max_entries: int = 200
    max_sheets: int = 20
    max_cells: int = 20_000  # delivered cells
    max_merged_ranges: int = 1_000  # distinct values of merged_range
    max_text_chars: int = 1_000_000  # delivered texts and formulas
    max_memory_bytes: int = 536_870_912  # 512 MiB
    max_seconds: float = 10.0
    max_output_bytes: int = 16_777_216  # 16 MiB


@dataclass(frozen=True)
class Cell:  # @37 CA1
    file: str
    sheet: str
    ref: str  # "C5"
    kind: str  # text|number|boolean|date|duration|error|formula
    value: str | int | float | bool | None
    formula: str | None = None  # with a leading "="
    number_format: str | None = None  # numbers, dates and durations; None if General
    merged_range: str | None = None
    hidden: bool = False


@dataclass(frozen=True)
class Notice:  # @37 CA6
    code: str
    sheet: str | None = None
    ref: str | None = None


@dataclass(frozen=True)
class WorkbookContent:  # @37 CA1
    file: str
    sheets: tuple[str, ...]  # also the empty and the hidden ones
    cells: tuple[Cell, ...]
    notices: tuple[Notice, ...]


class XlsxError(Exception):
    """@37 CA9 a file that is not accepted: str(error) == ERROR_MESSAGES[code]."""

    def __init__(self, code: str) -> None:
        super().__init__(ERROR_MESSAGES[code])
        self.code = code


class _BadOutput(Exception):
    """Subprocess output that does not have the shape of the plan (§2)."""


CELL_FIELDS = tuple(field.name for field in fields(Cell) if field.name != "file")
NOTICE_FIELDS = tuple(field.name for field in fields(Notice))


def read_workbook(
    data: bytes, filename: str, limits: Limits = Limits()
) -> WorkbookContent:
    """@37 CA1–CA10 cells with content, their origin and notices of an untrusted .xlsx."""
    file = re.split(r"[\\/]", filename)[-1]
    file_notices = _check_file(data, file, limits)
    output = _run_worker(data, limits)
    try:
        sheets, cells, notices = _parse_output(output, file)
    except (_BadOutput, ValueError, RecursionError):  # bad JSON or wrong shape
        raise XlsxError("invalid_workbook") from None
    _check_counts(sheets, cells, limits)
    return WorkbookContent(
        file=file,
        sheets=sheets,
        cells=cells,
        notices=(*file_notices, *notices),
    )


def _check_file(data: bytes, file: str, limits: Limits) -> tuple[Notice, ...]:
    """@37 CA7 CA9 checks before launching the subprocess, without decompressing."""
    extension = file.rsplit(".", 1)[-1].lower() if "." in file else ""
    if extension == "xlsm":
        raise XlsxError("macros_not_allowed") from None
    if extension != "xlsx":
        raise XlsxError("unsupported_extension") from None
    if len(data) > limits.max_file_bytes:
        raise XlsxError("file_too_large") from None
    if data.startswith(LEGACY_SIGNATURE):
        raise XlsxError("encrypted_or_legacy") from None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, EOFError):
        raise XlsxError("invalid_workbook") from None
    if len(infos) > limits.max_entries:
        raise XlsxError("too_many_entries") from None
    names = [info.filename.lower() for info in infos]
    if len(names) != len(set(names)):
        raise XlsxError("invalid_workbook") from None
    if any(info.flag_bits & 0x1 for info in infos):
        raise XlsxError("encrypted_or_legacy") from None
    if any(
        name.rsplit("/", 1)[-1] == "vbaproject.bin"
        or name.startswith("xl/macrosheets/")
        for name in names
    ):
        raise XlsxError("macros_not_allowed") from None
    # zipfile never returns more bytes than declared: a false size does not help
    if sum(info.file_size for info in infos) > limits.max_uncompressed_bytes:
        raise XlsxError("uncompressed_too_large") from None

    parts = [name for name in names if not name.endswith("/")]
    notices = []
    if any(COMMENT_PARTS.fullmatch(name) for name in parts):
        notices.append(Notice("comments_not_read"))
    if any(
        not READ_PARTS.fullmatch(name) and not COMMENT_PARTS.fullmatch(name)
        for name in parts
    ):
        notices.append(Notice("other_parts_not_read"))
    return tuple(notices)


def _run_worker(data: bytes, limits: Limits) -> bytes:
    """@37 CA8 runs the engine with limits, no environment and a timer."""
    command = [
        sys.executable,
        "-I",
        str(WORKER),
        str(limits.max_memory_bytes),
        str(limits.max_seconds),
    ]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
        )
    except OSError:
        raise RuntimeError(ENGINE_MISSING) from None

    timer = threading.Timer(limits.max_seconds, process.kill)
    timer.start()  # before writing: a child that never reads is killed too
    writer = threading.Thread(target=_feed, args=(process, data), daemon=True)
    writer.start()
    try:
        output = process.stdout.read(limits.max_output_bytes + 1)
        if len(output) > limits.max_output_bytes:
            process.kill()
        process.wait()
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()
        writer.join()

    if process.returncode == 2:
        raise RuntimeError(ENGINE_MISSING) from None
    if process.returncode != 0 or len(output) > limits.max_output_bytes:
        raise XlsxError("invalid_workbook") from None
    return output


def _feed(process: subprocess.Popen, data: bytes) -> None:
    # If the child exits without reading stdin, its exit code decides.
    try:
        process.stdin.write(data)
        process.stdin.close()
    except (BrokenPipeError, OSError):
        pass


def _reject_constant(name: str) -> None:
    raise _BadOutput("NaN and infinities are not allowed")


def _parse_output(output: bytes, file: str):
    """@37 CA8 JSON with the exact fields, types and codes of the plan (§2)."""
    payload = json.loads(output.decode("utf-8"), parse_constant=_reject_constant)
    if not isinstance(payload, dict) or set(payload) != {"sheets", "cells", "notices"}:
        raise _BadOutput("unexpected output")
    sheets = payload["sheets"]
    if not isinstance(sheets, list) or not all(isinstance(s, str) for s in sheets):
        raise _BadOutput("unexpected sheets")
    if not isinstance(payload["cells"], list) or not isinstance(
        payload["notices"], list
    ):
        raise _BadOutput("unexpected lists")
    known = set(sheets)
    cells = tuple(_parse_cell(item, file, known) for item in payload["cells"])
    notices = tuple(_parse_notice(item, known) for item in payload["notices"])
    return tuple(sheets), cells, notices


def _parse_cell(item: object, file: str, sheets: set[str]) -> Cell:
    if not isinstance(item, dict) or set(item) != set(CELL_FIELDS):
        raise _BadOutput("unexpected cell")
    value = item["value"]
    if isinstance(value, float) and not math.isfinite(value):
        raise _BadOutput("unexpected value")
    checks = (
        isinstance(item["sheet"], str) and item["sheet"] in sheets,
        isinstance(item["ref"], str) and REF.fullmatch(item["ref"]) is not None,
        isinstance(item["kind"], str) and item["kind"] in KINDS,
        value is None or type(value) in (str, int, float, bool),
        _optional_str(item["formula"]),
        _optional_str(item["number_format"]),
        _optional_str(item["merged_range"]),
        type(item["hidden"]) is bool,
    )
    if not all(checks):
        raise _BadOutput("unexpected cell field")
    return Cell(file=file, **item)


def _parse_notice(item: object, sheets: set[str]) -> Notice:
    if not isinstance(item, dict) or set(item) != set(NOTICE_FIELDS):
        raise _BadOutput("unexpected notice")
    checks = (
        isinstance(item["code"], str) and item["code"] in ENGINE_NOTICES,
        item["sheet"] is None
        or (isinstance(item["sheet"], str) and item["sheet"] in sheets),
        item["ref"] is None
        or (isinstance(item["ref"], str) and REF.fullmatch(item["ref"]) is not None),
    )
    if not all(checks):
        raise _BadOutput("unexpected notice field")
    return Notice(**item)


def _optional_str(value: object) -> bool:
    return value is None or isinstance(value, str)


def _check_counts(
    sheets: tuple[str, ...], cells: tuple[Cell, ...], limits: Limits
) -> None:
    """@37 CA7 count limits on what is delivered."""
    if len(sheets) > limits.max_sheets:
        raise XlsxError("too_many_sheets") from None
    if len(cells) > limits.max_cells:
        raise XlsxError("too_many_cells") from None
    merged = {cell.merged_range for cell in cells if cell.merged_range is not None}
    if len(merged) > limits.max_merged_ranges:
        raise XlsxError("too_many_merged_ranges") from None
    text = sum(
        (len(cell.value) if isinstance(cell.value, str) else 0)
        + (len(cell.formula) if cell.formula is not None else 0)
        for cell in cells
    )
    if text > limits.max_text_chars:
        raise XlsxError("too_much_text") from None
