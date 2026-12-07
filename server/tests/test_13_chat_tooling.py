"""Tests de @13: aislamiento de client/lib/chat.ts y herramientas (Vitest, make test).

Solo leen archivos como texto o JSON; no ejecutan pnpm, node, make ni la red.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "client"
CHAT_TS = WEB_DIR / "lib" / "chat.ts"
CHAT_TEST = WEB_DIR / "lib" / "__tests__" / "test_13_chat.test.ts"
WEB_PACKAGE = WEB_DIR / "package.json"
TSCONFIG = WEB_DIR / "tsconfig.json"
MAKEFILE = ROOT / "Makefile"

_FORBIDDEN_IN_CHAT = (
    '"use client"',
    "localStorage",
    "sessionStorage",
    "document.cookie",
    "console.",
    "wiki/",
    "logs/",
    ".env",
    "href",
    "Pensando",
)

# Scripts fijados por @02 CA3; @13 no los cambia.
_WEB_SCRIPTS = {
    "dev": "NEXT_TELEMETRY_DISABLED=1 next dev",
    "build": "NEXT_TELEMETRY_DISABLED=1 next build",
    "start": "NEXT_TELEMETRY_DISABLED=1 next start",
    "typecheck": "tsc --noEmit",
    "format:check": "prettier --check .",
}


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


def test_13_ca14_isolation_make_test_vitest():
    """@13 CA14 chat.ts aislado; Vitest sin config; make test; package.json y tsconfig."""
    # chat.ts: sin imports, almacenamiento, textos ni rutas; etiquetado.
    assert CHAT_TS.is_file(), "falta client/lib/chat.ts"
    chat = CHAT_TS.read_text(encoding="utf-8")
    for number, line in enumerate(chat.splitlines(), start=1):
        stripped = line.lstrip()
        assert not stripped.startswith("import "), f"chat.ts:{number} usa import"
        assert not stripped.startswith("require("), f"chat.ts:{number} usa require"
    for forbidden in _FORBIDDEN_IN_CHAT:
        assert forbidden not in chat, f"chat.ts contiene {forbidden!r}"
    assert "// @13" in chat

    # Test de Vitest presente y etiquetado; Vitest sin archivo de configuración.
    assert CHAT_TEST.is_file(), "falta client/lib/__tests__/test_13_chat.test.ts"
    test_text = CHAT_TEST.read_text(encoding="utf-8")
    assert 'from "vitest"' in test_text
    assert "@13 CA" in test_text
    for pattern in ("vitest.config.*", "vite.config.*"):
        found = sorted(p.name for p in WEB_DIR.glob(pattern))
        assert found == [], f"no debe existir configuración de Vitest: {found}"

    # make test: agrega Vitest y conserva @01 CA4.
    recipe = _make_recipe("test")
    assert "cd client && pnpm exec vitest run" in recipe
    assert "uv run pytest -q -c pyproject.toml --rootdir=. tests" in recipe
    assert "sin tests todavía" in recipe

    # client/package.json: vitest exacto (D8) y scripts sin cambios.
    package = json.loads(WEB_PACKAGE.read_text(encoding="utf-8"))
    assert package["devDependencies"].get("vitest") == "4.1.12"
    assert package["scripts"] == _WEB_SCRIPTS

    # client/tsconfig.json sin cambios: @02 CA4 y cubre los tests .ts.
    tsconfig = json.loads(TSCONFIG.read_text(encoding="utf-8"))
    options = tsconfig["compilerOptions"]
    assert options["strict"] is True
    assert options["noEmit"] is True
    assert {"name": "next"} in options["plugins"]
    assert "**/*.ts" in tsconfig["include"]
    assert "node_modules" in tsconfig["exclude"]
