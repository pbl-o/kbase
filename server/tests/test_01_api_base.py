"""Tests de @01: base de herramientas del API (FastAPI + uv).

Solo leen configuración e importan la app; no ejecutan uv, make ni la red.
"""

import importlib
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
PYPROJECT = API_DIR / "pyproject.toml"
UV_LOCK = API_DIR / "uv.lock"
MAKEFILE = ROOT / "Makefile"

_NAME_END = re.compile(r"[<>=!~;\[ ]")


def _load_pyproject() -> dict:
    with PYPROJECT.open("rb") as fh:
        return tomllib.load(fh)


def _package_name(requirement: str) -> str:
    return _NAME_END.split(requirement.strip(), maxsplit=1)[0].lower()


def _make_recipe(target: str) -> str:
    """Devuelve el texto de la receta de `target` (líneas con tabulador)."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    header = re.compile(rf"^{re.escape(target)}\s*:")
    recipe: list[str] = []
    inside = False
    for line in lines:
        if not inside:
            inside = bool(header.match(line))
            continue
        if line.startswith("\t"):
            recipe.append(line)
        elif line.strip() == "":
            continue
        else:
            break
    assert inside, f"objetivo '{target}' no encontrado en el Makefile"
    return "\n".join(recipe)


def _import_main():
    if str(API_DIR) not in sys.path:
        sys.path.insert(0, str(API_DIR))
    return importlib.import_module("main")


def test_01_ca1_dependencies_and_uv_settings():
    """@01 CA1 dependencias exactas, ajustes de [tool.uv] y uv.lock presente."""
    data = _load_pyproject()

    deps = {_package_name(d) for d in data["project"]["dependencies"]}
    # @04 CA13 · @14 CA21 httpx a runtime · @23 CA5 psycopg
    assert deps == {"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}  # @24 CA15

    dev = {_package_name(d) for d in data["dependency-groups"]["dev"]}
    assert dev == {"pytest", "ruff"}  # @14 CA21 httpx pasa a runtime

    uv = data["tool"]["uv"]
    assert uv["no-build"] is True
    assert uv["no-build-package"] == []
    assert uv["exclude-newer-package"] == {}
    assert uv["exclude-newer"] == "3 days"

    assert UV_LOCK.is_file()


def test_01_ca2_app_is_fastapi():
    """@01 CA2 main.app es una instancia de fastapi.FastAPI."""
    from fastapi import FastAPI

    main = _import_main()
    assert isinstance(main.app, FastAPI)


# @01 CA3 retirado por @12 CA9 c: POST /chat/stream ya existe (ver test_12_ca9_*).


def test_01_ca4_pytest_config_and_make_test():
    """@01 CA4 pythonpath de pytest y receta de `make test`."""
    data = _load_pyproject()
    assert data["tool"]["pytest"]["ini_options"]["pythonpath"] == ["."]

    recipe = _make_recipe("test")
    assert "uv run pytest -q -c pyproject.toml --rootdir=. tests" in recipe
    assert "sin tests todavía" in recipe


def test_01_ca5_ruff_config_and_make_lint():
    """@01 CA5 target-version de ruff y receta de `make lint`."""
    data = _load_pyproject()
    assert data["tool"]["ruff"]["target-version"] == "py312"

    recipe = _make_recipe("lint")
    assert "uv run ruff check --config pyproject.toml ." in recipe
    assert "uv run ruff format --check --config pyproject.toml ." in recipe
