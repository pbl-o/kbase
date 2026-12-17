"""Tests de @36: los tests del studio pasan con la carpeta copiada sola.

Copian el studio a `tmp_path` y corren pytest ahí, con el intérprete del studio y
un entorno mínimo. Este archivo se excluye de la corrida para no llamarse a sí mismo.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
NOT_COPIED = (".venv", "__pycache__", ".ruff_cache", ".pytest_cache", ".env")

ESCAPING_TEST = '''"""Test agregado solo a la copia."""

from pathlib import Path


def test_reads_the_app():
    root = Path(__file__).resolve().parents[2]
    assert (root / "server" / "repos.py").read_text(encoding="utf-8")
'''


def copy_studio(tmp_path: Path) -> Path:
    """Copia el studio a una carpeta con otro nombre, sola dentro de `tmp_path`."""
    assert list(tmp_path.iterdir()) == []
    copy = tmp_path / "isolated-copy"
    # symlinks=True: un enlace relativo hacia fuera queda roto, no se copia su contenido
    shutil.copytree(
        STUDIO, copy, symlinks=True, ignore=shutil.ignore_patterns(*NOT_COPIED)
    )
    assert not (copy / ".venv").exists()
    return copy


def run_pytest(copy: Path, target: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            "pyproject.toml",
            "--rootdir=.",
            "-p",
            "no:cacheprovider",
            f"--ignore=tests/{Path(__file__).name}",
            target,
        ],
        cwd=copy,
        env={"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_36_ca5_tests_pass_in_isolated_copy(tmp_path):
    """@36 CA5 la copia sola pasa sus tests, sin saltarse ninguno."""
    res = run_pytest(copy_studio(tmp_path), "tests")
    output = res.stdout + res.stderr

    assert res.returncode == 0, output
    for name in ("tests/test_36_roles.py", "tests/test_36_boundaries.py"):
        assert name in output, output
    for word in ("skipped", "xfailed", "deselected"):
        assert word not in output, output


def test_36_ca5_copy_cannot_reach_app(tmp_path):
    """@36 CA5 un test agregado a la copia que lee la app falla con FileNotFoundError."""
    copy = copy_studio(tmp_path)
    added = copy / "tests" / "test_added_reads_app.py"
    added.write_text(ESCAPING_TEST, encoding="utf-8")

    res = run_pytest(copy, f"tests/{added.name}")
    output = res.stdout + res.stderr

    assert res.returncode == 1, output
    assert "1 failed" in output, output
    assert "FileNotFoundError" in output, output
