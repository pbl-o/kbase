"""Tests de @36: límites del studio (imports permitidos y red bloqueada).

Las rutas son relativas a la raíz del studio, que puede ser una copia con
cualquier nombre. Los archivos se analizan con `ast`, sin ejecutarlos.
"""

from __future__ import annotations

import ast
import os
import socket
import sys
from pathlib import Path

import pytest

STUDIO = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {
    ".venv",
    "node_modules",
    ".next",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
}
ALLOWED = frozenset(sys.stdlib_module_names) | {"wiki_studio"}
ALLOWED_IN_TESTS = ALLOWED | {"pytest"}
# @37 CA12 el motor de Excel es el único archivo que puede importar openpyxl
ENGINE = "wiki_studio/xlsx_engine.py"
ALLOWED_BY_FILE = {ENGINE: ALLOWED | {"openpyxl"}}


def python_files() -> list[str]:
    """Rutas de los `.py` del studio, relativas a su raíz."""
    found: list[str] = []
    for folder, dirs, files in os.walk(STUDIO):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        found += [
            (Path(folder) / name).relative_to(STUDIO).as_posix()
            for name in files
            if name.endswith(".py")
        ]
    return sorted(found)


def foreign_imports(source: str, allowed: frozenset[str]) -> set[str]:
    """@36 CA4 Nombres raíz importados que no están en `allowed`; omite los relativos."""
    roots: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots - allowed


def test_36_ca4_studio_imports_only_allowed():
    """@36 CA4 el studio importa solo stdlib, wiki_studio y, en tests/, pytest."""
    files = python_files()
    for expected in ("wiki_studio/roles.py", "tests/test_36_boundaries.py"):
        assert expected in files, files

    offenders: dict[str, set[str]] = {}
    for rel in files:
        default = ALLOWED_IN_TESTS if rel.startswith("tests/") else ALLOWED
        allowed = ALLOWED_BY_FILE.get(rel, default)
        found = foreign_imports((STUDIO / rel).read_text(encoding="utf-8"), allowed)
        if found:
            offenders[rel] = found
    assert offenders == {}


def test_36_ca4_foreign_imports_detected():
    """@36 CA4 la revisión detecta imports de la app y de terceros, también anidados."""
    assert foreign_imports("from repos import ROLES\n", ALLOWED) == {"repos"}
    assert foreign_imports("import server.gateway\n", ALLOWED) == {"server"}
    nested = "def f():\n    import json, fastapi\n"
    assert foreign_imports(nested, ALLOWED) == {"fastapi"}

    # pytest solo vale dentro de tests/
    assert foreign_imports("import pytest\n", ALLOWED) == {"pytest"}
    assert foreign_imports("import pytest\n", ALLOWED_IN_TESTS) == set()

    own = "import os.path\nfrom wiki_studio.roles import ROLES\nfrom . import roles\n"
    assert foreign_imports(own, ALLOWED) == set()


def test_36_ca6_network_blocked():
    """@36 CA6 conectarse o resolver un nombre lanza RuntimeError sin salir a la red."""
    with socket.socket() as sock:
        attempts = (
            lambda: socket.create_connection(("127.0.0.1", 9)),
            lambda: sock.connect(("127.0.0.1", 9)),
            lambda: sock.connect_ex(("127.0.0.1", 9)),
            lambda: socket.getaddrinfo("example.invalid", 80),
        )
        for attempt in attempts:
            with pytest.raises(RuntimeError) as blocked:
                attempt()
            assert str(blocked.value) == "network blocked in tests"


def test_37_ca12_openpyxl_only_in_engine():
    """@37 CA12 openpyxl solo en wiki_studio/xlsx_engine.py, ni en los tests; el código no nombra el tema."""
    assert ALLOWED_BY_FILE == {ENGINE: ALLOWED | {"openpyxl"}}
    files = python_files()
    for expected in (
        ENGINE,
        "wiki_studio/xlsx_reader.py",
        "wiki_studio/xlsx_worker.py",
    ):
        assert expected in files, files

    importers = {
        rel
        for rel in files
        if "openpyxl"
        in foreign_imports((STUDIO / rel).read_text(encoding="utf-8"), ALLOWED)
    }
    assert importers == {ENGINE}
    assert foreign_imports("import openpyxl\n", ALLOWED_IN_TESTS) == {"openpyxl"}
    assert foreign_imports("from openpyxl import load_workbook\n", ALLOWED) == {
        "openpyxl"
    }

    for rel in files:
        if rel.startswith("wiki_studio/"):
            source = (STUDIO / rel).read_text(encoding="utf-8").lower()
            for word in ("gato", "felin", "raza"):
                assert word not in source, (rel, word)
