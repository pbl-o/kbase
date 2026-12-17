"""Tests de @21: make api-dev/web-dev, regex del hook, propuesta deny y docs locales.

Plan: docs/plans/specs/beta-2-0/21-secretos-etapa-1.md.
Leen el Makefile, .gitignore, el ejemplo de entorno, CLAUDE.md, el manual, el
informe y RISKS como texto; el de CA5 ejecuta el hook con `bash` y un JSON por
stdin. Ninguno ejecuta make ni uv, ni abre el archivo de entorno real. Sin red.
Las partes que leen docs locales no versionados usan `require_local_doc` (CA10).
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import require_local_doc

ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parent
MAKEFILE = ROOT / "Makefile"
HOOK = ROOT / ".claude" / "hooks" / "protect-sensitive.sh"
GITIGNORE = ROOT / ".gitignore"
ENV_EXAMPLE = ROOT / ".env.example"
CLAUDE_MD = ROOT / "CLAUDE.md"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"
RISKS = ROOT / "docs" / "RISKS.md"
DENY_REPORT = ROOT / "docs" / "reports" / "2026-12-07-secretos-etapa-1-deny.md"

# --------------------------------------------------------------------------- Makefile

API_DEV_RECIPE = (
    '\t@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)',
    (
        '\t@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || '
        '{ echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }'
    ),
    "\t@cd server && exec uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000",
)
WEB_DEV_RECIPE = ("\tcd client && pnpm dev",)

# CA2: objetivos que pueden cargar el entorno. Cada plan posterior la amplía.
ENV_TARGETS = {
    "api-dev",
    "db-up",
    "db-down",
    "db-reset",
    "test-integration",
    "create-user",
}  # @23 CA7 @26 CA8

# CA4: cabeceras y recetas congeladas (estado al aprobar @21; @36 CA7 suma el studio).
FROZEN_TARGETS = {
    "test": (
        "test: # @01 CA4 @13 CA14 @19 CA7 @36 CA7",
        (
            (
                "\t@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; "
                "then cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; "
                'else echo "sin tests todavía"; fi'
            ),
            "\tcd studio && uv run pytest -q -c pyproject.toml --rootdir=. tests",
            "\tcd client && pnpm exec vitest run",
        ),
    ),
    "lint": (
        "lint: # @01 CA5 @02 CA6 @19 CA7 @36 CA7",
        (
            (
                "\tcd server && uv run ruff check --config pyproject.toml . "
                "&& uv run ruff format --check --config pyproject.toml ."
            ),
            (
                "\tcd studio && uv run ruff check --config pyproject.toml . "
                "&& uv run ruff format --check --config pyproject.toml ."
            ),
            "\tcd client && pnpm run format:check && pnpm run typecheck",
        ),
    ),
    "eval": (
        "eval: # @07 CA15 @19 CA7",
        (
            (
                '\t@test -n "$(CHAIN)" -a -n "$(SPEC)" || '
                '(echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)'
            ),
            "\tcd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)",
        ),
    ),
}

TARGET_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?!=)")


def make_lines() -> list[str]:
    return MAKEFILE.read_text(encoding="utf-8").splitlines()


def make_targets() -> dict[str, tuple[str, list[str]]]:
    """{objetivo: (cabecera, líneas de receta con su tab)} en el orden del Makefile."""
    targets: dict[str, tuple[str, list[str]]] = {}
    current: str | None = None
    for line in make_lines():
        if line.startswith("\t"):
            if current is not None:
                targets[current][1].append(line)
            continue
        m = TARGET_RE.match(line)
        if m and m.group(1) != ".PHONY":
            current = m.group(1)
            targets[current] = (line, [])
        else:
            current = None
    return targets


# --------------------------------------------------------------------------- hook


def run_hook(payload: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(payload),
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )


def bash_payload(cmd: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


OPENINGS = ("", " ", "/", "'", '"', "<", "=")  # "" = inicio de comando
ENV_NAMES = (
    ".env",
    ".env.local",
    ".env.development",
    ".env.development.local",
    ".env.test",
    ".env.production",
    ".env.production.local",
)
CLOSINGS = (" x", "", ";", "|", "&", ")", "<", ">", "'", '"')


def matrix_cmd(opening: str, name: str, closing: str) -> str:
    if opening == "":
        return name + closing
    return "cat" + opening + name + closing


BLOCKED_REAL = (
    "set -a; . ./.env; set +a",
    ". ./.env;",
    "cat .env|head",
    "cat .env>x",
    "cat .env&",
    "(cat .env)",
    "cat <.env",
    "x=$(<.env)",
    "docker run --env-file=.env img",
    'source ".env"',
    "source '.env'",
    "uv run --env-file .env true",
)
BLOCKED_CMDS = [
    matrix_cmd(o, n, c) for o in OPENINGS for n in ENV_NAMES for c in CLOSINGS
] + list(BLOCKED_REAL)

ALLOWED_CMDS = (
    ["make api-dev", "make web-dev"]
    + [matrix_cmd(o, ".env.example", c) for o in OPENINGS for c in CLOSINGS]
    + [
        "pip show python-dotenv",
        "ls dotenv",
        "cat my.envelope",
        "cat .environment",
        ".environment",
        "echo dotenv.env_file",
    ]
)

# --------------------------------------------------------------------------- CA6

EXPECTED_DENY = [
    "Read(./.env)",
    "Read(./.env.local)",
    "Read(./.env.development)",
    "Read(./.env.development.local)",
    "Read(./.env.test)",
    "Read(./.env.production)",
    "Read(./.env.production.local)",
    "Read(./**/secrets/**)",
    "Read(./server/logs/traces.jsonl)",
    "Bash(rm -rf:*)",
    "Bash(curl:*)",
    "Bash(wget:*)",
    "Bash(printenv:*)",
    "Bash(env)",
    "Bash(env:*)",
    "Bash(set)",
    "Bash(export -p)",
    "Read(/proc/**)",
    "Bash(cat /proc/*)",
    "Bash(docker inspect:*)",
    "Bash(docker exec:*)",
    "Bash(docker compose config:*)",
    "Bash(ps:*)",
    "Bash(make create-user:*)",
]
EXPECTED_ALLOW = [
    "Bash(make test)",
    "Bash(make lint)",
    "Bash(git status)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(make api-dev)",
    "Bash(make web-dev)",
]
JSON_BLOCK_RE = re.compile(
    r"^```json[ \t]*\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL
)

# --------------------------------------------------------------------------- docs

MANUAL_ROW_21 = (
    "| `make api-dev` / `make web-dev` | Levantar la API inyectando el entorno "
    "(`make api-dev`) y el client sin secretos (`make web-dev`). | @21 | hecho |"
)
MANUAL_ROW_OLD = (
    "| `make api-dev` / `make web-dev` | Levantar la API y el client inyectando "
    "secretos dentro de la receta. | secretos etapa 1 | idea |"
)
# Se arma por partes para no disparar el grep de rutas viejas de @19 CA2.
OLD_PYPROJECT = "api" + "/pyproject.toml"
NEW_PYPROJECT = "server/pyproject.toml"
GITIGNORE_21 = ("docs/plans/", "docs/reports/", "docs/RISKS.md")

# CA11: líneas de "Trazabilidad por spec" que no cambian.
TRACE_LINES_KEPT = (
    (  # @35 CA11
        "- Cada plan tiene un id de dos dígitos con numeración continua y cabecera "
        "`Spec: @NN`. Planes nuevos: `docs/plans/specs/mvp-0.0/NN-<slug>.md`; "
        "los @01–@19 están en `docs/plans/specs/beta-1-0/NN-<slug>.md` "
        "y los @20–@34 en `docs/plans/specs/beta-2-0/NN-<slug>.md`."
    ),
    '- Commits: prefijo `[@NN]`. `grep -rn "@NN"` debe mostrar todo lo que entrega un plan.',
    (
        "- Al implementar, actualizar la tabla de Trazabilidad del plan "
        "(planificado → hecho) antes del commit."
    ),
    (
        "- `@00` está reservado para el arranque del proyecto (sin plan). "
        "Los planes empiezan en `@01`."
    ),
)


def section(text: str, heading: str) -> str:
    """Cuerpo de la sección `## <heading>` exacta hasta el siguiente `## `."""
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
    return "\n".join(out)


def paragraphs(text: str) -> list[str]:
    """Bloques separados por línea en blanco o por viñeta nueva."""
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(("- ", "* ", "> ")):
            if current:
                blocks.append(" ".join(current))
            current = [line] if line.strip() else []
        else:
            current.append(line)
    if current:
        blocks.append(" ".join(current))
    return blocks


def risk_row(text: str, risk_id: str) -> list[str]:
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and cells and cells[0] == risk_id:
            return cells
    raise AssertionError(f"fila {risk_id} no encontrada en docs/RISKS.md")


def risk_column(text: str, name: str) -> int:
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and cells and cells[0] == "Id":
            return cells.index(name)
    raise AssertionError("cabecera de la tabla de riesgos no encontrada")


# --------------------------------------------------------------------------- CA1


def test_21_ca1_api_dev_recipe():
    """@21 CA1 api-dev: cabecera con @21 CA1 y receta de tres líneas exactas, en orden."""
    targets = make_targets()
    assert "api-dev" in targets, sorted(targets)
    header, recipe = targets["api-dev"]
    assert "# @21 CA1" in header, header
    assert tuple(recipe) == API_DEV_RECIPE, recipe


# --------------------------------------------------------------------------- CA2

FORBIDDEN_ANYWHERE = (
    re.compile(r"\.\s+\./\.env\b"),
    re.compile(r"\bsource\b"),
    re.compile(r"\bset\s+-a\b"),
)
FORBIDDEN_DIRECTIVES = (
    re.compile(r"^-?include\s+\S*\.env\b"),
    re.compile(r"^\s*export(\s|$)"),
    re.compile(r"^\.EXPORT_ALL_VARIABLES\b"),
)
FORBIDDEN_IN_RECIPES = (
    re.compile(r"printenv"),
    re.compile(r"export -p"),
    re.compile(r"set -x"),
    re.compile(r"echo \$\$"),
    re.compile(r'echo "\$\$'),
    re.compile(r"printf"),
    re.compile(r"\bcat\b"),
    re.compile(r"\btee\b"),
    # un comando que empieza con `env` (inicio de línea, tras ; & | ( { o $$( )
    re.compile(r"(?:^|[;&|({])\s*[@+-]*\s*env\b"),
)


def test_21_ca2_env_loaded_only_inside_recipe():
    """@21 CA2 el entorno se carga solo en recetas de ENV_TARGETS, validado y sin imprimir valores."""
    lines = make_lines()
    targets = make_targets()

    # --env-file solo dentro de objetivos de ENV_TARGETS (cabecera o receta).
    allowed_lines: set[int] = set()
    owner: str | None = None
    for idx, line in enumerate(lines):
        if not line.startswith("\t"):
            m = TARGET_RE.match(line)
            owner = m.group(1) if m and m.group(1) != ".PHONY" else None
        if owner in ENV_TARGETS:
            allowed_lines.add(idx)
    for idx, line in enumerate(lines):
        if "--env-file" in line:
            assert idx in allowed_lines, (idx + 1, line)

    for idx, line in enumerate(lines):
        for rx in FORBIDDEN_ANYWHERE:
            assert not rx.search(line), (idx + 1, rx.pattern, line)
        if not line.startswith("\t"):
            for rx in FORBIDDEN_DIRECTIVES:
                assert not rx.search(line), (idx + 1, rx.pattern, line)
        else:
            body = line[1:]
            for rx in FORBIDDEN_IN_RECIPES:
                assert not rx.search(body), (idx + 1, rx.pattern, line)

    for name in ENV_TARGETS:
        assert name in targets, (name, sorted(targets))
        _, recipe = targets[name]
        assert len(recipe) >= 3, (name, recipe)
        assert recipe[0] == API_DEV_RECIPE[0], (name, recipe[0])
        assert recipe[1] == API_DEV_RECIPE[1], (name, recipe[1])
        assert "--env-file" not in recipe[0]
        launches = [ln for ln in recipe[2:] if "--env-file" in ln]
        assert launches and all("uv run --env-file" in ln for ln in launches), recipe

        for ln in recipe:
            rest = ln.replace('[ -z "$$out" ]', "")
            if ln == API_DEV_RECIPE[1]:
                assert rest.count("out=$$(") == 1, ln
                rest = rest.replace("out=$$(", "", 1)
            assert "$$out" not in rest, (name, ln)
            assert "out=$$(" not in rest, (name, ln)
            if "2>&1" in ln:
                assert ln == API_DEV_RECIPE[1] and ln.count("2>&1") == 1, (name, ln)


# --------------------------------------------------------------------------- CA3


def test_21_ca3_web_dev_recipe():
    """@21 CA3 web-dev: cabecera con @21 CA3 y receta exacta `cd client && pnpm dev`."""
    targets = make_targets()
    assert "web-dev" in targets, sorted(targets)
    header, recipe = targets["web-dev"]
    assert "# @21 CA3" in header, header
    assert tuple(recipe) == WEB_DEV_RECIPE, recipe


# --------------------------------------------------------------------------- CA4


def test_21_ca4_phony_and_existing_recipes_intact():
    """@21 CA4 .PHONY incluye los cinco objetivos; test, lint y eval quedan idénticos."""
    phony = [ln for ln in make_lines() if ln.startswith(".PHONY:")]
    assert len(phony) == 1, phony
    names = set(phony[0].split(":", 1)[1].split())
    for name in ("test", "lint", "eval", "api-dev", "web-dev"):
        assert name in names, (name, phony[0])

    targets = make_targets()
    for name, (header, recipe) in FROZEN_TARGETS.items():
        assert name in targets, name
        got_header, got_recipe = targets[name]
        assert got_header == header, (name, got_header)
        assert tuple(got_recipe) == recipe, (name, got_recipe)


# --------------------------------------------------------------------------- CA5


@pytest.mark.parametrize("cmd", BLOCKED_CMDS, ids=repr)
def test_21_ca5_hook_blocks_env_variants(cmd):
    """@21 CA5 el hook bloquea .env y sus variantes en toda apertura × cierre y casos reales."""
    res = run_hook(bash_payload(cmd))
    assert res.returncode == 2, (cmd, res.returncode, res.stderr)
    assert res.stderr.startswith("BLOQUEADO:"), (cmd, res.stderr)


@pytest.mark.parametrize("cmd", ALLOWED_CMDS, ids=repr)
def test_21_ca5_hook_allows_make_and_env_example(cmd):
    """@21 CA5 el hook deja pasar make api-dev/web-dev, .env.example y palabras con env."""
    res = run_hook(bash_payload(cmd))
    assert res.returncode == 0, (cmd, res.returncode, res.stderr)


def test_21_ca5_hook_regex_tagged():
    """@21 CA5 la regla de .env de la sección 4 del hook lleva la etiqueta `# @21 CA5`."""
    text = HOOK.read_text(encoding="utf-8")
    assert "@21 CA5" in text
    assert 'SPECS_DIR = "docs/plans/specs"' in text


# --------------------------------------------------------------------------- CA6


def test_21_ca6_deny_proposal_report():
    """@21 CA6 el informe trae {"deny": …} y {"allow": …} exactos, la frase de aplicación y las advertencias."""
    require_local_doc(DENY_REPORT)
    text = DENY_REPORT.read_text(encoding="utf-8")
    blocks = [json.loads(b) for b in JSON_BLOCK_RE.findall(text)]
    deny = [b for b in blocks if isinstance(b, dict) and "deny" in b]
    allow = [b for b in blocks if isinstance(b, dict) and "allow" in b]
    assert len(deny) == 1 and set(deny[0]) == {"deny"}, deny
    assert len(allow) == 1 and set(allow[0]) == {"allow"}, allow
    assert deny[0]["deny"] == EXPECTED_DENY
    assert allow[0]["allow"] == EXPECTED_ALLOW
    for rules in (deny[0]["deny"], allow[0]["allow"]):
        assert not any(".env.example" in r for r in rules), rules
        assert "Read(./.env.*)" not in rules

    assert "Lo aplica una persona en .claude/settings.json." in text
    prose = JSON_BLOCK_RE.sub("", text)
    assert "Bash(env)" in prose and "Bash(env:*)" in prose
    assert "env FOO=1 cmd" in prose
    assert "Bash(ps:*)" in prose


# --------------------------------------------------------------------------- CA7


def test_21_ca7_manual_env_example_and_risks():
    """@21 CA7 manual §3 y §9, comentarios de KB_WIKI_DIR en el ejemplo y fila R-uvicorn corregida."""
    example = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert "# KB_WIKI_DIR=wiki/demo" in [ln.strip() for ln in example]
    assert any(
        ln.lstrip().startswith("#") and "wiki sintética" in ln for ln in example
    ), example
    for ln in example:
        if ln.strip() and not ln.lstrip().startswith("#"):
            assert ln.rstrip().endswith("="), "línea sin comentar con valor"

    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")
    s3 = section(manual, "3. Cómo levantarla")
    assert s3, "falta la sección ## 3. Cómo levantarla"
    for cmd in ("make api-dev", "make web-dev"):
        assert cmd in s3, cmd
    first_make = min(s3.index("make api-dev"), s3.index("make web-dev"))
    if "uv run" in s3:
        assert first_make < s3.index("uv run"), "make debe ir antes de uv run manual"
    paras = paragraphs(s3)
    assert any("KB_WIKI_DIR" in p and "wiki sintética" in p for p in paras), paras
    assert any("gana sobre .env" in p for p in paras), paras

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    s9_lines = [ln.strip() for ln in s9.splitlines()]
    assert MANUAL_ROW_21 in s9_lines, s9
    assert MANUAL_ROW_OLD not in s9_lines

    require_local_doc(RISKS)
    risks = RISKS.read_text(encoding="utf-8")
    row = risk_row(risks, "R-uvicorn")
    joined = " | ".join(row)
    assert OLD_PYPROJECT not in joined, row
    desc = row[risk_column(risks, "Descripción")]
    where = row[risk_column(risks, "Dónde vive")]
    assert NEW_PYPROJECT in desc, desc
    assert NEW_PYPROJECT in where, where
    assert "make api-dev" in row[risk_column(risks, "Cómo se cierra")]
    assert row[-1].strip("* ").lower() == "abierto", row[-1]


# --------------------------------------------------------------------------- CA8


def test_21_ca8_gitignore_local_docs():
    """@21 CA8 .gitignore tiene el bloque `# @21 CA8` + docs/plans/, docs/reports/, docs/RISKS.md; docs/manuals/ se ignora desde 2026-12-15."""
    lines = GITIGNORE.read_text(encoding="utf-8").splitlines()
    starts = [
        i
        for i, ln in enumerate(lines)
        if ln.startswith("#")
        and "# @21 CA8" in ln
        and tuple(lines[i + 1 : i + 4]) == GITIGNORE_21
    ]
    assert len(starts) == 1, lines
    # sin copias sueltas fuera del bloque (test_19_ca6 las ocultaría al usar un conjunto)
    for rule in GITIGNORE_21:
        assert lines.count(rule) == 1, rule
    assert lines.count("docs/manuals/") == 1, lines

    for ln in lines:
        rule = ln.strip()
        if not rule or rule.startswith(("#", "!")):
            continue
        core = rule.lstrip("/").rstrip("/")
        assert core not in ("docs", "docs/*", "docs/**"), ln


def test_21_ca8_test_19_ca6_accepts_only_the_block():
    """@21 CA8 el ajuste de test_19_ca6 excluye GITIGNORE_21 solo tras `# @21 CA8`."""
    src = (TESTS_DIR / "test_19_repo_layout.py").read_text(encoding="utf-8")
    assert 'GITIGNORE_21 = ("docs/plans/", "docs/reports/", "docs/RISKS.md")' in src
    assert "def test_19_ca6_gitignore_lines(" in src
    body = src.split("def test_19_ca6_gitignore_lines(", 1)[1].split("\ndef ", 1)[0]
    assert "# @21 CA8" in body
    assert "rules -= set(GITIGNORE_21)" in body


# --------------------------------------------------------------------------- CA9


def test_21_ca9_local_docs_untracked():
    """@21 CA9 git ls-files no lista docs/plans, docs/reports, docs/RISKS.md ni docs/manuals."""
    if shutil.which("git") is None:
        pytest.skip("sin git")
    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        pytest.skip("no es un repositorio git")

    def ls_files(*paths: str) -> str:
        res = subprocess.run(
            ["git", "ls-files", "--", *paths],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return res.stdout.strip()

    tracked = ls_files("docs/plans", "docs/reports", "docs/RISKS.md", "docs/manuals")
    assert tracked == "", tracked.splitlines()[:5]


# --------------------------------------------------------------------------- CA10

# Tests de la tabla de CA10: (archivo, test, argumentos de require_local_doc en orden).
CA10_CALLS = (
    ("test_18_plan_paths.py", "test_18_ca2_plans_folder_layout", ("PLANS",)),
    (
        "test_18_plan_paths.py",
        "test_18_ca3_metareadme_historical_note",
        ("METAREADME",),
    ),
    ("test_18_plan_paths.py", "test_18_ca8_risks_updated", ("RISKS",)),
    (
        "test_19_repo_layout.py",
        "test_19_ca13_settings_proposal_report",
        ("SETTINGS_PROPOSAL",),
    ),
    ("test_19_repo_layout.py", "test_19_ca15_risks_updated", ("RISKS",)),
    (
        "test_20_stage_beta_2_0.py",
        "test_20_ca8_metareadme_and_template",
        ("METAREADME", "TEMPLATE"),
    ),
    ("test_20_stage_beta_2_0.py", "test_20_ca9_plan_lives_in_stage_folder", ("PLANS",)),
    (
        "test_20_stage_beta_2_0.py",
        "test_20_ca10_risks_and_wiki_readme_updated",
        ("RISKS",),
    ),
)


def test_21_ca10_require_local_doc_skips_when_missing(tmp_path):
    """@21 CA10 ruta ausente → pytest.skip con `doc local no versionado:`; existente → la misma Path."""
    for missing in (tmp_path / "no-such.md", tmp_path / "no-such-dir"):
        with pytest.raises(pytest.skip.Exception) as exc:
            require_local_doc(missing)
        assert str(exc.value.msg).startswith("doc local no versionado:"), exc.value.msg

    doc = tmp_path / "doc.md"
    doc.write_text("x", encoding="utf-8")
    folder = tmp_path / "plans"
    folder.mkdir()
    for present in (doc, folder):
        assert require_local_doc(present) is present


def test_21_ca10_helper_defined_in_conftest():
    """@21 CA10 conftest.py define require_local_doc con docstring `@21 CA10`."""
    tree = ast.parse((TESTS_DIR / "conftest.py").read_text(encoding="utf-8"))
    fns = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "require_local_doc"
    ]
    assert len(fns) == 1
    doc = ast.get_docstring(fns[0]) or ""
    assert doc.startswith("@21 CA10"), doc


@pytest.mark.parametrize("fname,test_name,args", CA10_CALLS, ids=lambda v: str(v))
def test_21_ca10_listed_tests_call_helper_first(fname, test_name, args):
    """@21 CA10 cada test de la tabla llama a require_local_doc como primeras instrucciones."""
    tree = ast.parse((TESTS_DIR / fname).read_text(encoding="utf-8"))
    fns = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == test_name
    ]
    assert len(fns) == 1, (fname, test_name)
    body = fns[0].body
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    got: list[str] = []
    for stmt in body[: len(args)]:
        assert isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call), (
            test_name,
            ast.dump(stmt),
        )
        call = stmt.value
        assert isinstance(call.func, ast.Name) and call.func.id == "require_local_doc"
        assert len(call.args) == 1 and isinstance(call.args[0], ast.Name)
        got.append(call.args[0].id)
    assert tuple(got) == args, (test_name, got)


# --------------------------------------------------------------------------- CA11


def test_21_ca11_docs_history_risk_and_claude_map():
    """@21 CA11 CLAUDE.md marca los docs como locales y la Trazabilidad en copia local; RISKS tiene R-docs-history."""
    claude = CLAUDE_MD.read_text(encoding="utf-8")
    repo_map = section(claude, "Mapa del repo")
    assert any(
        "docs/plans/" in ln
        and "docs/reports/" in ln
        and "docs/RISKS.md" in ln
        and "locales y no versionados" in ln
        for ln in repo_map.splitlines()
    ), repo_map

    trace = section(claude, "Trazabilidad por spec (@NN)")
    assert trace, "falta la sección ## Trazabilidad por spec (@NN)"
    trace_lines = trace.splitlines()
    assert any(
        "Trazabilidad" in ln and 'grep -rn "@NN"' in ln and "copia local" in ln
        for ln in trace_lines
    ), trace
    for kept in TRACE_LINES_KEPT:
        assert kept in trace_lines, kept

    require_local_doc(RISKS)
    risks = RISKS.read_text(encoding="utf-8")
    row = risk_row(risks, "R-docs-history")
    joined = " | ".join(row)
    for needle in ("docs/plans/", "docs/reports/", "docs/RISKS.md", "origin/main"):
        assert needle in joined, needle
    assert "filter-repo" in joined, joined
    assert re.search(r"force[- ]push", joined), joined
    assert "persona" in joined, joined
    assert row[-1].strip("* ").lower() == "abierto", row[-1]
