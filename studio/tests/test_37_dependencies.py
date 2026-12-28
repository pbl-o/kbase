"""Tests de @37: `DEPENDENCIES.md` coincide con `uv.lock` y `CLAUDE.md` pide revisarlas.

Plan: §1 CA11 y §2 "studio/DEPENDENCIES.md". Solo leen archivos del studio como texto o TOML.
"""

from __future__ import annotations

import datetime
import tomllib
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
HEADER = "| Paquete | Versión | Uso | Última revisión | Resultado |"
CLAUDE_LINE = (
    "- Las dependencias de ejecución requieren mantención y pueden quedar sin soporte: "
    "revisarlas según `DEPENDENCIES.md` una vez al mes, en cada spec y ante un aviso "
    "de seguridad. <!-- @37 CA11 -->"
)


def runtime_packages() -> dict[str, str]:
    """Dependencias de ejecución de wiki-studio en uv.lock, con sus indirectas."""
    packages = {
        p["name"]: p
        for p in tomllib.loads((STUDIO / "uv.lock").read_text("utf-8"))["package"]
    }
    pending = [dep["name"] for dep in packages["wiki-studio"].get("dependencies", [])]
    found: dict[str, str] = {}
    while pending:
        name = pending.pop()
        if name in found:
            continue
        found[name] = packages[name]["version"]
        pending += [dep["name"] for dep in packages[name].get("dependencies", [])]
    return found


def table_rows(text: str) -> list[list[str]]:
    lines = text.splitlines()
    start = lines.index(HEADER)
    assert set(lines[start + 1].replace("|", "").strip()) <= {"-", " "}
    rows: list[list[str]] = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def test_37_ca11_document_matches_lock_and_claude_md():
    """@37 CA11 la tabla tiene exactamente los paquetes de ejecución, su versión y una fecha ISO válida."""
    locked = runtime_packages()
    assert {"defusedxml", "openpyxl"} <= set(locked), locked

    text = (STUDIO / "DEPENDENCIES.md").read_text(encoding="utf-8")
    assert text.splitlines()[:2] == ["# Dependencias de ejecución", "<!-- @37 CA11 -->"]
    rows = table_rows(text)
    assert all(len(row) == 5 for row in rows), rows
    names = [row[0] for row in rows]
    assert len(names) == len(set(names)), names
    assert {row[0]: row[1] for row in rows} == locked
    for name, _version, use, reviewed, result in rows:
        assert use and result, name
        assert datetime.date.fromisoformat(reviewed).isoformat() == reviewed, name

    claude = (STUDIO / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    assert claude.count(CLAUDE_LINE) == 1
    assert [line for line in claude if line.strip()][-1] == CLAUDE_LINE
