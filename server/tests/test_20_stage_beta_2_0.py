"""Tests de @20: etapa Beta 2.0 en CLAUDE.md y carpeta de specs beta-2-0.

Plan: docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md.
Solo leen archivos del repo como texto y ejecutan el hook con `bash` y un JSON
simulado por stdin; todas las rutas de los payloads cuelgan de tmp_path. Sin red.
El estado aprobado de un plan y las rutas viejas se arman por partes para no
dispararse a sí mismos (hook, grep de @18 CA6 y de @19 CA2/CA9).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from conftest import require_local_doc  # @21 CA10

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "protect-sensitive.sh"
PLANS = ROOT / "docs" / "plans"
SPECS = PLANS / "specs"
STAGE = "beta-2-0"
STAGE_DIR = SPECS / STAGE
FIRST_STAGE = "beta-1-0"  # @35 CA11
CURRENT_STAGE = "mvp-0.0"  # @35 CA11
METAREADME = PLANS / "METAREADME.md"
TEMPLATE = PLANS / "_TEMPLATE.md"
RISKS = ROOT / "docs" / "RISKS.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
WIKI_README = ROOT / "wiki" / "README.md"
AGENTS = ROOT / ".claude" / "agents"
COMMANDS = ROOT / ".claude" / "commands"
TESTS_DIR = Path(__file__).resolve().parent

AGENT_NAMES = (
    "code-reviewer",
    "eval-runner",
    "spec-reviewer",
    "spec-writer",
    "test-writer",
)
COMMAND_NAMES = (
    "code-reviewer",
    "eval-runner",
    "spec-creator",
    "spec-reviewer",
    "test-writer",
)

# Se arman por partes para no escribir el estado literal de un plan en este archivo.
STATE_DRAFT = "Estado: " + "borrador"
STATE_APPROVED = "Estado: " + "aprobado"

# Frases de ruta fijadas por el plan.
STAGE_SLUG_PATH = "docs/plans/specs/" + STAGE + "/NN-<slug>.md"
ROOT_SLUG_PATH = "docs/plans/specs/NN-<slug>.md"
# @35 CA11
FIRST_SLUG_PATH = "docs/plans/specs/" + FIRST_STAGE + "/NN-<slug>.md"
CURRENT_SLUG_PATH = "docs/plans/specs/" + CURRENT_STAGE + "/NN-<slug>.md"
GLOB_ANY = "Glob docs/plans/specs/**/NN-*.md"
GLOB_OLD = "Glob docs/plans/specs/NN-*.md"
GLOB_WRITER = "Glob docs/plans/specs/**/[0-9]*-*.md"
REF_FIRST = "@docs/plans/specs/beta-1-0/NN-*.md"  # @35 CA11
REF_STAGE = "@docs/plans/specs/" + STAGE + "/NN-*.md"
REF_CURRENT = "@docs/plans/specs/" + CURRENT_STAGE + "/NN-*.md"  # @35 CA11
FUTURE_WIKI = "wiki como servicio (próximo id libre)"


# --------------------------------------------------------------------------- helpers


def run_hook(payload: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(payload),
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )


def edit_payload(path: Path) -> dict:
    return {
        "tool_name": "Edit",
        "tool_input": {
            "file_path": str(path),
            "old_string": STATE_DRAFT,
            "new_string": STATE_APPROVED,
        },
    }


def write_payload(path: Path) -> dict:
    return {
        "tool_name": "Write",
        "tool_input": {
            "file_path": str(path),
            "content": f"# Plan\nSpec: @21 · {STATE_APPROVED}\n",
        },
    }


def multiedit_payload(path: Path) -> dict:
    return {
        "tool_name": "MultiEdit",
        "tool_input": {
            "file_path": str(path),
            "edits": [
                {"old_string": "Fecha: 2026-01-01", "new_string": "Fecha: 2026-01-02"},
                {"old_string": STATE_DRAFT, "new_string": STATE_APPROVED},
            ],
        },
    }


def assert_blocked(res: subprocess.CompletedProcess) -> None:
    assert res.returncode == 2, (res.returncode, res.stderr)
    assert res.stderr.startswith("BLOQUEADO:"), res.stderr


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


def section_prefix(text: str, prefix: str) -> str:
    """Cuerpo de la primera sección `## <prefix>…` hasta el siguiente `## `."""
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].startswith(prefix)
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def headings(text: str) -> list[str]:
    return [ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")]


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


def resolution_step1(text: str) -> str:
    body = section_prefix(text, "Resolución de la spec")
    steps = [ln for ln in body.splitlines() if ln.startswith("1.")]
    assert steps, "sin paso 1 en Resolución de la spec"
    return steps[0]


# --------------------------------------------------------------------------- CA1


def test_20_ca1_hook_blocks_approval_in_stage_folder(tmp_path):
    """@20 CA1 Edit, Write (ruta inexistente) y MultiEdit con el estado aprobado en specs/beta-2-0/ → exit 2."""
    target = tmp_path / "docs" / "plans" / "specs" / STAGE / "21-x.md"
    assert not target.exists()
    for payload in (
        edit_payload(target),
        write_payload(target),
        multiedit_payload(target),
    ):
        res = run_hook(payload)
        assert_blocked(res)
        assert "solo una persona puede marcar un plan como aprobado" in res.stderr
    assert not target.exists()


# --------------------------------------------------------------------------- CA2


def test_20_ca2_hook_still_blocks_root_and_nested(tmp_path):
    """@20 CA2 el mismo Edit en specs/18-x.md (raíz) y specs/a/b/21-x.md (dos niveles) → exit 2."""
    for target in (
        tmp_path / "docs" / "plans" / "specs" / "18-x.md",
        tmp_path / "docs" / "plans" / "specs" / "a" / "b" / "21-x.md",
    ):
        assert_blocked(run_hook(edit_payload(target)))


def test_20_ca2_hook_allows_template_metareadme_and_others(tmp_path):
    """@20 CA2 el mismo Edit en _TEMPLATE.md, METAREADME.md u otra/beta-2-0/21-x.md → exit 0."""
    for target in (
        tmp_path / "docs" / "plans" / "_TEMPLATE.md",
        tmp_path / "docs" / "plans" / "METAREADME.md",
        tmp_path / "otra" / STAGE / "21-x.md",
    ):
        res = run_hook(edit_payload(target))
        assert res.returncode == 0, (target, res.returncode, res.stderr)


# --------------------------------------------------------------------------- CA3


def test_20_ca3_hook_regex_any_depth_single_constant():
    """@20 CA3 una sola SPECS_DIR, regex de sección 3 a cualquier profundidad y sin otros literales."""
    code = HOOK.read_text(encoding="utf-8")
    assignments = re.findall(
        r'^\s*SPECS_DIR\s*=\s*"docs/plans/specs"\s*$', code, re.MULTILINE
    )
    assert len(assignments) == 1, assignments
    assert len(re.findall(r"^\s*SPECS_DIR\s*=", code, re.MULTILINE)) == 1

    expected = 're.escape(SPECS_DIR) + r"/(?:[^/]+/)*[^/]+\\.md$"'
    assert expected in code, expected

    for line in code.splitlines():
        if "docs/plans/" not in line or re.match(r"^\s*SPECS_DIR\s*=", line):
            continue
        assert not re.search(
            r"re\.(compile|search|match|fullmatch|findall|sub)\(", line
        ), line

    comment = [ln for ln in code.splitlines() if ln.startswith("# 3.")]
    assert comment and "@20" in comment[0], comment


# --------------------------------------------------------------------------- CA4


def test_20_ca4_claude_md_stage():
    """@20 CA4 CLAUDE.md nombra la etapa vigente (MVP 0.0), permite Postgres y deja fuera RAG, crossover, staging, dashboards."""
    text = CLAUDE_MD.read_text(encoding="utf-8")
    first = text.splitlines()[0]
    assert "MVP 0.0" in first, first  # @35 CA11

    ctx = section(text, "Contexto")
    assert ctx.strip()
    for needle in ("MVP 0.0", "Postgres", "sin historial"):  # @35 CA11
        assert needle in ctx, needle
    for banned in ("Sin cuentas", "sin sesiones", "sin Postgres"):
        assert banned not in ctx, banned

    heads = headings(text)
    # @35 CA11
    assert "Fuera de alcance en el MVP 0.0" in heads, heads
    assert "Fuera de alcance en la Beta 2.0" not in heads, heads
    assert "Fuera de alcance en la Beta" not in heads, heads
    out = section(text, "Fuera de alcance en el MVP 0.0")  # @35 CA11
    for needle in ("RAG", "crossover", "staging", "dashboards"):
        assert needle in out, needle
    low = out.lower()
    for banned in ("cuentas", "roles", "sesiones", "postgres", "historial"):
        assert banned not in low, banned


# --------------------------------------------------------------------------- CA5


def test_20_ca5_claude_md_rules_and_paths():
    """@20 CA5 reglas de autorización y secretos, regla 1 con mvp-0.0, Trazabilidad y Mapa con las tres carpetas."""
    text = CLAUDE_MD.read_text(encoding="utf-8")

    rules = section_prefix(text, "Reglas para Claude Code al desarrollar")
    for phrase in (
        "la autorización se decide solo en el servidor",
        "ningún rol ni dato de usuario viene del cliente",
        "contraseñas y llaves de sesión nunca en git, logs ni mensajes",
    ):
        assert phrase in rules, phrase
    rule1 = [ln for ln in rules.splitlines() if ln.startswith("1.")]
    assert len(rule1) == 1, rule1
    assert CURRENT_SLUG_PATH in rule1[0], rule1[0]  # @35 CA11

    trace = section(text, "Trazabilidad por spec (@NN)")
    # @35 CA11
    for path in (FIRST_SLUG_PATH, STAGE_SLUG_PATH, CURRENT_SLUG_PATH):
        assert path in trace, path

    repo_map = [
        ln for ln in section(text, "Mapa del repo").splitlines() if "docs/plans/" in ln
    ]
    assert any(
        # @35 CA11
        all(f"specs/{s}/" in ln for s in (FIRST_STAGE, STAGE, CURRENT_STAGE))
        and "METAREADME.md" in ln
        and "_TEMPLATE.md" in ln
        for ln in repo_map
    ), repo_map


# --------------------------------------------------------------------------- CA6


def test_20_ca6_agents_and_commands_glob():
    """@20 CA6 los 5 agentes buscan con Glob docs/plans/specs/**/NN-*.md y no con la forma solo raíz."""
    for name in AGENT_NAMES:
        text = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
        assert GLOB_ANY in text, name
        assert GLOB_OLD not in text, name


def test_20_ca6_agents_and_commands_accept_stage_path():
    """@20 CA6 paso 1 de cada agente y regla de cada comando aceptan las rutas de beta-1-0, beta-2-0 y mvp-0.0."""
    for name in AGENT_NAMES:
        step1 = resolution_step1((AGENTS / f"{name}.md").read_text(encoding="utf-8"))
        for ref in (REF_FIRST, REF_STAGE, REF_CURRENT):  # @35 CA11
            assert ref in step1, (name, ref, step1)

    for name in COMMAND_NAMES:
        text = (COMMANDS / f"{name}.md").read_text(encoding="utf-8")
        for ref in (REF_FIRST, REF_STAGE, REF_CURRENT):  # @35 CA11
            assert ref in text, (name, ref)


# --------------------------------------------------------------------------- CA7


def test_20_ca7_spec_writer_and_reviewer():
    """@20 CA7 spec-writer crea planes nuevos en mvp-0.0 y spec-reviewer usa la ruta real y la etapa vigente."""
    writer = (AGENTS / "spec-writer.md").read_text(encoding="utf-8")
    assert GLOB_WRITER in writer
    assert "se crea en docs/plans/specs/" + CURRENT_STAGE + "/" in writer  # @35 CA11

    lines = writer.splitlines()
    header = [ln for ln in lines if "Cabecera" in ln and "Spec: @NN" in ln]
    # @35 CA11
    assert header and any(CURRENT_SLUG_PATH in ln for ln in header), header
    out = [ln for ln in lines if ln.startswith("SPEC: @NN") and "PLAN:" in ln]
    # @35 CA11
    assert out and any("PLAN: " + CURRENT_SLUG_PATH in ln for ln in out), out
    scope = [ln for ln in lines if "**Alcance:**" in ln]
    assert len(scope) == 1, scope
    assert "cuentas, sesiones, Postgres" not in scope[0], scope[0]
    assert "RAG" in scope[0], scope[0]

    reviewer = (AGENTS / "spec-reviewer.md").read_text(encoding="utf-8")
    assert "PLAN: <ruta real" in reviewer
    item12 = [ln for ln in reviewer.splitlines() if ln.startswith("12.")]
    assert item12 and "Nada fuera del alcance de la etapa vigente" in item12[0], item12


# --------------------------------------------------------------------------- CA8


def test_20_ca8_metareadme_and_template():
    """@20 CA8 METAREADME tiene Carpetas de etapa y flujo con mvp-0.0; nota histórica intacta; plantilla línea 2."""
    require_local_doc(METAREADME)  # @21 CA10
    require_local_doc(TEMPLATE)  # @21 CA10
    text = METAREADME.read_text(encoding="utf-8")
    assert "Carpetas de etapa" in headings(text), headings(text)
    stage = section(text, "Carpetas de etapa")
    for needle in ("specs/" + STAGE + "/", "@01–@19", "continua"):
        assert needle in stage, needle

    flow = [
        ln
        for ln in text.splitlines()
        if ln.lstrip().startswith("|") and "/spec-creator" in ln
    ]
    assert any(CURRENT_SLUG_PATH in ln for ln in flow), flow  # @35 CA11

    # Nota histórica sin cambios (rutas viejas armadas por partes).
    assert "Nota histórica de rutas" in headings(text)
    note = section(text, "Nota histórica de rutas")
    old_plan = "docs/plans/" + "NN-<slug>.md"
    old_meta = "docs/" + "META-README.md"
    assert any(old_plan in ln and ROOT_SLUG_PATH in ln for ln in note.splitlines())
    assert any(
        old_meta in ln and "docs/plans/METAREADME.md" in ln for ln in note.splitlines()
    )
    assert 'SPECS_DIR = "docs/plans/specs"' in note

    line2 = TEMPLATE.read_text(encoding="utf-8").splitlines()[1]
    assert CURRENT_SLUG_PATH in line2, line2  # @35 CA11


# --------------------------------------------------------------------------- CA9


def test_20_ca9_plan_lives_in_stage_folder():
    """@20 CA9 hay un solo plan 20-*.md bajo specs (recursivo), en beta-2-0, con cabecera Spec: @20."""
    require_local_doc(PLANS)  # @21 CA10
    found = sorted(SPECS.rglob("20-*.md"))
    expected = STAGE_DIR / "20-etapa-beta-2-0.md"
    assert found == [expected], [p.relative_to(ROOT).as_posix() for p in found]
    assert "Spec: @20" in expected.read_text(encoding="utf-8")
    assert not list(SPECS.glob("20-*.md"))

    root_entries = {p.name for p in PLANS.iterdir()}
    assert root_entries == {"METAREADME.md", "_TEMPLATE.md", "specs"}, sorted(
        root_entries
    )


# --------------------------------------------------------------------------- CA10


def test_20_ca10_risks_and_wiki_readme_updated():
    """@20 CA10 R-hook-regex cerrado con nota @20; R-paths y R-04-R2 sin @20; wiki/README sin @20."""
    require_local_doc(RISKS)  # @21 CA10
    text = RISKS.read_text(encoding="utf-8")
    close_col = risk_column(text, "Cómo se cierra")

    hook = risk_row(text, "R-hook-regex")
    assert hook[-1].strip("* ").lower() == "cerrado", hook[-1]
    assert "@20" in hook[close_col], hook[close_col]
    assert STAGE in hook[close_col], hook[close_col]

    for risk_id in ("R-paths", "R-04-R2"):
        row = " | ".join(risk_row(text, risk_id))
        assert FUTURE_WIKI in row, risk_id
        assert "@20" not in row, risk_id

    readme = WIKI_README.read_text(encoding="utf-8")
    assert "@20" not in readme
    service = [
        ln for ln in readme.splitlines() if "servicio HTTP de solo lectura" in ln
    ]
    assert service and "próximo id libre" in service[0], service


# --------------------------------------------------------------------------- CA11

KEPT_18 = (
    "test_18_ca2_plans_folder_layout",
    "test_18_ca3_metareadme_historical_note",
    "test_18_ca4_hook_blocks_approval_edit",
    "test_18_ca4_hook_blocks_approval_write",
    "test_18_ca4_hook_blocks_approval_multiedit",
    "test_18_ca4_hook_allows_template_metareadme_and_others",
    "test_18_ca5_specs_dir_single_constant",
    "test_18_ca5_hook_still_blocks_env_read",
    "test_18_ca5_hook_still_blocks_gaps_write",
    "test_18_ca5_hook_still_blocks_commit_without_prefix",
    "test_18_ca6_no_old_plan_paths",
    "test_18_ca7_meta_layer_uses_specs_dir",
    "test_18_ca8_risks_updated",
)
KEPT_19 = (
    "test_19_ca2_no_old_paths_in_scanned_files",
    "test_19_ca9_meta_layer_paths",
    "test_19_ca10_hook_still_protects_server_logs",
    "test_19_ca14_wiki_readme_sections",
    "test_19_ca15_risks_updated",
)


def test_20_ca11_previous_tests_kept_and_not_skipped():
    """@20 CA11 los tests de @18 y @19 siguen definidos y ningún test de @18/@19/@20 se salta."""
    t18 = (TESTS_DIR / "test_18_plan_paths.py").read_text(encoding="utf-8")
    t19 = (TESTS_DIR / "test_19_repo_layout.py").read_text(encoding="utf-8")
    for name in KEPT_18:
        assert f"def {name}(" in t18, name
    for name in KEPT_19:
        assert f"def {name}(" in t19, name
    own = Path(__file__).read_text(encoding="utf-8")
    skip_re = re.compile(r"pytest\.(mark\.)?(skip|skipif|xfail)\b")
    for label, src in (("18", t18), ("19", t19), ("20", own)):
        hits = [
            ln for ln in src.splitlines() if skip_re.search(ln) and "skip_re" not in ln
        ]
        assert hits == [], (label, hits)
