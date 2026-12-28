"""Current xlsx engine, built on openpyxl. The only module that imports it. @37 CA12

`extract(data)` returns the JSON-ready dict described in the plan (§2, "JSON del
motor"). To change engines, replace this module with one that returns the same
dict and passes `tests/test_37_xlsx_contract.py` unchanged (see DEPENDENCIES.md).

Two points outside openpyxl's documented API: `ws._cells` and
`openpyxl.xml.functions.fromstring`. Check them first if a contract test fails
after an upgrade.
"""

from __future__ import annotations

import datetime
import io
import warnings
import zipfile

import openpyxl
from openpyxl.cell.cell import MergedCell
from openpyxl.chartsheet import Chartsheet
from openpyxl.xml.functions import fromstring

# @37 CA8 refuse to run without defusedxml protecting every XML parse
if openpyxl.DEFUSEDXML is not True:
    raise RuntimeError("defusedxml is not active")

HIDDEN_STATES = frozenset({"hidden", "veryHidden"})


def extract(data: bytes) -> dict:
    """@37 CA1–CA10 cells, sheets and notices of an untrusted .xlsx, as plain JSON types."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        formulas = _load(data, data_only=False)
        values = _load(data, data_only=True)
        streamed = _load(data, read_only=True)
    _check_sheet_count(data, formulas.sheetnames)

    cells: list[dict] = []
    notices: list[dict] = []
    for name in formulas.sheetnames:
        sheet = formulas[name]
        if isinstance(sheet, Chartsheet):
            notices.append(_notice("sheet_not_read", name))
            continue
        sheet_cells, sheet_notices = _read_sheet(
            name, sheet, values[name], streamed[name]
        )
        cells += sheet_cells
        notices += sheet_notices
    streamed.close()
    return {"sheets": list(formulas.sheetnames), "cells": cells, "notices": notices}


def _load(data: bytes, **options: bool):
    return openpyxl.load_workbook(io.BytesIO(data), keep_links=False, **options)


def _check_sheet_count(data: bytes, loaded: list[str]) -> None:
    """@37 CA9 openpyxl silently skips a sheet whose part is missing, and every sheet
    of a "strict" workbook: compare with the sheets declared in xl/workbook.xml.
    A workbook stored elsewhere (uncommon) is only rejected if it has no sheets."""
    if not loaded:
        raise ValueError("workbook has no sheets")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if "xl/workbook.xml" not in archive.namelist():
            return
        root = fromstring(archive.read("xl/workbook.xml"))
    declared = sum(
        1
        for element in root
        if _local(element.tag) == "sheets"
        for child in element
        if _local(child.tag) == "sheet"
    )
    if declared != len(loaded):
        raise ValueError("declared sheets do not match the loaded ones")


def _local(tag: object) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _read_sheet(name: str, sheet, value_sheet, streamed_sheet) -> tuple[list, list]:
    top_left = {
        (merged.min_row, merged.min_col): merged.coord
        for merged in sheet.merged_cells.ranges
    }
    hidden_columns = set()
    for dimension in sheet.column_dimensions.values():
        if dimension.hidden and dimension.min is not None and dimension.max is not None:
            hidden_columns.update(range(dimension.min, dimension.max + 1))
    hidden_sheet = sheet.sheet_state in HIDDEN_STATES

    cells: list[dict] = []
    cell_notices: list[tuple[tuple[int, int], dict]] = []
    has_links = rows_hidden = columns_hidden = False
    for (row, column), cell in sorted(
        sheet._cells.items()
    ):  # outside the documented API
        if isinstance(cell, MergedCell):
            continue
        has_links = has_links or cell.hyperlink is not None
        entry = _cell(name, cell, value_sheet._cells.get((row, column)))
        if entry is None:
            continue
        entry["merged_range"] = top_left.get((row, column))
        row_dimension = sheet.row_dimensions.get(row)
        in_hidden_row = bool(row_dimension is not None and row_dimension.hidden)
        in_hidden_column = column in hidden_columns
        rows_hidden = rows_hidden or in_hidden_row
        columns_hidden = columns_hidden or in_hidden_column
        entry["hidden"] = hidden_sheet or in_hidden_row or in_hidden_column
        cells.append(entry)
        if entry["kind"] == "formula":
            cell_notices.append(
                ((row, column), _notice("formula_without_value", name, entry["ref"]))
            )

    if top_left:
        for position, ref in _covered(streamed_sheet, sheet):
            cell_notices.append((position, _notice("covered_by_merge", name, ref)))

    notices = []
    if hidden_sheet and cells:
        notices.append(_notice("hidden_sheet", name))
    if rows_hidden:
        notices.append(_notice("hidden_rows", name))
    if columns_hidden:
        notices.append(_notice("hidden_columns", name))
    if has_links:
        notices.append(_notice("hyperlinks_not_read", name))
    notices += [notice for _, notice in sorted(cell_notices, key=lambda item: item[0])]
    return cells, notices


def _covered(streamed_sheet, sheet) -> list[tuple[tuple[int, int], str]]:
    """@37 CA4 the normal load drops content covered by a merge; the read-only load
    keeps it. `reset_dimensions` so a lying `<dimension>` hides nothing."""
    covered = []
    streamed_sheet.reset_dimensions()
    for row in streamed_sheet.iter_rows():
        for cell in row:
            if not _has_content(getattr(cell, "value", None)):
                continue
            if isinstance(sheet._cells.get((cell.row, cell.column)), MergedCell):
                covered.append(((cell.row, cell.column), cell.coordinate))
    return covered


def _has_content(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _cell(sheet_name: str, cell, value_cell) -> dict | None:
    entry = {
        "sheet": sheet_name,
        "ref": cell.coordinate,
        "kind": "text",
        "value": None,
        "formula": None,
        "number_format": None,
        "merged_range": None,
        "hidden": False,
    }
    if cell.data_type == "f":
        entry["formula"] = _formula_text(cell.value)
        source = value_cell
        if (
            source is None
            or not _has_content(source.value)
            or _is_link_value(cell, source)
        ):
            entry["kind"] = "formula"
            return entry
    else:
        source = cell
        if not _has_content(cell.value):
            return None
    kind, value = _typed(source.data_type, source.value)
    entry["kind"], entry["value"] = kind, value
    if kind in ("number", "date", "duration") and source.number_format != "General":
        entry["number_format"] = source.number_format
    return entry


def _formula_text(value: object) -> str:
    text = value if isinstance(value, str) else getattr(value, "text", "") or ""
    return text if text.startswith("=") else f"={text}"


def _is_link_value(cell, value_cell) -> bool:
    """@37 CA3 openpyxl writes the link target (or location) as the value of a cell
    without one. Does not cover two links on the same cell."""
    link = cell.hyperlink
    if link is None:
        return False
    return value_cell.value in {link.target, link.location} - {None}


def _typed(data_type: str, value: object) -> tuple[str, object]:
    """@37 CA2 kind and JSON value, per the "Tipos" table."""
    if data_type == "e":
        return "error", str(value)
    if isinstance(value, bool):
        return "boolean", value
    if isinstance(value, (int, float)):
        return "number", value
    if isinstance(value, datetime.timedelta):
        return "duration", _duration(value)
    if isinstance(value, datetime.datetime):
        value = value.replace(microsecond=0)
        if value.time() == datetime.time(0):
            return "date", value.date().isoformat()
        return "date", value.isoformat()
    if isinstance(value, datetime.date):
        return "date", value.isoformat()
    if isinstance(value, datetime.time):
        return "date", value.replace(microsecond=0).isoformat()
    return "text", str(value)


def _duration(value: datetime.timedelta) -> str:
    total = int(value.total_seconds())  # truncates toward zero
    sign = "-" if total < 0 else ""
    minutes, seconds = divmod(abs(total), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{sign}{hours}:{minutes:02d}:{seconds:02d}"


def _notice(code: str, sheet: str | None = None, ref: str | None = None) -> dict:
    return {"code": code, "sheet": sheet, "ref": ref}
