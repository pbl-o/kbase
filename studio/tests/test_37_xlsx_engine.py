"""Tests de @37: comportamiento propio del motor actual (los "con el motor actual" del plan).

Plan: §1 CA3, CA6, CA7 y CA8; §2 "Motor con openpyxl" y "Cambiar de motor".
Si se cambia de motor, este archivo se rehace; `test_37_xlsx_contract.py` no cambia.
Solo usan `wiki_studio.xlsx_reader` y el programa del subproceso; no importan el motor.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "xlsx"
LINK_TARGET = "https://example.invalid/doc"
LINK_REL = (("rIdLink", "hyperlink", LINK_TARGET, True),)
COMMENTS = (
    '<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    "<authors><author>autor</author></authors><commentList>"
    '<comment ref="{ref}" authorId="0"><text><t>nota</t></text></comment>'
    "</commentList></comments>"
)
HUGE = "A1:XFD1048576"
MiB = 1_048_576


def read(data: bytes, limits=None):
    from wiki_studio.xlsx_reader import Limits, read_workbook

    return read_workbook(data, "libro.xlsx", limits if limits is not None else Limits())


def rejected_code(data: bytes, limits=None) -> str:
    from wiki_studio.xlsx_reader import XlsxError

    with pytest.raises(XlsxError) as caught:
        read(data, limits)
    return caught.value.code


def notices(content) -> list[tuple[str, str | None, str | None]]:
    return [(n.code, n.sheet, n.ref) for n in content.notices]


def test_37_ca3_saved_value_equal_to_link_target(make_xlsx):
    """@37 CA3 con el motor actual, un valor guardado igual al destino del enlace cuenta como faltante."""
    c, r = make_xlsx.cell, make_xlsx.row
    links = (
        '<hyperlinks><hyperlink ref="A1" r:id="rIdLink"/>'
        '<hyperlink ref="A2" location="\'L\'!B9"/>'
        '<hyperlink ref="A3" r:id="rIdLink"/></hyperlinks>'
    )
    data = make_xlsx(
        make_xlsx.sheet(
            "L",
            r(1, c("A1", LINK_TARGET, t="str", f=f'"{LINK_TARGET}"')),
            r(2, c("A2", "'L'!B9", t="str", f="\"'L'!B9\"")),
            r(3, c("A3", "otro texto", t="str", f='"otro texto"')),
            after=links,
            rels=LINK_REL,
        )
    )
    content = read(data)
    cells = {cell.ref: cell for cell in content.cells}
    assert (cells["A1"].kind, cells["A1"].value) == ("formula", None)
    assert (cells["A2"].kind, cells["A2"].value) == ("formula", None)
    assert (cells["A3"].kind, cells["A3"].value) == ("text", "otro texto")
    assert notices(content) == [
        ("hyperlinks_not_read", "L", None),
        ("formula_without_value", "L", "A1"),
        ("formula_without_value", "L", "A2"),
    ]


def test_37_ca6_damaged_comment_and_empty_link_cell(make_xlsx):
    """@37 CA6 con el motor actual: comentario dañado → invalid_workbook; celda vacía con enlace → su destino."""
    c, r = make_xlsx.cell, make_xlsx.row
    rels = (("rIdNote", "comments", "../comments1.xml", False),)
    sheet = make_xlsx.sheet("C", r(1, c("A1", "x", t="inlineStr")), rels=rels)
    good = make_xlsx(sheet, extra_parts={"xl/comments1.xml": COMMENTS.format(ref="A1")})
    assert [cell.value for cell in read(good).cells] == ["x"]
    damaged = make_xlsx(
        sheet, extra_parts={"xl/comments1.xml": "<comments><commentList>"}
    )
    assert rejected_code(damaged) == "invalid_workbook"

    linked = make_xlsx(
        make_xlsx.sheet(
            "E",
            r(1, c("A1", "x", t="inlineStr")),
            after='<hyperlinks><hyperlink ref="C3" r:id="rIdLink"/></hyperlinks>',
            rels=LINK_REL,
        )
    )
    content = read(linked)
    assert [(cell.ref, cell.kind, cell.value) for cell in content.cells] == [
        ("A1", "text", "x"),
        ("C3", "text", LINK_TARGET),
    ]
    assert notices(content) == [("hyperlinks_not_read", "E", None)]


def test_37_ca7_huge_ranges_rejected(make_xlsx):
    """@37 CA7 con el motor actual, enlace, comentario o combinación A1:XFD1048576 → invalid_workbook."""
    from wiki_studio.xlsx_reader import Limits

    small = Limits(max_memory_bytes=128 * MiB, max_seconds=3.0)
    c, r = make_xlsx.cell, make_xlsx.row

    def workbook(ref: str) -> dict[str, bytes]:
        rows = (r(1, c("A1", "x", t="inlineStr")),)
        return {
            "merge": make_xlsx(
                make_xlsx.sheet(
                    "G",
                    *rows,
                    after=f'<mergeCells count="1"><mergeCell ref="{ref}"/></mergeCells>',
                )
            ),
            "link": make_xlsx(
                make_xlsx.sheet(
                    "G",
                    *rows,
                    after=f'<hyperlinks><hyperlink ref="{ref}" r:id="rIdLink"/></hyperlinks>',
                    rels=LINK_REL,
                )
            ),
            "comment": make_xlsx(
                make_xlsx.sheet(
                    "G",
                    *rows,
                    rels=(("rIdNote", "comments", "../comments1.xml", False),),
                ),
                extra_parts={"xl/comments1.xml": COMMENTS.format(ref=ref)},
            ),
        }

    # con los mismos topes chicos, un rango pequeño sí se lee
    for label, data in workbook("A1:B2").items():
        assert read(data, small).cells[0].value == "x", label
    for label, data in workbook(HUGE).items():
        assert rejected_code(data, small) == "invalid_workbook", label


def run_worker(env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    from wiki_studio.xlsx_reader import WORKER, Limits

    limits = Limits()
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(WORKER),
            str(limits.max_memory_bytes),
            str(limits.max_seconds),
        ],
        input=(FIXTURES / "gatos_razas.xlsx").read_bytes(),
        env=env,
        capture_output=True,
        check=False,
        timeout=30,
    )


def test_37_ca8_defusedxml_required():
    """@37 CA8 con OPENPYXL_DEFUSEDXML=False el programa del subproceso sale con código 2 sin leer."""
    control = run_worker({})
    assert control.returncode == 0
    assert set(json.loads(control.stdout)) == {"sheets", "cells", "notices"}

    refused = run_worker({"OPENPYXL_DEFUSEDXML": "False"})
    assert refused.returncode == 2
    assert refused.stdout == b""
