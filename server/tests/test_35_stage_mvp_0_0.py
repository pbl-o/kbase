"""Tests de @35: etapa MVP 0.0 y carpetas de specs por etapa.

Plan: docs/plans/specs/mvp-0.0/35-etapa-mvp-0-0.md.
Solo leen archivos del repo como texto, listan archivos con `git ls-files` y
ejecutan el hook con `bash` y un JSON simulado por stdin; las rutas de los
payloads cuelgan de tmp_path. Sin red. El estado aprobado de un plan se arma por
partes para no disparar el hook. Los docs locales usan `require_local_doc`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import require_local_doc

ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parent
HOOK = ROOT / ".claude" / "hooks" / "protect-sensitive.sh"
AGENTS = ROOT / ".claude" / "agents"
COMMANDS = ROOT / ".claude" / "commands"
CLAUDE_MD = ROOT / "CLAUDE.md"
PLANS = ROOT / "docs" / "plans"
SPECS = PLANS / "specs"
METAREADME = PLANS / "METAREADME.md"
TEMPLATE = PLANS / "_TEMPLATE.md"
RISKS = ROOT / "docs" / "RISKS.md"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"

STAGES = ("beta-1-0", "beta-2-0", "mvp-0.0")
FIRST_DIR, BETA2_DIR, MVP_DIR = (SPECS / stage for stage in STAGES)

MVP_SLUG_PATH = "docs/plans/specs/mvp-0.0/NN-<slug>.md"
BETA2_SLUG_PATH = "docs/plans/specs/beta-2-0/NN-<slug>.md"
STAGE_REFS = tuple(f"@docs/plans/specs/{stage}/NN-*.md" for stage in STAGES)
REF_ROOT = "@docs/plans/specs/NN-*.md"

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

# §2 H del plan.
MOVED_PLANS = (
    "01-api-tooling-base.md",
    "02-web-tooling-base.md",
    "03-ci-supply-chain.md",
    "04-config-messages-fakegateway.md",
    "05-gateway-fallback-chain.md",
    "06-wiki-read-tools.md",
    "07-eval-harness.md",
    "08-wiki-navigator.md",
    "09-gap-and-trace-log.md",
    "10-coverage-decision-no-answer.md",
    "11-cited-answer-generation.md",
    "12-chat-stream-endpoint.md",
    "13-chat-page-stream-logic.md",
    "14-gemini-provider-dev-chain.md",
    "15-app-wiring-beta-free.md",
    "16-demo-wiki-beta.md",
    "17-chat-screen-and-texts.md",
    "18-repo-layout-client-server-wiki.md",
    "19-client-server-wiki-layout.md",
)

# §2 C del plan: primera línea exacta de Trazabilidad.
TRACE_FIRST_LINE = (
    "- Cada plan tiene un id de dos dígitos con numeración continua y cabecera "
    "`Spec: @NN`. Planes nuevos: `docs/plans/specs/mvp-0.0/NN-<slug>.md`; "
    "los @01–@19 están en `docs/plans/specs/beta-1-0/NN-<slug>.md` "
    "y los @20–@34 en `docs/plans/specs/beta-2-0/NN-<slug>.md`."
)

# §2 F del plan: archivo → plan que nombra su comentario.
COMMENT_PLANS = {
    "client/__tests__/test_15_next_config.test.ts": "15-app-wiring-beta-free.md",
    "client/lib/__tests__/test_13_chat.test.ts": "13-chat-page-stream-logic.md",
    "client/lib/__tests__/test_17_chat_screen.test.ts": "17-chat-screen-and-texts.md",
    "client/lib/chatSession.ts": "17-chat-screen-and-texts.md",
    "client/lib/uiTexts.ts": "17-chat-screen-and-texts.md",
    "server/tests/test_15_bootstrap.py": "15-app-wiring-beta-free.md",
    "server/tests/test_16_demo_wiki.py": "16-demo-wiki-beta.md",
    "server/tests/test_17_chat_screen.py": "17-chat-screen-and-texts.md",
    "server/tests/test_18_plan_paths.py": "18-repo-layout-client-server-wiki.md",
    "server/tests/test_19_repo_layout.py": "19-client-server-wiki-layout.md",
}
OLD_PLAN_RE = re.compile(r"docs/plans/specs/(?:0[1-9]|1[0-9])-[a-z0-9]+-")

# §2 I del plan.
KEPT_TESTS = {
    "test_18_plan_paths.py": (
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
    ),
    "test_19_repo_layout.py": (
        "test_19_ca2_no_old_paths_in_scanned_files",
        "test_19_ca3_settings_defaults_under_server",
        "test_19_ca3_eval_dir_under_server",
        "test_19_ca4_beta_free_default_fixture",
        "test_19_ca4_beta_free_wiki_demo",
        "test_19_ca4_beta_free_rejects_wiki_official",
        "test_19_ca4_synthetic_dirs",
        "test_19_ca5_wiki_unit_layout",
        "test_19_ca5_no_root_demo_nor_wiki_symlink",
        "test_19_ca6_gitignore_lines",
        "test_19_ca7_makefile_ci_workspace_pyproject",
        "test_19_ca8_page_and_vitest_read_server_messages",
        "test_19_ca9_meta_layer_paths",
        "test_19_ca10_hook_still_protects_server_logs",
        "test_19_ca11_messages_module_wins_over_folder",
        "test_19_ca13_settings_deny_points_to_server_logs",
        "test_19_ca13_settings_proposal_report",
        "test_19_ca14_wiki_readme_sections",
        "test_19_ca15_risks_updated",
    ),
    "test_20_stage_beta_2_0.py": (
        "test_20_ca1_hook_blocks_approval_in_stage_folder",
        "test_20_ca2_hook_still_blocks_root_and_nested",
        "test_20_ca2_hook_allows_template_metareadme_and_others",
        "test_20_ca3_hook_regex_any_depth_single_constant",
        "test_20_ca4_claude_md_stage",
        "test_20_ca5_claude_md_rules_and_paths",
        "test_20_ca6_agents_and_commands_glob",
        "test_20_ca6_agents_and_commands_accept_stage_path",
        "test_20_ca7_spec_writer_and_reviewer",
        "test_20_ca8_metareadme_and_template",
        "test_20_ca9_plan_lives_in_stage_folder",
        "test_20_ca10_risks_and_wiki_readme_updated",
        "test_20_ca11_previous_tests_kept_and_not_skipped",
    ),
}
SKIP_RE = re.compile(r"pytest\.(mark\.)?(skip|skipif|xfail)\b")


# --------------------------------------------------------------------------- helpers


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def headings(text: str) -> list[str]:
    return [ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")]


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


def only_line(text: str, prefix: str) -> str:
    """La única línea de `text` que empieza con `prefix`."""
    found = [ln for ln in text.splitlines() if ln.startswith(prefix)]
    assert len(found) == 1, (prefix, found)
    return found[0]


def plan_ids(folder: Path) -> list[int]:
    """Ids de todos los `.md` de la carpeta; falla si alguno no es `NN-<slug>.md`."""
    ids: list[int] = []
    for path in sorted(folder.glob("*.md")):
        m = re.match(r"(\d{2,3})-", path.name)
        assert m, path.name
        ids.append(int(m.group(1)))
    return ids


# --------------------------------------------------------------------------- CA1


def test_35_ca1_stage_folders_and_unique_ids():
    """@35 CA1 beta-2-0 tiene 20–34, mvp-0.0 el plan @35 y solo ids ≥ 35; ningún id se repite."""
    require_local_doc(PLANS)
    for folder in (FIRST_DIR, BETA2_DIR, MVP_DIR):
        assert folder.is_dir(), folder.name

    assert plan_ids(BETA2_DIR) == list(range(20, 35))

    assert (MVP_DIR / "35-etapa-mvp-0-0.md").is_file()
    mvp_ids = plan_ids(MVP_DIR)
    assert all(i >= 35 for i in mvp_ids), mvp_ids

    all_ids = plan_ids(FIRST_DIR) + plan_ids(BETA2_DIR) + mvp_ids
    repeated = sorted({i for i in all_ids if all_ids.count(i) > 1})
    assert repeated == []


# --------------------------------------------------------------------------- CA2


def test_35_ca2_moved_plan_names():
    """@35 CA2 beta-1-0 tiene exactamente los 19 planes de §2 H y la raíz de specs ninguno."""
    require_local_doc(PLANS)
    assert sorted(p.name for p in FIRST_DIR.glob("*.md")) == list(MOVED_PLANS)
    assert sorted(p.name for p in SPECS.glob("*.md")) == []


# --------------------------------------------------------------------------- CA3


def test_35_ca3_claude_md_stage():
    """@35 CA3 CLAUDE.md nombra la etapa MVP 0.0 en el título, el Contexto y Fuera de alcance."""
    text = read(CLAUDE_MD)
    first = text.splitlines()[0]
    assert "MVP 0.0" in first, first
    assert "Beta 2.0" not in first, first

    ctx = section(text, "Contexto")
    for needle in (
        "Etapa MVP 0.0",
        "Postgres",
        "sin historial",
        "El despliegue va al final de la etapa",
    ):
        assert needle in ctx, needle

    heads = headings(text)
    assert "Fuera de alcance en el MVP 0.0" in heads, heads
    assert "Fuera de alcance en la Beta 2.0" not in heads, heads
    out = section(text, "Fuera de alcance en el MVP 0.0")
    for needle in ("RAG", "staging", "crossover", "dashboards"):
        assert needle in out, needle
    for banned in ("cuentas", "roles", "sesiones", "postgres", "historial"):
        assert banned not in out.lower(), banned


# --------------------------------------------------------------------------- CA4


def test_35_ca4_only_studio_writes_wiki():
    """@35 CA4 solo el futuro studio escribe en el almacén; la API del chat sigue en solo lectura."""
    text = read(CLAUDE_MD)
    ctx = section(text, "Contexto")
    assert any(
        "único proceso que puede escribir en el almacén de la wiki" in ln
        and "la API del chat sigue en solo lectura" in ln
        for ln in ctx.splitlines()
    ), ctx

    wiki_line = only_line(section(text, "Mapa del repo"), "- `wiki/`")
    assert "solo lectura para la API del chat" in wiki_line, wiki_line


# --------------------------------------------------------------------------- CA5


def test_35_ca5_claude_md_stage_paths():
    """@35 CA5 el mapa, la trazabilidad y la regla 1 de CLAUDE.md usan las carpetas de etapa."""
    text = read(CLAUDE_MD)

    plans_line = only_line(section(text, "Mapa del repo"), "- `docs/plans/`")
    for stage in STAGES:
        assert f"specs/{stage}/" in plans_line, (stage, plans_line)

    trace = section(text, "Trazabilidad por spec (@NN)")
    assert TRACE_FIRST_LINE in trace.splitlines(), trace

    rule1 = only_line(section(text, "Reglas para Claude Code al desarrollar"), "1.")
    assert MVP_SLUG_PATH in rule1, rule1
    assert "beta-2-0" not in rule1, rule1


# --------------------------------------------------------------------------- CA6


def test_35_ca6_agents_and_commands_accept_three_stages():
    """@35 CA6 el paso 1 de los 5 agentes y los 5 comandos acepta las tres rutas y no la de raíz."""
    files = [AGENTS / f"{n}.md" for n in AGENT_NAMES]
    files += [COMMANDS / f"{n}.md" for n in COMMAND_NAMES]
    for path in files:
        label = path.relative_to(ROOT).as_posix()
        # el primer `1.` es el paso de resolución del id, en agentes y comandos
        steps = [ln for ln in read(path).splitlines() if ln.startswith("1.")]
        assert steps, label
        for ref in STAGE_REFS:
            assert ref in steps[0], (label, ref)
        assert REF_ROOT not in steps[0], label


# --------------------------------------------------------------------------- CA7


def test_35_ca7_spec_writer_targets_mvp():
    """@35 CA7 spec-writer crea los planes nuevos en specs/mvp-0.0/ y mira todas las carpetas."""
    text = read(AGENTS / "spec-writer.md")
    lines = text.splitlines()

    new_step = [ln for ln in lines if ln.startswith("3. `@new`")]
    assert len(new_step) == 1, new_step
    assert MVP_SLUG_PATH in new_step[0], new_step[0]

    header = [ln for ln in lines if "Cabecera `Spec: @NN`" in ln]
    assert len(header) == 1, header
    assert MVP_SLUG_PATH in header[0], header[0]

    output = [ln for ln in lines if ln.startswith("SPEC: @NN") and "PLAN:" in ln]
    assert len(output) == 1, output
    assert "PLAN: " + MVP_SLUG_PATH in output[0], output[0]

    assert "se crea en docs/plans/specs/mvp-0.0/" in text
    assert "todas las carpetas de etapa" in text
    assert BETA2_SLUG_PATH not in text


# --------------------------------------------------------------------------- CA8


def test_35_ca8_metareadme_and_template():
    """@35 CA8 METAREADME describe las tres carpetas y, como la plantilla, apunta a mvp-0.0."""
    require_local_doc(METAREADME)
    require_local_doc(TEMPLATE)
    text = read(METAREADME)

    stages = section(text, "Carpetas de etapa")
    for needle in (
        *(f"specs/{stage}/" for stage in STAGES),
        "@01–@19",
        "@20–@34",
        "@35",
        "continua",
    ):
        assert needle in stages, needle
    # la etiqueta `@35 CA8` no cuenta como mención de los planes desde @35
    prose = re.sub(r"<!--.*?-->", "", stages, flags=re.DOTALL)
    assert "@35" in prose, prose
    assert "no se mueven" not in stages

    flow = [
        ln
        for ln in text.splitlines()
        if ln.lstrip().startswith("|") and "/spec-creator @new" in ln
    ]
    assert len(flow) == 1, flow
    assert MVP_SLUG_PATH in flow[0], flow[0]

    line2 = read(TEMPLATE).splitlines()[1]
    assert MVP_SLUG_PATH in line2, line2


def test_35_ca8_risks_and_api_manual():
    """@35 CA8 R-12-tests cita el plan @12 en beta-1-0 y el §9 del manual de la API, mvp-0.0."""
    require_local_doc(RISKS)
    require_local_doc(API_MANUAL)

    row = only_line(read(RISKS), "| R-12-tests |")
    assert "docs/plans/specs/beta-1-0/12-chat-stream-endpoint.md" in row, row

    s9 = section(read(API_MANUAL), "9. Rutas y funcionalidades futuras")
    assert "docs/plans/specs/mvp-0.0/" in s9
    assert "docs/plans/specs/beta-2-0/" not in s9


# --------------------------------------------------------------------------- CA9


def test_35_ca9_no_old_paths_to_moved_plans():
    """@35 CA9 los 10 comentarios usan beta-1-0 y ningún archivo versionado cita la ruta anterior."""
    missing = [
        rel
        for rel, plan in COMMENT_PLANS.items()
        if f"docs/plans/specs/beta-1-0/{plan}" not in read(ROOT / rel)
    ]
    assert missing == []

    # Igual que test_21_ca9_local_docs_untracked.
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

    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "server", "client", ".claude", "CLAUDE.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    ).stdout
    files = [rel for rel in listed.split("\0") if rel]
    assert "CLAUDE.md" in files

    hits: list[str] = []
    for rel in files:
        path = ROOT / rel
        if not path.is_file():  # borrado en la copia de trabajo
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if OLD_PLAN_RE.search(line):
                hits.append(f"{rel}:{n}")
    assert hits == []


# --------------------------------------------------------------------------- CA10


def test_35_ca10_hook_blocks_approval_in_mvp_folder(tmp_path):
    """@35 CA10 Edit, Write (ruta inexistente) y MultiEdit con el estado aprobado en mvp-0.0 → exit 2."""
    target = tmp_path / "docs" / "plans" / "specs" / "mvp-0.0" / "36-x.md"
    assert not target.exists()
    change = {"old_string": STATE_DRAFT, "new_string": STATE_APPROVED}
    other = {"old_string": "Fecha: 2026-01-01", "new_string": "Fecha: 2026-01-02"}
    inputs = {
        "Edit": change,
        "Write": {"content": f"# Plan\nSpec: @36 · {STATE_APPROVED}\n"},
        "MultiEdit": {"edits": [other, change]},
    }
    for tool, tool_input in inputs.items():
        payload = {
            "tool_name": tool,
            "tool_input": {"file_path": str(target), **tool_input},
        }
        res = subprocess.run(
            ["bash", str(HOOK)],
            input=json.dumps(payload),
            check=False,
            text=True,
            capture_output=True,
            timeout=30,
        )
        assert res.returncode == 2, (tool, res.returncode, res.stderr)
        assert res.stderr.startswith("BLOQUEADO:"), (tool, res.stderr)


# --------------------------------------------------------------------------- CA11


def test_35_ca11_previous_tests_kept_and_not_skipped():
    """@35 CA11 los 45 tests de @18, @19 y @20 siguen definidos y ninguno se salta."""
    assert sum(len(names) for names in KEPT_TESTS.values()) == 45
    for fname, names in KEPT_TESTS.items():
        src = read(TESTS_DIR / fname)
        for name in names:
            assert re.search(rf"^def {name}\(", src, re.MULTILINE), (fname, name)
        hits = [
            ln
            for ln in src.splitlines()
            if SKIP_RE.search(ln)
            and not (fname == "test_20_stage_beta_2_0.py" and "skip_re" in ln)
        ]
        assert hits == [], (fname, hits)
