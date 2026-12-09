"""Helpers compartidos de pytest para server/tests (@21 CA10)."""

from __future__ import annotations

from pathlib import Path

import pytest


def require_local_doc(path: Path) -> Path:
    """@21 CA10 Salta el test si el doc o la carpeta local no versionada no existe (CI)."""
    if not path.exists():
        pytest.skip(f"doc local no versionado: {path}")
    return path
