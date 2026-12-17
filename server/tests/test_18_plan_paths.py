"""Tests de @18: planes en docs/plans/specs/ y hook de aprobación con SPECS_DIR.

Plan: docs/plans/specs/beta-1-0/18-repo-layout-client-server-wiki.md.
Solo leen archivos del repo como texto y ejecutan el hook con `bash` y un JSON
simulado por stdin; todas las rutas de los payloads cuelgan de tmp_path. Sin red.
Este archivo es el único exento del grep de rutas viejas (CA6).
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
METAREADME = PLANS / "METAREADME.md"
OLD_METAREADME = ROOT / "docs" / "META-README.md"
RISKS = ROOT / "docs" / "RISKS.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
AGENTS = ROOT / ".claude" / "agents"
COMMANDS = ROOT / ".claude" / "commands"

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
EXPECTED_PLAN_IDS = [f"{i:02d}" for i in range(1, 20)]  # 01–19 al momento del commit

# Se arman por partes para no escribir el estado literal de un plan en este archivo.
STATE_DRAFT = "Estado: " + "borrador"
STATE_APPROVED = "Estado: " + "aprobado"

OLD_PATH_RE = re.compile(r"docs/plans/(\d{2}|NN|\[0-9\])")
OLD_META_RE = re.compile(r"docs/META-README")
SELF = Path(__file__).resolve()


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


def assert_blocked(res: subprocess.CompletedProcess) -> None:
    assert res.returncode == 2, (res.returncode, res.stderr)
    assert res.stderr.startswith("BLOQUEADO:"), res.stderr


def section(text: str, heading_prefix: str) -> str:
    """Devuelve el cuerpo de la sección `## <heading_prefix>…` hasta el siguiente `## `."""
    lines = text.splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].startswith(heading_prefix)
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def scanned_files() -> list[Path]:
    """Lista SCANNED de §2 del plan @18 (sin node_modules/ ni .next/)."""
    files: set[Path] = set()

    def add_glob(base: Path, pattern: str) -> None:
        if not base.exists():
            return
        for p in base.glob(pattern):
            if not p.is_file():
                continue
            parts = set(p.relative_to(ROOT).parts)
            if "node_modules" in parts or ".next" in parts or "__pycache__" in parts:
                continue
            files.add(p.resolve())

    add_glob(ROOT / "server", "**/*.py")
    add_glob(ROOT / "server" / "tests", "**/*.py")
    add_glob(ROOT / "client" / "app", "**/*")
    add_glob(ROOT / "client" / "lib", "**/*")
    add_glob(ROOT / "client" / "__tests__", "**/*")
    add_glob(ROOT / ".github" / "workflows", "*.yml")
    for ext in ("md", "sh", "json"):
        add_glob(ROOT / ".claude", f"**/*.{ext}")
    for single in (ROOT / "Makefile", CLAUDE_MD, PLANS / "_TEMPLATE.md"):
        if single.is_file():
            files.add(single.resolve())
    files.discard(SELF)
    return sorted(files)


# --------------------------------------------------------------------------- CA2


def test_18_ca2_plans_folder_layout():
    """@18 CA2 docs/plans/ solo tiene METAREADME.md, _TEMPLATE.md y specs/; specs/beta-1-0/ tiene 01–19."""
    require_local_doc(PLANS)  # @21 CA10
    root_entries = {p.name for p in PLANS.iterdir()}
    assert root_entries == {"METAREADME.md", "_TEMPLATE.md", "specs"}, sorted(
        root_entries
    )
    assert SPECS.is_dir()
    assert not list(PLANS.glob("[0-9][0-9]-*.md"))

    by_id: dict[str, list[str]] = {}
    first_stage = SPECS / "beta-1-0"  # @35 CA11
    for p in first_stage.glob("[0-9][0-9]-*.md"):
        by_id.setdefault(p.name[:2], []).append(p.name)
    for plan_id in EXPECTED_PLAN_IDS:
        assert len(by_id.get(plan_id, [])) == 1, (plan_id, by_id.get(plan_id))
    assert (first_stage / "19-client-server-wiki-layout.md").is_file()
    assert (first_stage / "18-repo-layout-client-server-wiki.md").is_file()
    assert not OLD_METAREADME.exists()


# --------------------------------------------------------------------------- CA3


def test_18_ca3_metareadme_historical_note():
    """@18 CA3 METAREADME.md tiene la nota histórica de rutas y la tabla del flujo con specs/mvp-0.0/."""
    require_local_doc(METAREADME)  # @21 CA10
    assert METAREADME.is_file()
    text = METAREADME.read_text(encoding="utf-8")
    assert re.search(r"^## Nota histórica de rutas\s*$", text, re.MULTILINE)

    note = section(text, "Nota histórica de rutas")
    plan_rows = [
        line
        for line in note.splitlines()
        if "docs/plans/NN-<slug>.md" in line and "docs/plans/specs/NN-<slug>.md" in line
    ]
    assert plan_rows, note
    meta_rows = [
        line
        for line in note.splitlines()
        if "docs/META-README.md" in line and "docs/plans/METAREADME.md" in line
    ]
    assert meta_rows, note

    flow_rows = [
        line
        for line in text.splitlines()
        if line.lstrip().startswith("|")
        and "/spec-creator" in line
        # @35 CA11
        and re.search(r"docs/plans/specs/mvp-0\.0/NN-<slug>\.md", line)
    ]
    assert flow_rows


# --------------------------------------------------------------------------- CA4


def test_18_ca4_hook_blocks_approval_edit(tmp_path):
    """@18 CA4 Edit que pone el estado aprobado en docs/plans/specs/18-x.md → exit 2."""
    target = tmp_path / "docs" / "plans" / "specs" / "18-x.md"
    assert_blocked(run_hook(edit_payload(target)))


def test_18_ca4_hook_blocks_approval_write(tmp_path):
    """@18 CA4 Write (ruta inexistente) con el estado aprobado en specs/ → exit 2."""
    target = tmp_path / "docs" / "plans" / "specs" / "18-x.md"
    assert not target.exists()
    payload = {
        "tool_name": "Write",
        "tool_input": {
            "file_path": str(target),
            "content": f"# Plan\nSpec: @18 · {STATE_APPROVED}\n",
        },
    }
    assert_blocked(run_hook(payload))


def test_18_ca4_hook_blocks_approval_multiedit(tmp_path):
    """@18 CA4 MultiEdit donde una de las edits trae el estado aprobado → exit 2."""
    target = tmp_path / "docs" / "plans" / "specs" / "18-x.md"
    payload = {
        "tool_name": "MultiEdit",
        "tool_input": {
            "file_path": str(target),
            "edits": [
                {"old_string": "Fecha: 2026-01-01", "new_string": "Fecha: 2026-01-02"},
                {"old_string": STATE_DRAFT, "new_string": STATE_APPROVED},
            ],
        },
    }
    assert_blocked(run_hook(payload))


def test_18_ca4_hook_allows_template_metareadme_and_others(tmp_path):
    """@18 CA4 el mismo Edit sobre _TEMPLATE.md, METAREADME.md u otra/18-x.md → exit 0."""
    for target in (
        tmp_path / "docs" / "plans" / "_TEMPLATE.md",
        tmp_path / "docs" / "plans" / "METAREADME.md",
        tmp_path / "otra" / "18-x.md",
    ):
        res = run_hook(edit_payload(target))
        assert res.returncode == 0, (target, res.returncode, res.stderr)


# --------------------------------------------------------------------------- CA5


def test_18_ca5_specs_dir_single_constant():
    """@18 CA5 una sola asignación SPECS_DIR, regex con re.escape(SPECS_DIR) y sin otros literales."""
    code = HOOK.read_text(encoding="utf-8")
    assignments = re.findall(
        r'^\s*SPECS_DIR\s*=\s*"docs/plans/specs"\s*$', code, re.MULTILINE
    )
    assert len(assignments) == 1, assignments
    assert len(re.findall(r"^\s*SPECS_DIR\s*=", code, re.MULTILINE)) == 1
    assert re.search(
        r're\.escape\(SPECS_DIR\)\s*\+\s*r?"/\(\?:\[\^/\]\+/\)\*\[\^/\]\+\\\.md\$"',
        code,
    )

    for line in code.splitlines():
        if "docs/plans/" not in line or re.match(r"^\s*SPECS_DIR\s*=", line):
            continue
        assert not re.search(
            r"re\.(compile|search|match|fullmatch|findall|sub)\(", line
        ), line


def test_18_ca5_hook_still_blocks_env_read(tmp_path):
    """@18 CA5 Read de tmp_path/.env sigue bloqueado."""
    payload = {"tool_name": "Read", "tool_input": {"file_path": str(tmp_path / ".env")}}
    assert_blocked(run_hook(payload))


def test_18_ca5_hook_still_blocks_gaps_write(tmp_path):
    """@18 CA5 Write en tmp_path/logs/gaps.jsonl sigue bloqueado."""
    payload = {
        "tool_name": "Write",
        "tool_input": {
            "file_path": str(tmp_path / "logs" / "gaps.jsonl"),
            "content": "{}\n",
        },
    }
    assert_blocked(run_hook(payload))


def test_18_ca5_hook_still_blocks_commit_without_prefix():
    """@18 CA5 git commit sin prefijo [@NN] sigue bloqueado (el hook no ejecuta el comando)."""
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": 'git commit -m "sin prefijo"'},
    }
    assert_blocked(run_hook(payload))


# --------------------------------------------------------------------------- CA6


def test_18_ca6_no_old_plan_paths():
    """@18 CA6 ninguna línea de SCANNED cita rutas viejas de planes ni docs/META-README."""
    files = scanned_files()
    assert files
    hits: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if OLD_PATH_RE.search(line) or OLD_META_RE.search(line):
                hits.append(f"{path.relative_to(ROOT)}:{n}")
    assert not hits, hits


# --------------------------------------------------------------------------- CA7


def test_18_ca7_meta_layer_uses_specs_dir():
    """@18 CA7 agentes, comandos y CLAUDE.md nombran docs/plans/specs/ y sus carpetas de etapa."""
    for name in AGENT_NAMES:
        text = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
        assert "Glob docs/plans/specs/**/NN-*.md" in text, name  # @20

    for name in COMMAND_NAMES:
        text = (COMMANDS / f"{name}.md").read_text(encoding="utf-8")
        assert "@docs/plans/specs/beta-1-0/NN-*.md" in text, name  # @35 CA11

    writer = (AGENTS / "spec-writer.md").read_text(encoding="utf-8")
    assert "Glob docs/plans/specs/**/[0-9]*-*.md" in writer  # @20
    assert "docs/plans/specs/mvp-0.0/NN-<slug>.md" in writer  # @35 CA11

    reviewer = (AGENTS / "spec-reviewer.md").read_text(encoding="utf-8")
    assert "PLAN: <ruta real" in reviewer  # @20

    claude = CLAUDE_MD.read_text(encoding="utf-8")
    plan_path = re.compile(r"docs/plans/specs/mvp-0\.0/NN-<slug>\.md")  # @35 CA11
    assert plan_path.search(section(claude, "Trazabilidad por spec"))
    rule1 = [
        line
        for line in section(claude, "Reglas para Claude Code").splitlines()
        if line.startswith("1.")
    ]
    assert rule1 and plan_path.search(rule1[0]), rule1
    repo_map = [
        line
        for line in section(claude, "Mapa del repo").splitlines()
        if "docs/plans/" in line
    ]
    assert any(
        "specs/" in line and "METAREADME.md" in line and "_TEMPLATE.md" in line
        for line in repo_map
    ), repo_map


# --------------------------------------------------------------------------- CA8


def _risk_row(text: str, risk_id: str) -> list[str]:
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == risk_id:
            return cells
    raise AssertionError(f"fila {risk_id} no encontrada en docs/RISKS.md")


def test_18_ca8_risks_updated():
    """@18 CA8 R-hook-regex y R-hook-edit cerrados; R-paths anota el cierre de docs/plans/NN- en @18."""
    require_local_doc(RISKS)  # @21 CA10
    text = RISKS.read_text(encoding="utf-8")
    for risk_id in ("R-hook-regex", "R-hook-edit"):
        row = _risk_row(text, risk_id)
        assert row[-1].strip("* ").lower() == "cerrado", (risk_id, row[-1])

    row = " | ".join(_risk_row(text, "R-paths"))
    assert "@18" in row
    assert "docs/plans/NN-" in row
    assert re.search(r"cerr", row, re.IGNORECASE), row
