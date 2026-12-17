"""@16 CA1-CA6 tests for the demo wiki and the widened synthetic-wiki guard.

Plan: docs/plans/specs/beta-1-0/16-demo-wiki-beta.md. No network: the gemini_free factory is
a double injected through `provider_factories`. CA1-CA3 build synthetic roots
in tmp_path (copies of `tests/fixtures/wiki`); CA5/CA6 read `<repo>/wiki/demo`
(fictitious data, read-only). Modules under test are imported inside each test.
"""

from __future__ import annotations

import importlib
import logging
import re
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SYNTH_WIKI = REPO / "server" / "tests" / "fixtures" / "wiki"
DEMO_WIKI = REPO / "wiki" / "demo"
SECRET = "sk-test-SECRET-16"
LOGGER = "kb.bootstrap"
GUARD_CODE = "free_chain_requires_synthetic_wiki"

# @16 CA5 ids of the "Estructura de páginas" table (P1, 31 ids)
DEMO_PAGE_IDS = frozenset(
    {
        "labrador-retriever",
        "pastor-aleman",
        "golden-retriever",
        "bulldog-frances",
        "beagle",
        "caniche",
        "chihuahua",
        "husky-siberiano",
        "border-collie",
        "dachshund",
        "boxer",
        "rottweiler",
        "yorkshire-terrier",
        "shih-tzu",
        "doberman",
        "gran-danes",
        "pug",
        "cocker-spaniel-ingles",
        "schnauzer-miniatura",
        "san-bernardo",
        "bichon-maltes",
        "jack-russell-terrier",
        "akita-inu",
        "galgo",
        "pastor-australiano",
        "bulldog-ingles",
        "dalmata",
        "basset-hound",
        "samoyedo",
        "terranova",
        "razas-por-tamano",
    }
)
INDEX_LINE = re.compile(r"^- ([a-z0-9-]+):")


def _bootstrap():
    return importlib.import_module("bootstrap")


class _Provider:
    """Inert provider double: never used during assembly."""

    def complete(self, model, messages, tools, timeout_s):  # pragma: no cover
        raise AssertionError("no model call expected during bootstrap")

    def stream(self, model, messages, tools, timeout_s):  # pragma: no cover
        raise AssertionError("no model call expected during bootstrap")


class FactorySpy:
    def __init__(self) -> None:
        self.keys: list[str] = []
        self.provider = _Provider()

    def __call__(self, key: str):
        self.keys.append(key)
        return self.provider


def _make_root(tmp_path: Path, name: str = "root") -> Path:
    """Synthetic project root: config copies + fixtures wiki + wiki/demo copy."""
    root = tmp_path / name
    (root / "server").mkdir(parents=True)
    shutil.copy(REPO / "server" / "chains.yaml", root / "server" / "chains.yaml")
    shutil.copytree(REPO / "server" / "prompts", root / "server" / "prompts")
    (root / "server" / "messages").mkdir()
    shutil.copy(
        REPO / "server" / "messages" / "es-CL.yaml",
        root / "server" / "messages" / "es-CL.yaml",
    )
    shutil.copytree(SYNTH_WIKI, root / "server" / "tests" / "fixtures" / "wiki")
    shutil.copytree(SYNTH_WIKI, root / "wiki" / "demo")
    (root / "server" / "logs").mkdir()
    return root


def _env(root: Path, **extra) -> dict[str, str]:
    env = {
        "GEMINI_API_KEY": SECRET,
        "KB_ROOT": str(root),
        "KB_LOGS_DIR": str(root / "server" / "logs"),
    }
    env.update(extra)
    return env


def _bootstrap_messages(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOGGER]


# --- CA1 ---------------------------------------------------------------------


@pytest.mark.parametrize("variant", ["relative", "absolute", "dotdot"])
def test_16_ca1_demo_wiki_accepted_with_free_chain(tmp_path, caplog, variant):
    """@16 CA1 beta_free + KB_WIKI_DIR=wiki/demo (relative, absolute, wiki/../wiki/demo) -> ChatService."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    wiki = {
        "relative": "wiki/demo",
        "absolute": str(root / "wiki" / "demo"),
        "dotdot": "wiki/../wiki/demo",
    }[variant]
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    spy = FactorySpy()
    service = bs.build_service(
        _env(root, KB_WIKI_DIR=wiki), provider_factories={"gemini_free": spy}
    )
    assert type(service).__name__ == "ChatService", _bootstrap_messages(caplog)
    assert spy.keys == [SECRET]
    assert not any(GUARD_CODE in m for m in _bootstrap_messages(caplog))


# --- CA2 ---------------------------------------------------------------------


def test_16_ca2_fixtures_wiki_still_accepted(tmp_path, caplog):
    """@16 CA2 KB_WIKI_DIR absent (default tests/fixtures/wiki) still builds a ChatService."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    env = _env(root)
    assert "KB_WIKI_DIR" not in env
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    spy = FactorySpy()
    service = bs.build_service(env, provider_factories={"gemini_free": spy})
    assert type(service).__name__ == "ChatService", _bootstrap_messages(caplog)
    assert spy.keys == [SECRET]


# --- CA3 ---------------------------------------------------------------------


CA3_CASES = [
    "wiki",
    "demo",
    "demo_wiki_sub",
    "demo_wiki_sibling",
    "tests_fixtures",
    "abs_outside_root",
    "symlink_outside_to_real_wiki",
    "other_root_demo_wiki",
    "demo_wiki_is_symlink_to_wiki",
]


def _ca3_setup(tmp_path: Path, case: str) -> tuple[Path, str | None]:
    """Return (root, KB_WIKI_DIR) for a rejected case; every target folder exists."""
    root = _make_root(tmp_path)
    shutil.copytree(
        SYNTH_WIKI, root / "wiki" / "official"
    )  # stand-in for the real wiki (@19)
    if case == "wiki":
        return root, "wiki/official"
    if case == "demo":
        return root, "wiki"
    if case == "demo_wiki_sub":
        shutil.copytree(SYNTH_WIKI, root / "wiki" / "demo" / "sub")
        return root, "wiki/demo/sub"
    if case == "demo_wiki_sibling":
        shutil.copytree(SYNTH_WIKI, root / "wiki" / "demo-copia")
        return root, "wiki/demo-copia"
    if case == "tests_fixtures":
        return root, "server/tests/fixtures"
    if case == "abs_outside_root":
        outside = tmp_path / "outside-wiki"
        shutil.copytree(SYNTH_WIKI, outside)
        return root, str(outside)
    if case == "symlink_outside_to_real_wiki":
        link = tmp_path / "link-to-wiki"
        link.symlink_to(root / "wiki" / "official", target_is_directory=True)
        return root, str(link)
    if case == "other_root_demo_wiki":
        other = _make_root(tmp_path, "other-root")
        return root, str(other / "wiki" / "demo")
    if case == "demo_wiki_is_symlink_to_wiki":
        # P5 / D1b: wiki/demo itself is a symlink to <root>/wiki
        shutil.rmtree(root / "wiki" / "demo")
        (root / "wiki" / "demo").symlink_to(
            root / "wiki" / "official", target_is_directory=True
        )
        return root, "wiki/demo"
    raise AssertionError(case)


@pytest.mark.parametrize("case", CA3_CASES)
def test_16_ca3_other_dirs_rejected(tmp_path, caplog, case):
    """@16 CA3 beta_free with any wiki outside SYNTHETIC_WIKI_DIRS -> None, coded log only, no factory call."""
    bs = _bootstrap()
    root, wiki = _ca3_setup(tmp_path, case)
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    spy = FactorySpy()
    env = _env(root, KB_WIKI_DIR=wiki)
    assert bs.build_service(env, provider_factories={"gemini_free": spy}) is None
    assert spy.keys == []

    msgs = _bootstrap_messages(caplog)
    assert msgs == [f"bootstrap_failed code={GUARD_CODE} chain=beta_free"], msgs
    for r in caplog.records:
        if r.name == LOGGER:
            assert r.levelno == logging.WARNING
            assert str(tmp_path) not in r.getMessage() + repr(r.args)
            assert "/" not in r.getMessage()


def test_16_ca3_allowed_list_is_fixed():
    """@16 CA3 SYNTHETIC_WIKI_DIRS is exactly ("server/tests/fixtures/wiki", "wiki/demo")."""
    bs = _bootstrap()
    assert bs.SYNTHETIC_WIKI_DIRS == ("server/tests/fixtures/wiki", "wiki/demo")


# --- CA4 ---------------------------------------------------------------------


@pytest.mark.parametrize("cwd", ["api", "tmp"])
def test_16_ca4_wiki_dir_relative_to_repo_root_not_cwd(tmp_path, monkeypatch, cwd):
    """@16 CA4 KB_WIKI_DIR=wiki/demo without KB_ROOT resolves against repo_root, not the cwd."""
    from config import load_settings

    monkeypatch.chdir(REPO / "server" if cwd == "api" else tmp_path)
    settings = load_settings({"KB_WIKI_DIR": "wiki/demo"})
    assert settings.repo_root.resolve() == REPO
    assert (REPO / "server").resolve().parent == settings.repo_root.resolve()
    assert settings.wiki_dir == settings.repo_root / "wiki" / "demo"


# --- CA5 ---------------------------------------------------------------------


def _demo_reader():
    from wiki_tools import WikiReader

    assert DEMO_WIKI.is_dir(), "wiki/demo does not exist yet"
    return WikiReader(DEMO_WIKI)


def test_16_ca5_demo_wiki_loads_without_skipped():
    """@16 CA5 wiki/demo loads with WikiReader: 31 expected ids, titled, nothing skipped, index present."""
    reader = _demo_reader()
    pages = reader.list_pages()
    assert pages
    assert reader.skipped == ()
    assert all(p.title and p.title.strip() for p in pages)
    assert reader.read_index().strip()
    ids = [p.id for p in pages]
    assert len(ids) == len(set(ids))
    assert set(ids) == DEMO_PAGE_IDS
    assert len(DEMO_PAGE_IDS) == 31


# --- CA6 ---------------------------------------------------------------------


def test_16_ca6_index_lists_every_page_id():
    """@16 CA6 _index.md has one '- <id>: <title> — <questions>' line per page; id sets match exactly."""
    reader = _demo_reader()
    page_ids = {p.id for p in reader.list_pages()}

    index_ids: list[str] = []
    for line in reader.read_index().splitlines():
        match = INDEX_LINE.match(line)
        if not match:
            continue
        index_ids.append(match.group(1))
        rest = line[match.end() :]
        assert " — " in rest, line
        title, questions = rest.split(" — ", 1)
        assert title.strip() and questions.strip(), line

    assert len(index_ids) == len(set(index_ids)), "duplicate ids in the index"
    assert set(index_ids) == page_ids
