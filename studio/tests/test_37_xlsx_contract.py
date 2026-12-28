"""Tests de @37: contrato de `read_workbook`, válido para cualquier motor.

Plan: §1 CA1–CA10 y §2 (Tipos, Errores, Avisos, Aceptación con gatos).
Solo usan `wiki_studio.xlsx_reader` y libros sintéticos de `make_xlsx`; no nombran
ningún motor. Cada lectura lanza un subproceso: varios casos van en un mismo libro.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "xlsx"

# §2 "Errores": el contrato fija el texto exacto de cada código.
EXPECTED_MESSAGES = {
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

NUMBER_FORMATS = (
    "dd-mm-yyyy",  # s=1
    "yyyy-mm-dd hh:mm",  # s=2
    "hh:mm:ss",  # s=3
    "[h]:mm:ss",  # s=4
    "0%",  # s=5
    "0.00",  # s=6
)
LINK_TARGET = "https://example.invalid/doc"
LINK_REL = (("rIdLink", "hyperlink", LINK_TARGET, True),)


def read(data: bytes, filename: str = "libro.xlsx", limits=None):
    from wiki_studio.xlsx_reader import Limits, read_workbook

    return read_workbook(data, filename, limits if limits is not None else Limits())


def rejected(data: bytes, filename: str = "libro.xlsx", limits=None):
    from wiki_studio.xlsx_reader import XlsxError

    with pytest.raises(XlsxError) as caught:
        read(data, filename, limits)
    return caught.value


def by_ref(content, sheet: str) -> dict:
    return {cell.ref: cell for cell in content.cells if cell.sheet == sheet}


def notices(content) -> list[tuple[str, str | None, str | None]]:
    return [(n.code, n.sheet, n.ref) for n in content.notices]


def rows(content) -> list[tuple[str, str]]:
    return [(cell.sheet, cell.ref) for cell in content.cells]


def check_value_types(content) -> None:
    """@37 CA12 los valores son solo str, int, float, bool o None."""
    for cell in content.cells:
        assert type(cell.value) in (str, int, float, bool, type(None)), cell


# --------------------------------------------------------------------------- CA1


def test_37_ca1_text_cells_and_origin(make_xlsx):
    """@37 CA1 una vez cada celda con contenido, con su origen y en orden de hoja, fila y columna."""
    c, r = make_xlsx.cell, make_xlsx.row
    rich = "<r><t>Ho</t></r><r><rPr><b/></rPr><t>la</t></r>"
    data = make_xlsx(
        make_xlsx.sheet(
            "Primera",
            r(
                1,
                c("A1", 0, t="s"),  # sharedStrings
                c("B1", "Hola", t="inlineStr"),
                c("C1", 1, t="s"),  # sharedStrings con formato parcial
                c("J1", t="inlineStr", xml=f"<is>{rich}</is>"),
                c("AA1", "   ", t="inlineStr"),  # solo espacios: no aparece
            ),
            r(2, c("A2", "", t="inlineStr"), c("B2", 2, t="s")),  # vacías
            r(10, c("A10", "fila diez", t="inlineStr")),
        ),
        make_xlsx.sheet("Vacía"),
        make_xlsx.sheet("Segunda", r(1, c("A1", "fin", t="inlineStr"))),
        shared_strings=("Hola", rich, " "),
    )

    content = read(data, "C:\\x\\a.xlsx")
    assert content.file == "a.xlsx"
    assert content.sheets == ("Primera", "Vacía", "Segunda")
    assert rows(content) == [
        ("Primera", "A1"),
        ("Primera", "B1"),
        ("Primera", "C1"),
        ("Primera", "J1"),
        ("Primera", "A10"),
        ("Segunda", "A1"),
    ]
    assert [cell.value for cell in content.cells] == ["Hola"] * 4 + ["fila diez", "fin"]
    for cell in content.cells:
        assert cell.file == "a.xlsx"
        assert cell.kind == "text"
        assert (cell.formula, cell.merged_range, cell.hidden) == (None, None, False)
    assert content.notices == ()

    assert read(data, "/x/a.xlsx") == content


def test_37_ca1_empty_workbook(make_xlsx):
    """@37 CA1 un libro sin celdas con contenido da cells == () y sin error."""
    content = read(make_xlsx(make_xlsx.sheet("Sola")))
    assert (content.sheets, content.cells, content.notices) == (("Sola",), (), ())


# --------------------------------------------------------------------------- CA2


def test_37_ca2_types_and_dates(make_xlsx):
    """@37 CA2 kind y value según la tabla Tipos; fracciones de segundo truncadas; sistema 1904."""
    c, r = make_xlsx.cell, make_xlsx.row
    tenths = 0.4 / 86400  # 0,4 s
    data = make_xlsx(
        make_xlsx.sheet(
            "Tipos",
            r(
                1,
                c("A1", 42),
                c("B1", 1.5, s=6),
                c("C1", 1, t="b"),
                c("D1", 0, t="b"),
                c("E1", "#DIV/0!", t="e"),
                c("F1", 46096, s=1),
                c("G1", 46096.5625, s=2),
                c("H1", repr(46096.5625 + tenths), s=2),
                c("I1", 0.5625, s=3),
                c("J1", 1.5, s=4),
                c("K1", -0.25, s=4),
                c("L1", repr(1.5 + tenths), s=4),
                c("M1", 0.15, s=5),
                c("N1", "2026-03-15T00:00:00", t="d"),
                c("O1", "2026-03-15T14:30:00", t="d"),
                c("P1", "texto", t="inlineStr"),
            ),
        ),
        number_formats=NUMBER_FORMATS,
    )
    content = read(data)
    cells = by_ref(content, "Tipos")
    expected = {
        "A1": ("number", 42, None),
        "B1": ("number", 1.5, "0.00"),
        "C1": ("boolean", True, None),
        "D1": ("boolean", False, None),
        "E1": ("error", "#DIV/0!", None),
        "F1": ("date", "2026-03-15", "dd-mm-yyyy"),
        "G1": ("date", "2026-03-15T13:30:00", "yyyy-mm-dd hh:mm"),
        "H1": ("date", "2026-03-15T13:30:00", "yyyy-mm-dd hh:mm"),
        "I1": ("date", "13:30:00", "hh:mm:ss"),
        "J1": ("duration", "36:00:00", "[h]:mm:ss"),
        "K1": ("duration", "-6:00:00", "[h]:mm:ss"),
        "L1": ("duration", "36:00:00", "[h]:mm:ss"),
        "M1": ("number", 0.15, "0%"),
    }
    for ref, (kind, value, number_format) in expected.items():
        cell = cells[ref]
        assert (cell.kind, cell.value, cell.number_format) == (
            kind,
            value,
            number_format,
        ), ref
        assert type(cell.value) is type(value) or kind == "number", ref
    assert type(cells["A1"].value) in (int, float)
    assert cells["C1"].value is True and cells["D1"].value is False
    assert (cells["N1"].kind, cells["N1"].value) == ("date", "2026-03-15")
    assert (cells["O1"].kind, cells["O1"].value) == ("date", "2026-03-15T14:30:00")
    assert (cells["P1"].kind, cells["P1"].value) == ("text", "texto")
    assert all(cell.formula is None for cell in cells.values())
    check_value_types(content)

    data_1904 = make_xlsx(
        make_xlsx.sheet("Tipos", r(1, c("A1", 44634, s=1))),
        number_formats=NUMBER_FORMATS,
        date1904=True,
    )
    cell = by_ref(read(data_1904), "Tipos")["A1"]
    assert (cell.kind, cell.value, cell.number_format) == (
        "date",
        "2026-03-15",
        "dd-mm-yyyy",
    )


# --------------------------------------------------------------------------- CA3


def test_37_ca3_formulas(make_xlsx):
    """@37 CA3 texto de la fórmula con '='; valor guardado y su tipo; sin valor → None y aviso."""
    c, r = make_xlsx.cell, make_xlsx.row
    shared = '<f t="shared" ref="C1:C3" si="0">A1*2</f>'
    data = make_xlsx(
        make_xlsx.sheet(
            "F",
            r(
                1,
                c("A1", 1),
                c("B1", "x", t="str", f='"x"'),
                c("C1", xml=shared),
                c("D1", "=no es fórmula", t="inlineStr"),
            ),
            r(
                2,
                c("A2", 2),
                c("B2", 10, f="A1*10"),
                c("C2", xml='<f t="shared" si="0"/>'),
            ),
            r(
                3,
                c("A3", f="SUM(A1:A2)"),
                c("B3", 1, t="b", f="TRUE()"),
                c("C3", xml='<f t="shared" si="0"/>'),
            ),
            r(4, c("B4", "#DIV/0!", t="e", f="1/0")),
            r(5, c("B5", "", t="str", f='""')),  # resultado guardado vacío
        )
    )
    content = read(data)
    cells = by_ref(content, "F")
    expected = {
        "B1": ("text", "x", '="x"'),
        "B2": ("number", 10, "=A1*10"),
        "B3": ("boolean", True, "=TRUE()"),
        "B4": ("error", "#DIV/0!", "=1/0"),
        "A3": ("formula", None, "=SUM(A1:A2)"),
        "B5": ("formula", None, '=""'),
        "C1": ("formula", None, "=A1*2"),
        "C2": ("formula", None, "=A2*2"),
        "C3": ("formula", None, "=A3*2"),
        "D1": ("text", "=no es fórmula", None),
    }
    for ref, triple in expected.items():
        cell = cells[ref]
        assert (cell.kind, cell.value, cell.formula) == triple, ref
    assert notices(content) == [
        ("formula_without_value", "F", "C1"),
        ("formula_without_value", "F", "C2"),
        ("formula_without_value", "F", "A3"),
        ("formula_without_value", "F", "C3"),
        ("formula_without_value", "F", "B5"),
    ]
    check_value_types(content)


def test_37_ca3_missing_value_with_hyperlink(make_xlsx):
    """@37 CA3 fórmula sin valor guardado y con enlace: value None y aviso, nunca el destino."""
    c, r = make_xlsx.cell, make_xlsx.row
    links = (
        '<hyperlinks><hyperlink ref="A1" location="\'E\'!B9"/>'
        '<hyperlink ref="A2" r:id="rIdLink"/><hyperlink ref="A3" r:id="rIdLink"/>'
        "</hyperlinks>"
    )
    data = make_xlsx(
        make_xlsx.sheet(
            "E",
            r(1, c("A1", f="1+1")),
            r(2, c("A2", f="2+2")),
            r(3, c("A3", "guardado", t="str", f='"guardado"')),
            after=links,
            rels=LINK_REL,
        )
    )
    content = read(data)
    cells = by_ref(content, "E")
    assert (cells["A1"].kind, cells["A1"].value, cells["A1"].formula) == (
        "formula",
        None,
        "=1+1",
    )
    assert (cells["A2"].kind, cells["A2"].value, cells["A2"].formula) == (
        "formula",
        None,
        "=2+2",
    )
    assert (cells["A3"].kind, cells["A3"].value) == ("text", "guardado")
    assert notices(content) == [
        ("hyperlinks_not_read", "E", None),
        ("formula_without_value", "E", "A1"),
        ("formula_without_value", "E", "A2"),
    ]
    assert LINK_TARGET not in repr(content.cells)
    assert "B9" not in repr(content.cells)


# --------------------------------------------------------------------------- CA4


def test_37_ca4_merged_ranges(make_xlsx):
    """@37 CA4 la superior izquierda lleva merged_range y ninguna otra del rango aparece."""
    c, r = make_xlsx.cell, make_xlsx.row
    merges = '<mergeCells count="2"><mergeCell ref="A2:A5"/><mergeCell ref="C2:D3"/></mergeCells>'
    data = make_xlsx(
        make_xlsx.sheet(
            "M",
            r(1, c("A1", "encabezado", t="inlineStr")),
            r(2, c("A2", "grupo", t="inlineStr"), c("C2", 7)),
            r(3, c("A3"), c("D3")),
            after=merges,
        )
    )
    content = read(data)
    assert rows(content) == [("M", "A1"), ("M", "A2"), ("M", "C2")]
    cells = by_ref(content, "M")
    assert cells["A1"].merged_range is None
    assert cells["A2"].merged_range == "A2:A5"
    assert (cells["C2"].kind, cells["C2"].value, cells["C2"].merged_range) == (
        "number",
        7,
        "C2:D3",
    )
    assert content.notices == ()


def test_37_ca4_covered_content_notice(make_xlsx):
    """@37 CA4 contenido tapado por una combinación: aviso con hoja y posición, sin el contenido."""
    c, r = make_xlsx.cell, make_xlsx.row
    data = make_xlsx(
        make_xlsx.sheet(
            "M",
            r(
                1,
                c("A1", "Título", t="inlineStr"),
                c("B1", "tapado-uno", t="inlineStr"),
                c("D1", "libre", t="inlineStr"),
            ),
            r(2, c("B2", "   ", t="inlineStr"), c("C2", f='CONCAT("tapado","-dos")')),
            r(3, c("A3", "", t="inlineStr")),
            before='<dimension ref="A1"/>',
            after='<mergeCells count="1"><mergeCell ref="A1:C3"/></mergeCells>',
        )
    )
    content = read(data)
    assert rows(content) == [("M", "A1"), ("M", "D1")]
    assert by_ref(content, "M")["A1"].merged_range == "A1:C3"
    assert notices(content) == [
        ("covered_by_merge", "M", "B1"),
        ("covered_by_merge", "M", "C2"),
    ]
    assert "tapado" not in repr(content)


# --------------------------------------------------------------------------- CA5


def test_37_ca5_hidden_content(make_xlsx):
    """@37 CA5 hojas, filas y columnas ocultas (también en grupo): hidden=True y un aviso por tipo y hoja."""
    c, r = make_xlsx.cell, make_xlsx.row
    cols = (
        "<cols>"
        '<col min="2" max="2" width="0" hidden="1" customWidth="1"/>'
        '<col min="3" max="5" width="9" hidden="1" outlineLevel="1"/>'
        "</cols>"
    )
    data = make_xlsx(
        make_xlsx.sheet(
            "Visible",
            r(
                1,
                c("A1", "a la vista", t="inlineStr"),
                c("B1", "columna oculta", t="inlineStr"),
                c("D1", "dentro del grupo", t="inlineStr"),
                c("F1", "también a la vista", t="inlineStr"),
            ),
            r(2, c("A2", "fila oculta", t="inlineStr"), hidden=True),
            r(3, hidden=True),
            before=cols,
        ),
        make_xlsx.sheet(
            "Oculta", r(1, c("A1", "hoja oculta", t="inlineStr")), state="hidden"
        ),
        make_xlsx.sheet(
            "MuyOculta", r(1, c("A1", "muy oculta", t="inlineStr")), state="veryHidden"
        ),
        make_xlsx.sheet("OcultaVacia", state="hidden"),
        make_xlsx.sheet(
            "FilaVacia", r(1, c("A1", "x", t="inlineStr")), r(2, hidden=True)
        ),
    )
    content = read(data)
    assert content.sheets == (
        "Visible",
        "Oculta",
        "MuyOculta",
        "OcultaVacia",
        "FilaVacia",
    )
    hidden = {(cell.sheet, cell.ref): cell.hidden for cell in content.cells}
    assert hidden == {
        ("Visible", "A1"): False,
        ("Visible", "B1"): True,
        ("Visible", "D1"): True,
        ("Visible", "F1"): False,
        ("Visible", "A2"): True,
        ("Oculta", "A1"): True,
        ("MuyOculta", "A1"): True,
        ("FilaVacia", "A1"): False,
    }
    assert notices(content) == [
        ("hidden_rows", "Visible", None),
        ("hidden_columns", "Visible", None),
        ("hidden_sheet", "Oculta", None),
        ("hidden_sheet", "MuyOculta", None),
    ]


# --------------------------------------------------------------------------- CA6

COMMENTS = (
    '<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    "<authors><author>autor</author></authors><commentList>"
    '<comment ref="A1" authorId="0"><text><t>nota del comentario</t></text></comment>'
    "</commentList></comments>"
)
NEUTRAL_PARTS = {
    "docProps/app.xml": "<Properties/>",
    "xl/theme/theme1.xml": "<a:theme xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main'/>",
    "xl/calcChain.xml": "<calcChain/>",
    "xl/tables/table1.xml": "<table/>",
    "xl/printerSettings/printerSettings1.bin": b"\x00\x01",
    "xl/drawings/vmlDrawing1.vml": "<xml/>",
}


def test_37_ca6_unread_parts_and_notice_order(make_xlsx):
    """@37 CA6 las celdas se entregan igual; un aviso por tipo de parte, en el orden de §2."""
    c, r = make_xlsx.cell, make_xlsx.row
    links = (
        '<hyperlinks><hyperlink ref="A1" location="\'Otra\'!A1"/>'
        '<hyperlink ref="B1" r:id="rIdLink"/></hyperlinks>'
    )
    data = make_xlsx(
        make_xlsx.sheet(
            "Datos",
            r(
                1,
                c("A1", "uno", t="inlineStr"),
                c("B1", "dos", t="inlineStr"),
                c("C1", f="1+1"),
            ),
            after=links,
            rels=(*LINK_REL, ("rIdNote", "comments", "../comments1.xml", False)),
        ),
        make_xlsx.sheet("Gráfico", chart=True),
        make_xlsx.sheet("Otra", r(1, c("A1", "tres", t="inlineStr"), hidden=True)),
        extra_parts={
            **NEUTRAL_PARTS,
            "xl/comments1.xml": COMMENTS,
            "xl/media/image1.png": b"\x89PNG\r\n\x1a\n",
            "xl/drawings/drawing1.xml": "<xdr:wsDr xmlns:xdr='urn:x'/>",
            "xl/charts/chart1.xml": "<c:chartSpace xmlns:c='urn:x'/>",
        },
    )
    content = read(data)
    assert content.sheets == ("Datos", "Gráfico", "Otra")
    assert [(cell.sheet, cell.ref, cell.value) for cell in content.cells] == [
        ("Datos", "A1", "uno"),
        ("Datos", "B1", "dos"),
        ("Datos", "C1", None),
        ("Otra", "A1", "tres"),
    ]
    assert notices(content) == [
        ("comments_not_read", None, None),
        ("other_parts_not_read", None, None),
        ("hyperlinks_not_read", "Datos", None),
        ("formula_without_value", "Datos", "C1"),
        ("sheet_not_read", "Gráfico", None),
        ("hidden_rows", "Otra", None),
    ]
    assert "nota del comentario" not in repr(content)

    threaded = make_xlsx(
        make_xlsx.sheet("Datos", r(1, c("A1", "uno", t="inlineStr"))),
        extra_parts={
            **NEUTRAL_PARTS,
            "xl/threadedComments/threadedComment1.xml": "<x/>",
        },
    )
    assert notices(read(threaded)) == [("comments_not_read", None, None)]

    neutral = make_xlsx(
        make_xlsx.sheet("Datos", r(1, c("A1", "uno", t="inlineStr"))),
        extra_parts=NEUTRAL_PARTS,
    )
    assert read(neutral).notices == ()


# --------------------------------------------------------------------------- CA7


def test_37_ca7_count_limits_and_far_cell(make_xlsx):
    """@37 CA7 cada límite de conteo: igual se lee, uno más lanza su código; celda en XFD1048576."""
    from wiki_studio.xlsx_reader import Limits

    c, r = make_xlsx.cell, make_xlsx.row
    merges = '<mergeCells count="2"><mergeCell ref="B1:C1"/><mergeCell ref="A2:A3"/></mergeCells>'
    data = make_xlsx(
        make_xlsx.sheet(
            "Uno",
            r(1, c("A1", "abc", t="inlineStr"), c("B1", "de", t="inlineStr")),
            r(2, c("A2", "f", t="inlineStr")),
            after=merges,
        ),
        make_xlsx.sheet("Dos", r(1, c("A1", "gh", t="inlineStr"))),
    )
    # 2 hojas, 4 celdas, 2 rangos combinados, 8 caracteres de texto
    exact = {
        "max_sheets": 2,
        "max_cells": 4,
        "max_merged_ranges": 2,
        "max_text_chars": 8,
    }
    content = read(data, limits=Limits(**exact))
    assert len(content.cells) == 4

    codes = {
        "max_sheets": "too_many_sheets",
        "max_cells": "too_many_cells",
        "max_merged_ranges": "too_many_merged_ranges",
        "max_text_chars": "too_much_text",
    }
    for field, code in codes.items():
        error = rejected(data, limits=Limits(**{**exact, field: exact[field] - 1}))
        assert error.code == code, field

    # una fórmula compartida suma su texto por cada celda que la usa
    shared = make_xlsx(
        make_xlsx.sheet(
            "S",
            r(1, c("B1", xml='<f t="shared" ref="B1:B3" si="0">A1*2</f>')),
            r(2, c("B2", xml='<f t="shared" si="0"/>')),
            r(3, c("B3", xml='<f t="shared" si="0"/>')),
        )
    )
    total = 3 * len("=A1*2")
    content = read(shared, limits=Limits(max_text_chars=total))
    assert sum(len(cell.formula) for cell in content.cells) == total
    assert (
        rejected(shared, limits=Limits(max_text_chars=total - 1)).code
        == "too_much_text"
    )

    far = make_xlsx(
        make_xlsx.sheet("Lejos", r(1048576, c("XFD1048576", "lejos", t="inlineStr")))
    )
    content = read(far)
    assert [(cell.ref, cell.value) for cell in content.cells] == [
        ("XFD1048576", "lejos")
    ]


# --------------------------------------------------------------------------- CA9

SECRET_NAME = "nombre-secreto"
SECRET_SHEET = "HojaSecreta"
SECRET_TEXT = "contenido-secreto"


def check_fixed_error(error, code: str) -> None:
    from wiki_studio.xlsx_reader import ERROR_MESSAGES

    assert error.code == code
    assert str(error) == ERROR_MESSAGES[code]
    shown = f"{error} {error!r} {error.args!r}"
    for secret in (SECRET_NAME, SECRET_SHEET, SECRET_TEXT, "/", "\\"):
        assert secret not in shown.replace(ERROR_MESSAGES[code], ""), (code, secret)
    assert error.__cause__ is None, code
    assert error.__suppress_context__ is True, code


def test_37_ca9_rejected_files_fixed_messages(make_xlsx):
    """@37 CA9 cada archivo no aceptado da su código y mensaje fijo, sin nombre, ruta, hoja ni contenido."""
    from wiki_studio.xlsx_reader import ERROR_MESSAGES

    assert ERROR_MESSAGES == EXPECTED_MESSAGES

    c, r = make_xlsx.cell, make_xlsx.row
    base_sheet = make_xlsx.sheet(
        SECRET_SHEET, r(1, c("A1", SECRET_TEXT, t="inlineStr"))
    )
    base = make_xlsx(base_sheet)
    name = f"/datos/{SECRET_NAME}"

    # control: el libro base se lee, también con la extensión en mayúsculas
    content = read(base, f"{name}.XLSX")
    assert content.file == f"{SECRET_NAME}.XLSX"
    assert [cell.value for cell in content.cells] == [SECRET_TEXT]

    entity_strings = (
        '<?xml version="1.0"?><!DOCTYPE sst [<!ENTITY e "' + SECRET_TEXT + '">]>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>&e;</t></si></sst>"
    )
    not_excel = io.BytesIO()
    with zipfile.ZipFile(not_excel, "w") as archive:
        archive.writestr("nota.txt", SECRET_TEXT)

    cases = [
        ("otra extensión", base, f"{name}.csv", "unsupported_extension"),
        ("sin extensión", base, name, "unsupported_extension"),
        (".xlsm", base, f"{name}.xlsm", "macros_not_allowed"),
        (
            "vbaProject.bin",
            make_xlsx(base_sheet, extra_parts={"xl/vbaProject.bin": b"\x00"}),
            f"{name}.xlsx",
            "macros_not_allowed",
        ),
        (
            "macrosheets",
            make_xlsx(base_sheet, extra_parts={"xl/macrosheets/sheet1.xml": "<x/>"}),
            f"{name}.xlsx",
            "macros_not_allowed",
        ),
        (
            ".xls renombrado",
            bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 512,
            f"{name}.xlsx",
            "encrypted_or_legacy",
        ),
        (
            "entrada cifrada",
            make_xlsx(base_sheet, encrypted_part="xl/worksheets/sheet1.xml"),
            f"{name}.xlsx",
            "encrypted_or_legacy",
        ),
        ("zip truncado", base[: len(base) // 2], f"{name}.xlsx", "invalid_workbook"),
        (
            "entrada repetida",
            make_xlsx(base_sheet, duplicate_part="xl/styles.xml"),
            f"{name}.xlsx",
            "invalid_workbook",
        ),
        (
            "XML mal formado",
            make_xlsx(
                base_sheet,
                extra_parts={
                    "xl/worksheets/sheet1.xml": f"<worksheet><sheetData>{SECRET_TEXT}"
                },
            ),
            f"{name}.xlsx",
            "invalid_workbook",
        ),
        (
            "entidades XML",
            make_xlsx(
                make_xlsx.sheet(SECRET_SHEET, r(1, c("A1", 0, t="s"))),
                shared_strings=("x",),
                extra_parts={"xl/sharedStrings.xml": entity_strings},
            ),
            f"{name}.xlsx",
            "invalid_workbook",
        ),
        (
            "zip que no es Excel",
            not_excel.getvalue(),
            f"{name}.xlsx",
            "invalid_workbook",
        ),
        ("no es zip", SECRET_TEXT.encode() * 10, f"{name}.xlsx", "invalid_workbook"),
        (
            "strict",
            make_xlsx(base_sheet, strict=True),
            f"{name}.xlsx",
            "invalid_workbook",
        ),
    ]
    for label, data, filename, code in cases:
        error = rejected(data, filename)
        assert error.code == code, label
        check_fixed_error(error, code)


def test_37_ca9_missing_sheet_part(make_xlsx):
    """@37 CA9 libro de dos hojas al que le falta la parte de una → invalid_workbook."""
    c, r = make_xlsx.cell, make_xlsx.row
    sheets = (
        make_xlsx.sheet(SECRET_SHEET, r(1, c("A1", SECRET_TEXT, t="inlineStr"))),
        make_xlsx.sheet("Segunda", r(1, c("A1", "dos", t="inlineStr"))),
    )
    assert read(make_xlsx(*sheets)).sheets == (SECRET_SHEET, "Segunda")

    for missing in ("xl/worksheets/sheet2.xml", "xl/worksheets/sheet1.xml"):
        error = rejected(
            make_xlsx(*sheets, omit_parts=(missing,)), f"{SECRET_NAME}.xlsx"
        )
        check_fixed_error(error, "invalid_workbook")

    only = make_xlsx(sheets[0], omit_parts=("xl/worksheets/sheet1.xml",))
    check_fixed_error(rejected(only, f"{SECRET_NAME}.xlsx"), "invalid_workbook")


# --------------------------------------------------------------------------- CA10

CAT_HASHES = {
    "gatos_control.md": "27e305d86f60cca91ff7aba89c45ce736b755ee2c981a56089434ce863b96f02",
    "gatos_cuidados.xlsx": "c1b89ab9ac53451d3c2c868a0e3100666cb2a2fb787163c5393efd23f3033293",
    "gatos_preguntas.xlsx": "ae1f311493383d0f28ab2535e2468dd528211580311adab91f9c7ea75d9f5664",
    "gatos_razas.xlsx": "802d370c1144aa4b11815c17aeba5f0e8f2dbb3715f8c17787b1c6eb334c082a",
}
RAZAS = "Razas de Gatos"
COMIDA = "Alimentación"
SALUD = "Salud"
NOTAS = "Notas"
PREGUNTAS = "Preguntas Frecuentes"

# Los 15 datos de gatos_control.md §1: (archivo, hoja, celda) → (kind, value)
CAT_DATA = {
    ("gatos_razas.xlsx", RAZAS, "A2"): ("text", "Siamés"),
    ("gatos_razas.xlsx", RAZAS, "D3"): ("text", "6.0 - 9.5"),
    ("gatos_razas.xlsx", RAZAS, "B6"): (
        "text",
        "Seal, blue, chocolate, lilac (patrones colorpoint, mitted, bicolor)",
    ),
    ("gatos_razas.xlsx", RAZAS, "A15"): ("text", "Sagrado de Birmania"),
    ("gatos_cuidados.xlsx", COMIDA, "D5"): ("number", 120),
    ("gatos_cuidados.xlsx", COMIDA, "C10"): ("number", 4),
    ("gatos_cuidados.xlsx", COMIDA, "D18"): ("formula", None),
    ("gatos_cuidados.xlsx", SALUD, "B5"): ("text", "Vacuna triple felina"),
    ("gatos_cuidados.xlsx", SALUD, "C5"): ("date", "2026-03-15"),
    ("gatos_cuidados.xlsx", SALUD, "D6"): ("number", 2),
    ("gatos_cuidados.xlsx", NOTAS, "A6"): (
        "text",
        "Nunca administrar paracetamol ni ibuprofeno humano a los felinos.",
    ),
    ("gatos_cuidados.xlsx", NOTAS, "B12"): (
        "text",
        "Revisar las uñas cada quince días para evitar que se encarnen.",
    ),
    ("gatos_preguntas.xlsx", PREGUNTAS, "A2"): ("text", "Características de Razas"),
    ("gatos_preguntas.xlsx", PREGUNTAS, "B2"): (
        "text",
        "¿Cuál es el peso adulto habitual de un gato Maine Coon?",
    ),
    ("gatos_preguntas.xlsx", PREGUNTAS, "C10"): (
        "text",
        "Recibió la vacuna triple felina el 15 de marzo de 2026.",
    ),
}
CAT_SHEETS = {
    "gatos_razas.xlsx": (RAZAS,),
    "gatos_cuidados.xlsx": (COMIDA, SALUD, NOTAS),
    "gatos_preguntas.xlsx": (PREGUNTAS,),
}
CAT_ABSENT = {
    "gatos_razas.xlsx": {(RAZAS, "D8"), (RAZAS, "B11")},
    "gatos_preguntas.xlsx": {(PREGUNTAS, "C5"), (PREGUNTAS, "C9")},
}
CAT_EMPTY_ROWS = {COMIDA: {8, 13}, SALUD: {9, 14}}
CAT_MERGES = {
    "gatos_razas.xlsx": set(),
    "gatos_cuidados.xlsx": {(COMIDA, "A1", "A1:E1"), (SALUD, "A1", "A1:E1")},
    "gatos_preguntas.xlsx": {
        (PREGUNTAS, "A2", "A2:A5"),
        (PREGUNTAS, "A6", "A6:A9"),
        (PREGUNTAS, "A10", "A10:A12"),
        (PREGUNTAS, "A13", "A13:A14"),
    },
}
CAT_NOTICES = {
    "gatos_razas.xlsx": [],
    "gatos_cuidados.xlsx": [
        ("formula_without_value", COMIDA, "C18"),
        ("formula_without_value", COMIDA, "D18"),
    ],
    "gatos_preguntas.xlsx": [],
}


def row_number(ref: str) -> int:
    return int(ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))


def test_37_ca10_cat_workbooks():
    """@37 CA10 los tres Excel de gatos cumplen los datos de "Aceptación con gatos" (§2)."""
    for name, digest in CAT_HASHES.items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == digest, (
            name
        )

    contents = {name: read((FIXTURES / name).read_bytes(), name) for name in CAT_SHEETS}
    for name, content in contents.items():
        assert content.file == name
        assert content.sheets == CAT_SHEETS[name], name
        assert len(set(rows(content))) == len(content.cells), name
        assert notices(content) == CAT_NOTICES[name], name
        merges = {
            (cell.sheet, cell.ref, cell.merged_range)
            for cell in content.cells
            if cell.merged_range is not None
        }
        assert merges == CAT_MERGES[name], name
        assert set(rows(content)).isdisjoint(CAT_ABSENT.get(name, set())), name
        check_value_types(content)

    for (name, sheet, ref), (kind, value) in CAT_DATA.items():
        cell = by_ref(contents[name], sheet)[ref]
        assert (cell.kind, cell.value) == (kind, value), (name, sheet, ref)
        assert cell.file == name

    care = contents["gatos_cuidados.xlsx"]
    total = by_ref(care, COMIDA)["D18"]
    assert (total.formula, total.value) == ("=SUM(D4:D17)", None)
    for sheet, empty in CAT_EMPTY_ROWS.items():
        used = {row_number(cell.ref) for cell in care.cells if cell.sheet == sheet}
        assert used.isdisjoint(empty), sheet
    assert len(by_ref(care, NOTAS)) == 10

    faq = by_ref(contents["gatos_preguntas.xlsx"], PREGUNTAS)
    assert faq["C3"].value == (
        "El gato Persa es de tamaño gigante y supera fácilmente los 12 kg en la adultez."
    )
