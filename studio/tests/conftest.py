"""Fixtures compartidas de los tests del studio. @36 CA6 · @37 CA1–CA9"""

from __future__ import annotations

import io
import socket
import warnings
import zipfile
from xml.sax.saxutils import escape, quoteattr

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """@36 CA6 Toda conexión o resolución de nombres falla dentro de los tests."""

    def blocked(*args: object, **kwargs: object) -> None:
        raise RuntimeError("network blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


# --------------------------------------------------------------------------- @37 make_xlsx

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
STRICT_MAIN = "http://purl.oclc.org/ooxml/spreadsheetml/main"
STRICT_REL = "http://purl.oclc.org/ooxml/officeDocument/relationships"
CT_PREFIX = "application/vnd.openxmlformats-officedocument.spreadsheetml"


class XlsxFactory:
    """@37 CA1–CA9 Arma un `.xlsx` sintético con `zipfile` y XML escrito a mano.

    No usa ningún motor de Excel: así los tests de contrato sirven para cualquier motor.
    """

    @staticmethod
    def cell(
        ref: str,
        value: object = None,
        *,
        t: str | None = None,
        s: int | None = None,
        f: str | None = None,
        xml: str | None = None,
    ) -> str:
        """Una celda `<c>`. `xml` reemplaza el contenido interno (fórmulas compartidas,
        texto con formato). Con `t="inlineStr"`, `value` es el texto de la celda."""
        attrs = f"r={quoteattr(ref)}"
        if t is not None:
            attrs += f" t={quoteattr(t)}"
        if s is not None:
            attrs += f' s="{s}"'
        if xml is not None:
            inner = xml
        else:
            inner = f"<f>{escape(f)}</f>" if f is not None else ""
            if t == "inlineStr":
                inner += f'<is><t xml:space="preserve">{escape(str(value))}</t></is>'
            elif value is not None:
                inner += f"<v>{escape(str(value))}</v>"
        return f"<c {attrs}>{inner}</c>"

    @staticmethod
    def row(number: int, *cells: str, hidden: bool = False) -> str:
        extra = ' hidden="1"' if hidden else ""
        return f'<row r="{number}"{extra}>{"".join(cells)}</row>'

    @staticmethod
    def sheet(
        name: str,
        *rows: str,
        state: str | None = None,
        before: str = "",
        after: str = "",
        rels: tuple[tuple[str, str, str, bool], ...] = (),
        chart: bool = False,
    ) -> dict:
        """Hoja: `before` va antes de `<sheetData>` (dimension, cols), `after` después
        (mergeCells, hyperlinks). `rels`: (id, tipo, destino, externo). `chart=True`
        arma una hoja de gráfico sin filas."""
        return {
            "name": name,
            "rows": "".join(rows),
            "state": state,
            "before": before,
            "after": after,
            "rels": rels,
            "chart": chart,
        }

    def __call__(
        self,
        *sheets: dict,
        shared_strings: tuple[str, ...] = (),
        number_formats: tuple[str, ...] = (),
        date1904: bool = False,
        extra_parts: dict[str, bytes | str] | None = None,
        omit_parts: tuple[str, ...] = (),
        duplicate_part: str | None = None,
        encrypted_part: str | None = None,
        strict: bool = False,
        compression: int = zipfile.ZIP_DEFLATED,
    ) -> bytes:
        """Bytes del libro.

        - `shared_strings`: textos de `sharedStrings.xml`; uno que empieza con `<` se
          usa tal cual como contenido de `<si>` (texto con formato parcial).
        - `number_formats`: el formato `i` queda en el estilo `s=i+1`; `s=0` es General.
        - `omit_parts`, `duplicate_part`, `encrypted_part`, `strict`: archivos dañados.
        """
        sheets = sheets or (self.sheet("Hoja1"),)
        parts: dict[str, str | bytes] = {}
        overrides = [("/xl/workbook.xml", f"{CT_PREFIX}.sheet.main+xml")]
        wb_rels: list[tuple[str, str, str, bool]] = []
        entries = []
        for index, sh in enumerate(sheets, start=1):
            rid = f"rId{index}"
            state = f" state={quoteattr(sh['state'])}" if sh["state"] else ""
            entries.append(
                f'<sheet name={quoteattr(sh["name"])} sheetId="{index}"{state} r:id="{rid}"/>'
            )
            folder = "chartsheets" if sh["chart"] else "worksheets"
            path = f"xl/{folder}/sheet{index}.xml"
            if sh["chart"]:
                kind = "chartsheet"
                parts[path] = (
                    f'<chartsheet xmlns="{NS_MAIN}" xmlns:r="{NS_REL}"><sheetPr/>'
                    '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
                    "</chartsheet>"
                )
            else:
                kind = "worksheet"
                parts[path] = (
                    f'<worksheet xmlns="{NS_MAIN}" xmlns:r="{NS_REL}">{sh["before"]}'
                    f"<sheetData>{sh['rows']}</sheetData>{sh['after']}</worksheet>"
                )
            overrides.append((f"/{path}", f"{CT_PREFIX}.{kind}+xml"))
            wb_rels.append((rid, kind, f"{folder}/sheet{index}.xml", False))
            if (
                sh["rels"] or sh["chart"]
            ):  # openpyxl exige el .rels de una hoja de gráfico
                parts[f"xl/{folder}/_rels/sheet{index}.xml.rels"] = _rels(sh["rels"])

        wb_rels.append(("rIdStyles", "styles", "styles.xml", False))
        overrides.append(("/xl/styles.xml", f"{CT_PREFIX}.styles+xml"))
        parts["xl/styles.xml"] = _styles(number_formats)
        if shared_strings:
            wb_rels.append(("rIdStrings", "sharedStrings", "sharedStrings.xml", False))
            overrides.append(
                ("/xl/sharedStrings.xml", f"{CT_PREFIX}.sharedStrings+xml")
            )
            items = "".join(
                f"<si>{text}</si>"
                if text.startswith("<")
                else f'<si><t xml:space="preserve">{escape(text)}</t></si>'
                for text in shared_strings
            )
            parts["xl/sharedStrings.xml"] = (
                f'<sst xmlns="{NS_MAIN}" count="{len(shared_strings)}" '
                f'uniqueCount="{len(shared_strings)}">{items}</sst>'
            )

        pr = '<workbookPr date1904="1"/>' if date1904 else "<workbookPr/>"
        parts["xl/workbook.xml"] = (
            f'<workbook xmlns="{NS_MAIN}" xmlns:r="{NS_REL}">{pr}'
            f"<sheets>{''.join(entries)}</sheets></workbook>"
        )
        parts["xl/_rels/workbook.xml.rels"] = _rels(tuple(wb_rels))
        parts["_rels/.rels"] = (
            f'<Relationships xmlns="{NS_PKG}"><Relationship Id="rId1" '
            f'Type="{NS_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        )
        defaults = (
            ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
            ("xml", "application/xml"),
            ("png", "image/png"),
            ("vml", "application/vnd.openxmlformats-officedocument.vmlDrawing"),
            ("bin", "application/octet-stream"),
        )
        parts["[Content_Types].xml"] = (
            f'<Types xmlns="{NS_CT}">'
            + "".join(
                f'<Default Extension="{e}" ContentType="{t}"/>' for e, t in defaults
            )
            + "".join(
                f'<Override PartName="{p}" ContentType="{t}"/>' for p, t in overrides
            )
            + "</Types>"
        )
        if strict:
            for name, text in parts.items():
                if isinstance(text, str):
                    text = text.replace(NS_MAIN, STRICT_MAIN)
                    parts[name] = text.replace(NS_REL, STRICT_REL)
        parts.update(extra_parts or {})
        for name in omit_parts:
            parts.pop(name)

        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # entrada repetida a propósito
            with zipfile.ZipFile(buffer, "w", compression) as archive:
                for name, content in parts.items():
                    archive.writestr(name, content)
                if duplicate_part is not None:
                    archive.writestr(duplicate_part, parts[duplicate_part])
        data = buffer.getvalue()
        if encrypted_part is not None:
            data = _flag_encrypted(data, encrypted_part)
        return data


def _rels(rels: tuple[tuple[str, str, str, bool], ...]) -> str:
    items = "".join(
        f'<Relationship Id="{rid}" Type="{NS_REL}/{kind}" Target={quoteattr(target)}'
        + (' TargetMode="External"' if external else "")
        + "/>"
        for rid, kind, target, external in rels
    )
    return f'<Relationships xmlns="{NS_PKG}">{items}</Relationships>'


def _styles(number_formats: tuple[str, ...]) -> str:
    fmts = "".join(
        f'<numFmt numFmtId="{164 + i}" formatCode={quoteattr(code)}/>'
        for i, code in enumerate(number_formats)
    )
    xfs = '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>' + "".join(
        f'<xf numFmtId="{164 + i}" fontId="0" fillId="0" borderId="0" xfId="0" '
        'applyNumberFormat="1"/>'
        for i in range(len(number_formats))
    )
    num_fmts = (
        f'<numFmts count="{len(number_formats)}">{fmts}</numFmts>' if fmts else ""
    )
    return (
        f'<styleSheet xmlns="{NS_MAIN}">{num_fmts}'
        '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        f'<cellXfs count="{len(number_formats) + 1}">{xfs}</cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )


def _flag_encrypted(data: bytes, name: str) -> bytes:
    """Marca la entrada `name` como cifrada (bit 0 de las banderas) en el zip."""
    buffer = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        offset = archive.getinfo(name).header_offset
    buffer[offset + 6] |= 1
    encoded = name.encode()
    position = buffer.find(b"PK\x01\x02")
    while position != -1:
        length = int.from_bytes(buffer[position + 28 : position + 30], "little")
        if bytes(buffer[position + 46 : position + 46 + length]) == encoded:
            buffer[position + 8] |= 1
        position = buffer.find(b"PK\x01\x02", position + 4)
    return bytes(buffer)


@pytest.fixture
def make_xlsx() -> XlsxFactory:
    """@37 CA1–CA9 Fábrica de libros sintéticos: `make_xlsx(make_xlsx.sheet(...))`."""
    return XlsxFactory()
