"""Tests de @36: el studio visto desde el repo (CLAUDE.md, esqueleto, imports, make, CI y agentes).

Plan: docs/plans/specs/mvp-0.0/36-studio-base-roles.md.
Solo leen archivos del repo como texto, TOML, YAML o `ast`; ninguno lee la carpeta
de documentos locales, ejecuta make ni uv, ni importa el studio. Sin red y sin saltos.
"""

from __future__ import annotations

import ast
import os
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CLAUDE_MD = ROOT / "CLAUDE.md"
MAKEFILE = ROOT / "Makefile"
CI = ROOT / ".github" / "workflows" / "ci.yml"
AGENTS = ROOT / ".claude" / "agents"
STUDIO = ROOT / "studio"

# --------------------------------------------------------------------------- textos exactos (§2)

LINE_A = "- [MVP 0.0] Etapa MVP 0.0: se permiten cuentas, roles de la app (solo Admin y User), sesiones y Postgres (diseño en `docs/reports/2026-12-07-plan-sesiones-roles.md`; secretos en `docs/reports/2026-12-07-secretos-estrategia.md`), y el wiki studio como unidad encapsulada. Sigue sin historial de chat (planificado para después) y sin RAG. El despliegue va al final de la etapa. <!-- @36 CA1 -->"
LINE_B = "- [MVP 0.0] El wiki studio es el único proceso que puede escribir en el almacén de la wiki y nunca escribe en la app: la app descarga la wiki terminada desde un endpoint de solo lectura del studio, y la API del chat sigue en solo lectura. <!-- @36 CA1 -->"
LINE_C = "- [MVP 0.0] El wiki studio vive en `studio/`, con dependencias, tests, textos, prompts, cuentas y roles propios (`functional` y `admin`). No importa nada de `server/` ni de `client/`, ni ellos de `studio/`. Aquí se desarrolla solo con contenido ficticio y, al terminar, se entrega al repo privado de la wiki (estrategia en `docs/reports/2026-12-17-estrategia-studio-encapsulado.md`). <!-- @36 CA1 -->"
LINE_D = "- `studio/` wiki studio encapsulado: `studio/wiki_studio/roles.py` roles y capacidades · `studio/tests/` tests propios · `studio/CLAUDE.md` reglas propias <!-- @36 CA1 -->"
LINE_E = "2. Toda llamada a un modelo en el código de la app pasa por `server/gateway.py`. Nunca importar SDKs de proveedores fuera de `server/providers/`. Excepción: dentro de `studio/`, toda llamada a un modelo pasa por el gateway propio del studio, que llega en una spec posterior; hasta entonces, `studio/` no llama a ningún modelo. <!-- @36 CA2 -->"

OLD_PHRASES = (
    "llega con su propia spec",
    "una página web para generar la wiki",
    "El futuro wiki studio",
)

# En el orden en que aparecen en cada agente.
AGENT_LINES = {
    "code-reviewer": (
        '4. `Grep "@NN"` en `server/ client/ studio/` → mapa de lo etiquetado con esta spec. <!-- @36 CA10 -->',
    ),
    "spec-reviewer": (
        '4. `Grep "@NN"` en `server/ client/ studio/` para saber si ya hay algo implementado con ese id. <!-- @36 CA10 -->',
    ),
    "spec-writer": (
        '5. Si el plan ya existe, `Grep "@NN"` en `server/ client/ studio/` para ver qué está implementado antes de cambiar nada. <!-- @36 CA10 -->',
    ),
    "test-writer": (
        "description: Usar al empezar la implementación de un plan aprobado. Requiere @<ID> en el pedido (por ejemplo @01). Escribe primero los tests desde los criterios CA del plan (pytest en server/tests/ y studio/tests/, Vitest en client/), etiquetados con @ID y CA. Solo escribe en server/tests/, studio/tests/ y client/**/__tests__/.",
        "Escribes tests deterministas ANTES de la implementación, a partir del plan indicado. Solo creas o editas archivos en `server/tests/`, `studio/tests/` y `client/**/__tests__/`; si un test exige cambiar código de la app o del studio, lo dices en vez de hacerlo. <!-- @36 CA10 -->",
        '4. Lee la tabla de Trazabilidad: las filas de tipo test son tu lista de trabajo. `Grep "@NN"` en `server/tests/`, `studio/tests/` y `client/` para no duplicar tests existentes. <!-- @36 CA10 -->',
        "- Archivos nuevos: `server/tests/test_NN_<modulo>.py`, `studio/tests/test_NN_<modulo>.py` o junto al componente en `__tests__/`. <!-- @36 CA10 -->",
    ),
}

STUDIO_FILES = (
    ".gitignore",
    "CLAUDE.md",
    "README.md",
    "pyproject.toml",
    "uv.lock",
    "wiki_studio/__init__.py",
    "wiki_studio/roles.py",
    "tests/conftest.py",
    "tests/test_36_roles.py",
    "tests/test_36_boundaries.py",
    "tests/test_36_isolation.py",
)
STUDIO_IGNORED = (".venv/", "__pycache__/", ".ruff_cache/", ".pytest_cache/", ".env")
LOCKED_PACKAGES = (
    "colorama",
    "defusedxml",  # @37 CA11
    "et-xmlfile",  # @37 CA11
    "iniconfig",
    "openpyxl",  # @37 CA11
    "packaging",
    "pluggy",
    "pygments",
    "pytest",
    "ruff",
    "wiki-studio",
)
PYPI = {"registry": "https://pypi.org/simple"}

MAKE_TARGETS = {
    "test": (
        "test: # @01 CA4 @13 CA14 @19 CA7 @36 CA7",
        '\t@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; then cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; else echo "sin tests todavía"; fi',
        "\tcd studio && uv run pytest -q -c pyproject.toml --rootdir=. tests",
        "\tcd client && pnpm exec vitest run",
    ),
    "lint": (
        "lint: # @01 CA5 @02 CA6 @19 CA7 @36 CA7",
        "\tcd server && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .",
        "\tcd studio && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .",
        "\tcd client && pnpm run format:check && pnpm run typecheck",
    ),
}
CI_STEP = (
    "      - name: studio deps # @36 CA7\n"
    "        run: uv sync --locked --project studio\n"
)

# --------------------------------------------------------------------------- helpers

EXCLUDED_DIRS = {
    ".venv",
    "node_modules",
    ".next",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
}
STUDIO_MODULES = {"wiki_studio", "studio"}
CLIENT_TO_STUDIO = (
    re.compile(r"\.\./studio\b"),
    re.compile(r'"\.\.",\s*"studio"'),
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, heading: str) -> list[str]:
    """Líneas de la sección `## <heading>` exacta hasta el siguiente `## `."""
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() == heading
            continue
        if inside:
            out.append(line)
    return out


def source_files(folder: str, suffixes: tuple[str, ...]) -> list[str]:
    """Rutas relativas al repo de los archivos de `folder` con esas extensiones."""
    found: list[str] = []
    for base, dirs, files in os.walk(ROOT / folder):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        found += [
            (Path(base) / name).relative_to(ROOT).as_posix()
            for name in files
            if name.endswith(suffixes)
        ]
    return sorted(found)


def imports_studio(source: str) -> bool:
    """@36 CA4 True si algún import absoluto apunta al studio."""
    roots: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return bool(roots & STUDIO_MODULES)


def points_to_studio(source: str) -> bool:
    """@36 CA4 True si un archivo del client contiene una ruta hacia el studio."""
    return any(pattern.search(source) for pattern in CLIENT_TO_STUDIO)


def make_target(name: str) -> tuple[str, ...]:
    """Cabecera y receta de un objetivo del Makefile, tal como están escritas."""
    lines = read(MAKEFILE).splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(f"{name}:")]
    assert len(starts) == 1, (name, starts)
    end = starts[0] + 1
    while end < len(lines) and lines[end].startswith("\t"):
        end += 1
    return tuple(lines[starts[0] : end])


# --------------------------------------------------------------------------- CA1


def test_36_ca1_claude_md_studio_lines():
    """@36 CA1 CLAUDE.md tiene las líneas A–D en su sección y ninguna frase anterior."""
    text = read(CLAUDE_MD)
    context = section(text, "Contexto")
    for label, line in (("A", LINE_A), ("B", LINE_B), ("C", LINE_C)):
        assert context.count(line) == 1, label
    assert section(text, "Mapa del repo").count(LINE_D) == 1, "D"

    for phrase in OLD_PHRASES:
        assert phrase not in text, phrase


# --------------------------------------------------------------------------- CA2


def test_36_ca2_claude_md_rule_2():
    """@36 CA2 hay una sola regla 2 y es idéntica a la línea E."""
    rules = section(read(CLAUDE_MD), "Reglas para Claude Code al desarrollar")
    assert [line for line in rules if line.startswith("2.")] == [LINE_E]


# --------------------------------------------------------------------------- CA3


def test_36_ca3_skeleton_policy_and_lock():
    """@36 CA3 estructura completa, misma política de uv que server y bloqueo solo de PyPI."""
    # configuración
    project = tomllib.loads(read(STUDIO / "pyproject.toml"))
    server = tomllib.loads(read(ROOT / "server" / "pyproject.toml"))
    assert project["project"]["name"] == "wiki-studio"
    assert project["project"]["dependencies"] == ["defusedxml", "openpyxl"]  # @37 CA11
    assert project["dependency-groups"] == {"dev": ["pytest", "ruff"]}
    assert project["project"]["requires-python"] == server["project"]["requires-python"]
    assert project["tool"]["uv"] == server["tool"]["uv"]

    # bloqueo
    packages = tomllib.loads(read(STUDIO / "uv.lock"))["package"]
    assert sorted(p["name"] for p in packages) == list(LOCKED_PACKAGES)
    for package in packages:
        if package["name"] == "wiki-studio":
            continue
        assert package["source"] == PYPI, package["name"]
        files = [*package.get("wheels", [])]
        if "sdist" in package:
            files.append(package["sdist"])
        assert files, package["name"]
        assert all(f.get("hash") for f in files), package["name"]

    # estructura
    ignored = read(STUDIO / ".gitignore").splitlines()
    assert [rule for rule in STUDIO_IGNORED if rule not in ignored] == []
    assert [rel for rel in STUDIO_FILES if not (STUDIO / rel).is_file()] == []
    for name in ("README.md", "CLAUDE.md"):
        text = read(STUDIO / name)
        assert text.strip(), name
        for banned in ("server/", "client/"):
            assert banned not in text, (name, banned)


# --------------------------------------------------------------------------- CA4


def test_36_ca4_app_does_not_import_studio():
    """@36 CA4 ni server importa el studio ni client apunta a él; los ejemplos se detectan."""
    assert imports_studio("from wiki_studio.roles import ROLES\n")
    assert imports_studio("def f():\n    import studio.wiki_studio\n")
    assert not imports_studio("from repos import ROLES\n")
    assert points_to_studio('import x from "../../studio/x"')
    assert points_to_studio('path.join(process.cwd(), "..", "studio")')
    assert not points_to_studio('import x from "../lib/studioTexts"')

    python = source_files("server", (".py",))
    assert "server/main.py" in python
    assert [rel for rel in python if imports_studio(read(ROOT / rel))] == []

    typescript = source_files("client", (".ts", ".tsx"))
    assert "client/app/page.tsx" in typescript
    assert [rel for rel in typescript if points_to_studio(read(ROOT / rel))] == []


# --------------------------------------------------------------------------- CA7


def test_36_ca7_make_and_ci_include_studio():
    """@36 CA7 make test y make lint incluyen el studio y la CI instala sus dependencias antes."""
    for name, expected in MAKE_TARGETS.items():
        assert make_target(name) == expected, name

    text = read(CI)
    assert text.count(CI_STEP) == 1
    steps = yaml.safe_load(text)["jobs"]["check"]["steps"]
    names = [step.get("name") for step in steps]
    runs = [step.get("run") for step in steps]
    assert names.count("studio deps") == 1, names
    position = names.index("studio deps")
    assert steps[position] == {
        "name": "studio deps",
        "run": "uv sync --locked --project studio",
    }
    assert names.index("api deps") < position < runs.index("make lint"), names


# --------------------------------------------------------------------------- CA10


def test_36_ca10_agents_know_studio():
    """@36 CA10 cada agente contiene sus líneas del studio, idénticas, una vez y en orden."""
    for agent, expected in AGENT_LINES.items():
        lines = read(AGENTS / f"{agent}.md").splitlines()
        for line in expected:
            assert lines.count(line) == 1, (agent, line)
        positions = [lines.index(line) for line in expected]
        assert positions == sorted(positions), agent
