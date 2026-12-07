"""Tests de @02: base de herramientas web (Next.js + pnpm).

Solo leen archivos de configuración y código; no ejecutan pnpm, node, make ni la red.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "client"
WEB_PACKAGE = WEB_DIR / "package.json"
ROOT_PACKAGE = ROOT / "package.json"
PNPM_LOCK = ROOT / "pnpm-lock.yaml"
PNPM_WORKSPACE = ROOT / "pnpm-workspace.yaml"
TSCONFIG = WEB_DIR / "tsconfig.json"
MAKEFILE = ROOT / "Makefile"
GITIGNORE = ROOT / ".gitignore"
PRETTIERIGNORE = WEB_DIR / ".prettierignore"

_EXACT_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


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


def test_02_ca1_web_dependencies_pinned():
    """@02 CA1 dependencias exactas y fijadas en client/package.json; lockfile presente."""
    data = _load_json(WEB_PACKAGE)

    assert data["name"] == "web"
    assert data["private"] is True

    deps = data["dependencies"]
    dev = data["devDependencies"]
    assert set(deps) == {"next", "react", "react-dom"}
    assert set(dev) == {
        "typescript",
        "@types/node",
        "@types/react",
        "@types/react-dom",
        "prettier",
        "vitest",  # @13 CA14
        "tailwindcss",  # @17 CA13
        "@tailwindcss/postcss",  # @17 CA13
    }
    for name, version in {**deps, **dev}.items():
        assert _EXACT_VERSION.match(version), f"{name}: versión no exacta {version!r}"

    assert PNPM_LOCK.is_file()


def test_02_ca2_pnpm_settings_unchanged():
    """@02 CA2 ajustes de pnpm-workspace.yaml y package.json raíz sin cambios."""
    lines = _lines(PNPM_WORKSPACE)
    for expected in (
        "minimumReleaseAge: 4320",
        "minimumReleaseAgeExclude: []",
        "blockExoticSubdeps: true",
        "trustPolicy: no-downgrade",
        "strictDepBuilds: true",
        "saveExact: true",
        "engineStrict: true",
        "  - client",
    ):
        assert expected in lines, f"falta la línea {expected!r}"

    data = _load_json(ROOT_PACKAGE)
    assert data["packageManager"] == "pnpm@12.11.2"
    assert data["engines"] == {"node": ">=24 <25", "pnpm": "12.11.2"}
    assert "dependencies" not in data
    assert "devDependencies" not in data


def test_02_ca3_web_scripts():
    """@02 CA3 scripts de client/package.json, con telemetría de Next.js desactivada."""
    data = _load_json(WEB_PACKAGE)
    assert data["scripts"] == {
        "dev": "NEXT_TELEMETRY_DISABLED=1 next dev",
        "build": "NEXT_TELEMETRY_DISABLED=1 next build",
        "start": "NEXT_TELEMETRY_DISABLED=1 next start",
        "typecheck": "tsc --noEmit",
        "format:check": "prettier --check .",
    }


def test_02_ca4_tsconfig_strict():
    """@02 CA4 client/tsconfig.json estricto, sin emisión y con el plugin de Next.js."""
    data = _load_json(TSCONFIG)
    options = data["compilerOptions"]
    assert options["strict"] is True
    assert options["noEmit"] is True
    assert {"name": "next"} in options["plugins"]

    for pattern in ("next-env.d.ts", "**/*.ts", "**/*.tsx"):
        assert pattern in data["include"]
    assert "node_modules" in data["exclude"]


def test_02_ca6_make_lint_includes_web():
    """@02 CA6 la receta de `make lint` revisa client/ y conserva la de @01 CA5."""
    recipe = _make_recipe("lint")
    assert "cd client && pnpm run format:check && pnpm run typecheck" in recipe
    assert "uv run ruff check --config pyproject.toml ." in recipe
    assert "uv run ruff format --check --config pyproject.toml ." in recipe


def test_02_ca7_ignore_files():
    """@02 CA7 .gitignore y client/.prettierignore ignoran artefactos de Next.js."""
    gitignore = _lines(GITIGNORE)
    for expected in (
        "node_modules/",
        "client/.next/",
        "client/next-env.d.ts",
        "*.tsbuildinfo",
    ):
        assert expected in gitignore, f".gitignore: falta la línea {expected!r}"

    prettierignore = _lines(PRETTIERIGNORE)
    for expected in (".next/", "next-env.d.ts"):
        assert expected in prettierignore, (
            f".prettierignore: falta la línea {expected!r}"
        )
