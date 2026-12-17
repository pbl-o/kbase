"""Tests de @19: reestructura del repo en client/ + server/ + wiki/.

Plan: docs/plans/specs/beta-1-0/19-client-server-wiki-layout.md.
Este archivo se escribe antes del movimiento (en `tests/`) y lo mueve la
implementación con `git mv tests server/tests`; por eso ROOT = parents[2].
Sin red: el proveedor gemini_free es un doble inyectado por `provider_factories`
y las wikis de `wiki/demo` y `wiki/official` de CA4 son sintéticas en tmp_path.
Ningún test lee el contenido de `wiki/official/` del repo.
Este archivo es el único exento del grep de rutas viejas (CA2).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import require_local_doc  # @21 CA10

SELF = Path(__file__).resolve()
ROOT = SELF.parents[2]  # <repo>/server/tests/test_19_repo_layout.py
SERVER = ROOT / "server"
CLIENT = ROOT / "client"
WIKI = ROOT / "wiki"
FIXTURE_WIKI = SERVER / "tests" / "fixtures" / "wiki"
HOOK = ROOT / ".claude" / "hooks" / "protect-sensitive.sh"
SETTINGS_JSON = ROOT / ".claude" / "settings.json"
SETTINGS_PROPOSAL = ROOT / "docs" / "reports" / "2026-12-07-settings-proposal.md"
RISKS = ROOT / "docs" / "RISKS.md"
CLAUDE_MD = ROOT / "CLAUDE.md"

SECRET = "sk-test-SECRET-19"
GUARD_CODE = "free_chain_requires_synthetic_wiki"

# CA2: patrones de rutas viejas (se arman por partes para no auto-coincidir).
OLD_PATH_PATTERNS = (
    re.compile(r"(?<![\w./-])" + "api" + "/"),
    re.compile(r"(?<![\w./-])" + "web" + "/"),
    re.compile("demo" + "/" + "wiki"),
)
# CA9: además, carpetas que pasaron a server/.
OLD_TOP_DIRS = re.compile(r"(?<![\w./-])(tests|prompts|messages|eval|logs)/")

# CA7: sha256 de `server/pyproject.toml`. @23 CA5 lo recalcula al sumar
# `psycopg[binary]`; @24 CA15 al sumar `argon2-cffi` (línea
# `dependencies = [...]  # @14 CA21 · @23 CA5 · @24 CA15`).
PYPROJECT_SHA256 = "2baa84c64e38dbc3f5bed830e64b2edadef69ad8468797d639272048ff4808a9"

# CA7: claves de pnpm-workspace.yaml que no deben cambiar (valores al aprobar @19).
WORKSPACE_FROZEN = {
    "minimumReleaseAge": 4320,
    "minimumReleaseAgeExclude": [],
    "blockExoticSubdeps": True,
    "trustPolicy": "no-downgrade",
    "strictDepBuilds": True,
    "allowBuilds": {},
    "saveExact": True,
    "engineStrict": True,
}


# --------------------------------------------------------------------------- helpers


def _bootstrap():
    return importlib.import_module("bootstrap")


class _Provider:
    """Proveedor doble inerte: el arranque no debe llamar al modelo."""

    def complete(self, model, messages, tools, timeout_s):  # pragma: no cover
        raise AssertionError("no model call expected during bootstrap")

    def stream(self, model, messages, tools, timeout_s):  # pragma: no cover
        raise AssertionError("no model call expected during bootstrap")


class FactorySpy:
    def __init__(self) -> None:
        self.keys: list[str] = []

    def __call__(self, key: str):
        self.keys.append(key)
        return _Provider()


def _synthetic_wiki(target: Path, page_id: str) -> None:
    """Wiki mínima sintética: `_index.md` + una página con frontmatter válido."""
    target.mkdir(parents=True)
    (target / "_index.md").write_text(
        f"# Wiki sintética de prueba\n\n- {page_id}: Página sintética — pregunta X\n",
        "utf-8",
    )
    (target / f"{page_id}.md").write_text(
        f"---\nid: {page_id}\ntitle: Página sintética\n---\nTEXTO_SINTETICO_19\n",
        "utf-8",
    )


def _make_root(tmp_path: Path) -> Path:
    """Raíz sintética con el layout nuevo de @19."""
    root = tmp_path / "root"
    srv = root / "server"
    srv.mkdir(parents=True)
    shutil.copy(SERVER / "chains.yaml", srv / "chains.yaml")
    (srv / "messages").mkdir()
    shutil.copy(SERVER / "messages" / "es-CL.yaml", srv / "messages" / "es-CL.yaml")
    shutil.copytree(SERVER / "prompts", srv / "prompts")
    shutil.copytree(
        FIXTURE_WIKI,
        srv / "tests" / "fixtures" / "wiki",
        ignore=shutil.ignore_patterns(".ruff_cache", "__pycache__"),
    )
    (srv / "logs").mkdir()
    _synthetic_wiki(root / "wiki" / "demo", "demo-sintetica")
    _synthetic_wiki(root / "wiki" / "official", "oficial-sintetica")
    return root


def _env(root: Path, **extra) -> dict[str, str]:
    env = {"GEMINI_API_KEY": SECRET, "KB_ROOT": str(root), "KB_CHAIN": "beta_free"}
    env.update(extra)
    return env


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _skip_part(path: Path) -> bool:
    parts = set(path.relative_to(ROOT).parts)
    return bool(
        parts & {"node_modules", ".next", ".venv", "__pycache__", ".ruff_cache"}
    )


def scanned_files() -> list[Path]:
    """Lista SCANNED de §2 "Alcance del grep (CA2)" del plan @19."""
    files: set[Path] = set()

    def add_glob(base: Path, pattern: str) -> None:
        if not base.exists():
            return
        for p in base.glob(pattern):
            if p.is_file() and not _skip_part(p):
                files.add(p.resolve())

    add_glob(SERVER, "**/*.py")
    for single in ("chains.yaml", "pyproject.toml"):
        add_glob(SERVER, single)
    for sub in ("app", "lib", "__tests__"):
        add_glob(CLIENT / sub, "**/*")
    add_glob(CLIENT, "*.ts")
    add_glob(CLIENT, "*.json")
    add_glob(ROOT / ".github" / "workflows", "*.yml")
    for ext in ("md", "sh", "json"):
        add_glob(ROOT / ".claude", f"**/*.{ext}")
    for single in (
        ROOT / "Makefile",
        ROOT / ".gitignore",
        ROOT / "pnpm-workspace.yaml",
        CLAUDE_MD,
        ROOT / "docs" / "plans" / "_TEMPLATE.md",
    ):
        if single.is_file():
            files.add(single.resolve())
    files.discard(SELF)
    return sorted(files)


def _hits(path: Path, patterns) -> list[str]:
    out: list[str] = []
    text = path.read_text("utf-8", errors="replace")
    for n, line in enumerate(text.splitlines(), 1):
        if any(p.search(line) for p in patterns):
            out.append(f"{_rel(path)}:{n}: {line.strip()[:120]}")
    return out


def _section(text: str, heading: str) -> str:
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


def _risk_row(text: str, risk_id: str) -> list[str]:
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and cells and cells[0] == risk_id:
            return cells
    raise AssertionError(f"fila {risk_id} no encontrada en docs/RISKS.md")


# --------------------------------------------------------------------------- CA2


def test_19_ca2_no_old_paths_in_scanned_files():
    """@19 CA2 ninguna línea de SCANNED nombra las rutas viejas de api, web ni la demo."""
    files = scanned_files()
    assert SERVER.is_dir() and CLIENT.is_dir(), "falta el layout server/ + client/"
    assert any(p.parent == SERVER for p in files)
    assert any(CLIENT in p.parents for p in files)
    hits = [h for p in files for h in _hits(p, OLD_PATH_PATTERNS)]
    assert hits == [], "\n".join(hits)


# --------------------------------------------------------------------------- CA3


def test_19_ca3_settings_defaults_under_server(tmp_path):
    """@19 CA3 load_settings({}) cuelga los defaults de server/ y KB_* resuelven como en @04."""
    config = importlib.import_module("config")
    assert Path(config.__file__).resolve() == SERVER / "config.py"

    s = config.load_settings({})
    root = Path(config.__file__).resolve().parents[1]
    assert s.repo_root == root == ROOT
    assert s.chains_path == root / "server" / "chains.yaml"
    assert s.prompts_dir == root / "server" / "prompts"
    assert s.messages_path == root / "server" / "messages" / "es-CL.yaml"
    assert s.logs_dir == root / "server" / "logs"
    assert s.wiki_dir == root / "server" / "tests" / "fixtures" / "wiki"  # D-a

    # KB_ROOT absoluto: los mismos defaults bajo la nueva raíz
    t = config.load_settings({"KB_ROOT": str(tmp_path)})
    assert t.repo_root == tmp_path
    assert t.chains_path == tmp_path / "server" / "chains.yaml"
    assert t.prompts_dir == tmp_path / "server" / "prompts"
    assert t.messages_path == tmp_path / "server" / "messages" / "es-CL.yaml"
    assert t.logs_dir == tmp_path / "server" / "logs"
    assert t.wiki_dir == tmp_path / "server" / "tests" / "fixtures" / "wiki"

    # Sobrescrituras relativas contra repo_root, absolutas tal cual, vacías = sin definir
    u = config.load_settings(
        {
            "KB_ROOT": str(tmp_path),
            "KB_WIKI_DIR": "wiki/demo",
            "KB_LOGS_DIR": "/var/kb-logs",
            "KB_MESSAGES_PATH": "otro/es.yaml",
        }
    )
    assert u.wiki_dir == tmp_path / "wiki" / "demo"
    assert u.logs_dir == Path("/var/kb-logs")
    assert u.messages_path == tmp_path / "otro" / "es.yaml"
    assert config.load_settings({"KB_ROOT": str(tmp_path), "KB_WIKI_DIR": ""}) == t


def test_19_ca3_eval_dir_under_server(tmp_path, capsys):
    """@19 CA3 eval_harness lee las preguntas de <root>/server/eval, no de <root>/eval."""
    eh = importlib.import_module("eval_harness")
    question = {
        "id": "q1",
        "question": "PREGUNTA_SINTETICA_19",
        "expected_pages": ["alfa"],
        "expect": "answer",
        "specs": ["19"],
    }
    line = json.dumps(question, ensure_ascii=False) + "\n"

    calls: list[str] = []

    def factory(chain):
        calls.append(chain)
        raise eh.PipelineUnavailable()

    # a) layout nuevo: preguntas y cadenas bajo server/
    root = tmp_path / "nuevo"
    (root / "server" / "eval").mkdir(parents=True)
    (root / "server" / "eval" / "questions.jsonl").write_text(line, "utf-8")
    shutil.copy(SERVER / "chains.yaml", root / "server" / "chains.yaml")
    code = eh.main(
        ["--chain", "dev", "--spec", "19"],
        {"KB_ROOT": str(root)},
        pipeline_factory=factory,
    )
    _, err = capsys.readouterr()
    assert code == 2
    assert eh.MSG_PIPELINE_UNAVAILABLE in err, err
    assert calls == ["dev"]

    # b) layout viejo: <root>/eval ya no se lee
    old = tmp_path / "viejo"
    (old / "eval").mkdir(parents=True)
    (old / "eval" / "questions.jsonl").write_text(line, "utf-8")
    (old / "server").mkdir()
    shutil.copy(SERVER / "chains.yaml", old / "server" / "chains.yaml")
    code = eh.main(
        ["--chain", "dev", "--spec", "19"],
        {"KB_ROOT": str(old)},
        pipeline_factory=factory,
    )
    _, err = capsys.readouterr()
    assert code == 2
    assert eh.MSG_QUESTIONS_MISSING in err, err
    assert calls == ["dev"]


# --------------------------------------------------------------------------- CA4


def test_19_ca4_beta_free_default_fixture(tmp_path):
    """@19 CA4 beta_free sin KB_WIKI_DIR arranca con server/tests/fixtures/wiki."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    spy = FactorySpy()
    comps = bs.build_components(_env(root), provider_factories={"gemini_free": spy})
    assert comps is not None
    assert spy.keys == [SECRET]


@pytest.mark.parametrize("variant", ["relative", "absolute"])
def test_19_ca4_beta_free_wiki_demo(tmp_path, variant):
    """@19 CA4 beta_free con KB_WIKI_DIR=wiki/demo (relativo o absoluto) arranca."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    wiki = "wiki/demo" if variant == "relative" else str(root / "wiki" / "demo")
    spy = FactorySpy()
    comps = bs.build_components(
        _env(root, KB_WIKI_DIR=wiki), provider_factories={"gemini_free": spy}
    )
    assert comps is not None
    assert spy.keys == [SECRET]


@pytest.mark.parametrize("variant", ["relative", "absolute"])
def test_19_ca4_beta_free_rejects_wiki_official(tmp_path, variant):
    """@19 CA4 beta_free con KB_WIKI_DIR=wiki/official -> BootstrapError del guardia, sin proveedor."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    wiki = "wiki/official" if variant == "relative" else str(root / "wiki" / "official")
    spy = FactorySpy()
    with pytest.raises(bs.BootstrapError) as exc:
        bs.build_components(
            _env(root, KB_WIKI_DIR=wiki), provider_factories={"gemini_free": spy}
        )
    assert exc.value.code == GUARD_CODE
    assert spy.keys == []


def test_19_ca4_synthetic_dirs():
    """@19 CA4 SYNTHETIC_WIKI_DIRS es exactamente la fixture bajo server/ y wiki/demo."""
    bs = _bootstrap()
    assert bs.SYNTHETIC_WIKI_DIRS == ("server/tests/fixtures/wiki", "wiki/demo")


# --------------------------------------------------------------------------- CA5


def test_19_ca5_wiki_unit_layout():
    """@19 CA5 wiki/ tiene demo/, demo-source/, official/.gitkeep, README.md y la demo completa."""
    assert not WIKI.is_symlink(), "wiki no debe ser un symlink"
    assert WIKI.is_dir()
    assert (WIKI / "demo").is_dir() and not (WIKI / "demo").is_symlink()
    assert (WIKI / "demo-source").is_dir()
    assert (WIKI / "official" / ".gitkeep").is_file()
    assert (WIKI / "README.md").is_file()

    from wiki_tools import WikiReader

    reader = WikiReader(WIKI / "demo")
    pages = reader.list_pages()
    ids = [p.id for p in pages]
    assert reader.skipped == ()
    assert len(ids) == len(set(ids)) == 31  # mismos ids que @16 CA5
    assert (WIKI / "demo" / "_index.md").is_file()
    assert reader.read_index().strip()


def test_19_ca5_no_root_demo_nor_wiki_symlink():
    """@19 CA5 no existe demo/ en la raíz y wiki no es symlink."""
    assert not (ROOT / "demo").exists()
    assert not WIKI.is_symlink()


# --------------------------------------------------------------------------- CA6

GITIGNORE_REMOVED = (
    "logs/*",
    "!logs/.gitkeep",
    "eval/results/*",
    "!eval/results/.gitkeep",
    "api/.venv/",
    "web/.next/",
    "web/next-env.d.ts",
    "/wiki",
)
GITIGNORE_ADDED = (
    "server/.venv/",
    "client/.next/",
    "server/logs/*",
    "!server/logs/.gitkeep",
    "server/eval/results/*",
    "!server/eval/results/.gitkeep",
    "client/next-env.d.ts",
    "wiki/official/*",
    "!wiki/official/.gitkeep",
)
# Líneas no relacionadas que deben seguir tal cual.
GITIGNORE_KEPT = (
    ".env",
    ".env.*",
    "!.env.example",
    "node_modules/",
    ".bootstrap/",
    ".ruff_cache/",
    "__pycache__/",
    "# @02 CA7",
    "*.tsbuildinfo",
)
GITIGNORE_21 = ("docs/plans/", "docs/reports/", "docs/RISKS.md")  # @21 CA8


def test_19_ca6_gitignore_lines():
    """@19 CA6 .gitignore pierde las líneas viejas, gana las nuevas y el resto no cambia."""
    lines = (ROOT / ".gitignore").read_text("utf-8").splitlines()
    for old in GITIGNORE_REMOVED:
        assert old not in lines, old
    for new in GITIGNORE_ADDED:
        assert new in lines, new
    for kept in GITIGNORE_KEPT:
        assert kept in lines, kept
    rules = {ln for ln in lines if ln.strip() and not ln.startswith("#")}
    # @21 CA8 excepción declarada: el bloque de docs locales solo se acepta justo
    # después de su comentario `# @21 CA8`; fuera de ese bloque sigue fallando.
    if any(
        ln.startswith("#")
        and "# @21 CA8" in ln
        and tuple(lines[i + 1 : i + 1 + len(GITIGNORE_21)]) == GITIGNORE_21
        for i, ln in enumerate(lines)
    ):
        rules -= set(GITIGNORE_21)
    rules.discard("docs/manuals/")  # manuales locales desde 2026-12-15
    expected = set(GITIGNORE_ADDED) | {
        k for k in GITIGNORE_KEPT if not k.startswith("#")
    }
    assert rules == expected, sorted(rules ^ expected)


# --------------------------------------------------------------------------- CA7

MAKE_LINES = (
    (
        "\t@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; then "
        "cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; "
        'else echo "sin tests todavía"; fi'
    ),
    "\tcd client && pnpm exec vitest run",
    (
        "\tcd server && uv run ruff check --config pyproject.toml . && "
        "uv run ruff format --check --config pyproject.toml ."
    ),
    "\tcd client && pnpm run format:check && pnpm run typecheck",
    (
        '\t@test -n "$(CHAIN)" -a -n "$(SPEC)" || '
        '(echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)'
    ),
    "\tcd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)",
)


def test_19_ca7_makefile_ci_workspace_pyproject():
    """@19 CA7 recetas del Makefile, CI en server/, workspace con client y pyproject idéntico."""
    make_lines = (ROOT / "Makefile").read_text("utf-8").splitlines()
    for expected in MAKE_LINES:
        assert expected in make_lines, expected
    for target, tag in (("test", "@19 CA7"), ("lint", "@19 CA7"), ("eval", "@19 CA7")):
        head = next(ln for ln in make_lines if ln.startswith(f"{target}:"))
        assert tag in head, head

    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "working-directory: server" in ci
    assert "working-directory: api" not in ci
    assert "name: api deps" in ci and "name: web deps" in ci  # P4

    ws = yaml.safe_load((ROOT / "pnpm-workspace.yaml").read_text("utf-8"))
    assert ws["packages"] == ["client"]
    for key, value in WORKSPACE_FROZEN.items():
        assert ws.get(key) == value, key

    pyproject = SERVER / "pyproject.toml"
    assert pyproject.is_file()
    raw = pyproject.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == PYPROJECT_SHA256
    text = raw.decode("utf-8")
    assert 'pythonpath = ["."]' in text
    assert "exclude-newer-package" in text
    assert "no-build-package" in text
    assert not (ROOT / "api").exists()
    assert not (ROOT / "web").exists()


# --------------------------------------------------------------------------- CA8


def test_19_ca8_page_and_vitest_read_server_messages():
    """@19 CA8 page.tsx y el test Vitest de @17 leen server/messages/es-CL.yaml."""
    page = (CLIENT / "app" / "page.tsx").read_text("utf-8")
    assert 'path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml")' in page
    vitest = (CLIENT / "lib" / "__tests__" / "test_17_chat_screen.test.ts").read_text(
        "utf-8"
    )
    assert 'new URL("../../../server/messages/es-CL.yaml", import.meta.url)' in vitest
    # La URL relativa al archivo de test resuelve al YAML real.
    assert (
        CLIENT / "lib" / "__tests__" / ".." / ".." / ".." / "server" / "messages"
    ).resolve() / "es-CL.yaml" == SERVER / "messages" / "es-CL.yaml"
    assert (SERVER / "messages" / "es-CL.yaml").is_file()


# --------------------------------------------------------------------------- CA9


def _meta_files() -> list[Path]:
    files = [CLAUDE_MD, ROOT / ".claude" / "hooks" / "auto-format.sh"]
    files += sorted((ROOT / ".claude" / "agents").glob("*.md"))
    files += sorted((ROOT / ".claude" / "commands").glob("*.md"))
    files += sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md"))
    return files


def test_19_ca9_meta_layer_paths():
    """@19 CA9 la capa meta nombra server/, client/ y wiki/ y ninguna carpeta vieja."""
    files = _meta_files()
    hits = [h for p in files for h in _hits(p, (*OLD_PATH_PATTERNS, OLD_TOP_DIRS))]
    assert hits == [], "\n".join(hits)

    # Los agentes buscan etiquetas en server/ client/
    for agent in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        for line in agent.read_text("utf-8").splitlines():
            if 'Grep "@NN"' in line and "`" in line.split('Grep "@NN"', 1)[1]:
                rest = line.split('Grep "@NN"', 1)[1]
                if " en `" in rest:
                    assert "server/" in rest and "client/" in rest, (
                        f"{agent.name}: {line}"
                    )

    tw = (ROOT / ".claude" / "agents" / "test-writer.md").read_text("utf-8")
    assert "server/tests/" in tw
    assert "client/**/__tests__/" in tw

    claude = CLAUDE_MD.read_text("utf-8")
    for needle in (
        "`client/`",
        "`server/`",
        "`wiki/`",
        "server/gateway.py",
        "server/providers/",
        "server/coverage.py",
        "server/logs/",
    ):
        assert needle in claude, needle

    fmt = (ROOT / ".claude" / "hooks" / "auto-format.sh").read_text("utf-8")
    assert "$ROOT/client/node_modules/.bin/prettier" in fmt
    assert "/client/" in fmt


# --------------------------------------------------------------------------- CA10


@pytest.mark.parametrize("name", ["gaps.jsonl", "traces.jsonl"])
def test_19_ca10_hook_still_protects_server_logs(tmp_path, name):
    """@19 CA10 el hook sin cambios bloquea (exit 2) un Write a server/logs/<log>."""
    target = tmp_path / "server" / "logs" / name
    payload = {
        "tool_name": "Write",
        "tool_input": {"file_path": str(target), "content": "{}\n"},
    }
    res = subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps(payload),
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert res.returncode == 2, (res.returncode, res.stderr)
    assert res.stderr.startswith("BLOQUEADO:"), res.stderr
    assert not target.exists()


# --------------------------------------------------------------------------- CA11


def test_19_ca11_messages_module_wins_over_folder():
    """@19 CA11 `messages` importa server/messages.py y no la carpeta server/messages/."""
    assert (SERVER / "messages").is_dir()
    mod = importlib.import_module("messages")
    assert mod.__file__ is not None
    assert mod.__file__.endswith("messages.py")
    assert Path(mod.__file__).resolve() == SERVER / "messages.py"
    assert hasattr(mod, "load_messages")


# --------------------------------------------------------------------------- CA13

OLD_DENY = '"Read(./logs/traces.jsonl)",'
NEW_DENY = '"Read(./server/logs/traces.jsonl)",'


def test_19_ca13_settings_deny_points_to_server_logs():
    """@19 CA13 settings.json niega Read de server/logs/traces.jsonl y ya no la ruta vieja (lo aplica una persona)."""
    text = SETTINGS_JSON.read_text("utf-8")
    deny = json.loads(text)["permissions"]["deny"]
    assert "Read(./server/logs/traces.jsonl)" in deny
    assert "Read(./logs/traces.jsonl)" not in deny


def test_19_ca13_settings_proposal_report():
    """@19 CA13 existe la propuesta con la línea vieja, la nueva, el motivo y los pasos manuales."""
    require_local_doc(SETTINGS_PROPOSAL)  # @21 CA10
    assert SETTINGS_PROPOSAL.is_file()
    text = SETTINGS_PROPOSAL.read_text("utf-8")
    assert OLD_DENY in text
    assert NEW_DENY in text
    assert "@19" in text


# --------------------------------------------------------------------------- CA14


def test_19_ca14_wiki_readme_sections():
    """@19 CA14 wiki/README.md tiene Estructura, Páginas, _index.md y Wiki sintética."""
    text = (WIKI / "README.md").read_text("utf-8")
    headings = [ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")]
    for h in ("Estructura", "Páginas", "_index.md", "Wiki sintética"):
        assert h in headings, headings

    estructura = _section(text, "Estructura")
    for folder in ("demo/", "demo-source/", "official/"):
        assert folder in estructura, folder

    paginas = _section(text, "Páginas")
    assert "server/wiki_tools.py" in paginas
    assert "@06" in paginas

    assert _section(text, "_index.md").strip()

    sintetica = _section(text, "Wiki sintética")
    assert "SYNTHETIC_WIKI_DIRS" in sintetica
    assert "official/" in sintetica


# --------------------------------------------------------------------------- CA15


def test_19_ca15_risks_updated():
    """@19 CA15 R-logs-mv cerrado, R-paths mitigado en @19 con pendientes, R-04-R2 abierto con nota D-a."""
    require_local_doc(RISKS)  # @21 CA10
    text = RISKS.read_text("utf-8")

    logs_mv = _risk_row(text, "R-logs-mv")
    assert "cerrado" in logs_mv[-1], logs_mv[-1]

    paths = _risk_row(text, "R-paths")
    assert "mitigado en @19" in paths[-1], paths[-1]
    row = " | ".join(paths)
    for pending in (
        "docs/reports/",
        "sources:",
        "public/glosario.md",
        "../extras",
        "wiki como servicio",  # @20: antes "@20"
    ):
        assert pending in row, pending

    r2 = _risk_row(text, "R-04-R2")
    assert "abierto" in r2[-1], r2[-1]
    assert (
        "valor por defecto se mantiene en la fixture (D-a); "
        "la demo se elige con `KB_WIKI_DIR=wiki/demo`"
    ) in " | ".join(r2)
