"""@15 CA1-CA10 tests for server/bootstrap.py, server/main.py and the synthetic wiki.

Plan: docs/plans/specs/beta-1-0/15-app-wiring-beta-free.md. No network: providers are
scripted doubles injected through `provider_factories`. CA9/CA10 read
`tests/fixtures/wiki` (synthetic, read-only); everything else uses tmp_path.
Modules under test are imported inside each test.
"""

from __future__ import annotations

import ast
import importlib
import json
import logging
import shutil
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SYNTH_WIKI = REPO / "server" / "tests" / "fixtures" / "wiki"
SECRET = "sk-test-SECRET-123"
LOGGER = "kb.bootstrap"


def _bootstrap():
    return importlib.import_module("bootstrap")


def _chains():
    return importlib.import_module("gateway").load_chains(
        REPO / "server" / "chains.yaml"
    )


class ScriptedProvider:
    """Provider double: records calls; navigator via complete, answerer via stream."""

    def __init__(self, select=None, assess=None, answer=()) -> None:
        self.calls: list[dict] = []
        self._select = select
        self._assess = assess
        self._answer = list(answer)

    def complete(self, model, messages, tools, timeout_s):
        self.calls.append({"kind": "complete", "model": model, "messages": messages})
        user = messages[-1]["content"]
        if "PÁGINAS DISPONIBLES:" in user:
            return json.dumps(
                self._select if self._select is not None else {"pages": []}
            )
        return json.dumps(
            self._assess
            if self._assess is not None
            else {"covered_by": [], "missing": []}
        )

    def stream(self, model, messages, tools, timeout_s):
        self.calls.append({"kind": "stream", "model": model, "messages": messages})
        yield from self._answer


class FactorySpy:
    def __init__(self, provider=None) -> None:
        self.keys: list[str] = []
        self.provider = provider or ScriptedProvider()

    def __call__(self, key: str):
        self.keys.append(key)
        return self.provider


def _make_root(tmp_path: Path) -> Path:
    """Copy of the project config into tmp_path (synthetic wiki only)."""
    root = tmp_path / "root"
    (root / "server").mkdir(parents=True)
    shutil.copy(REPO / "server" / "chains.yaml", root / "server" / "chains.yaml")
    shutil.copytree(REPO / "server" / "prompts", root / "server" / "prompts")
    (root / "server" / "messages").mkdir()
    shutil.copy(
        REPO / "server" / "messages" / "es-CL.yaml",
        root / "server" / "messages" / "es-CL.yaml",
    )
    shutil.copytree(SYNTH_WIKI, root / "server" / "tests" / "fixtures" / "wiki")
    (root / "server" / "logs").mkdir()
    return root


def _env(tmp_path: Path, **extra) -> dict[str, str]:
    env = {"GEMINI_API_KEY": SECRET, "KB_LOGS_DIR": str(tmp_path / "logs")}
    (tmp_path / "logs").mkdir(exist_ok=True)
    env.update(extra)
    return env


def _assert_failed(caplog, code: str) -> None:
    msgs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert any(code in m for m in msgs), msgs
    assert all(r.levelno == logging.WARNING for r in caplog.records if r.name == LOGGER)


AUTH_SECRET = "secreto-sintetico-de-prueba-0123456789abcdef"
AUTH_EMAIL = "ana@example.test"
AUTH_PW = "Contrasena-sintetica-1"
AUTH_ORIGIN = "http://localhost:3000"


def _post(service, question: str):
    """@25 CA8 POST /chat/stream con Auth de dobles, sesión creada con Auth.login y Origin permitido."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo
    from fastapi.testclient import TestClient

    import auth as auth_mod

    main = importlib.import_module("main")
    users = InMemoryUserRepo()
    users.create(AUTH_EMAIL, auth_mod.hash_password(AUTH_PW), ["user"])
    auth = auth_mod.Auth(
        users,
        InMemorySessionRepo(),
        InMemoryAuditRepo(),
        secret=AUTH_SECRET,
        invalid_credentials_message="texto-sintetico-credenciales",
    )
    _user, token = auth.login(AUTH_EMAIL, AUTH_PW, previous_token=None, ip=None)
    client = TestClient(
        main.create_app(service, auth, allowed_origins=frozenset({AUTH_ORIGIN}))
    )
    return client.post(
        "/chat/stream",
        json={"question": question},
        headers={"Origin": AUTH_ORIGIN, "Cookie": f"{auth_mod.SESSION_COOKIE}={token}"},
    )


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        name = data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        events.append((name, data))
    return events


# --- CA1 ---------------------------------------------------------------------


def test_15_ca1_default_chain_beta_free_gemini_only(tmp_path, caplog):
    """@15 CA1 default chain is beta_free; only the gemini_free factory runs, once, with the key."""
    bs = _bootstrap()
    assert bs.DEFAULT_CHAIN == "beta_free"
    from providers.gemini import GeminiProvider

    assert bs.DEFAULT_FACTORIES["gemini_free"] is GeminiProvider

    spy = FactorySpy()
    other = FactorySpy()
    env = _env(tmp_path)
    comps = bs.build_components(
        env, provider_factories={"gemini_free": spy, "ref_provider_a": other}
    )
    assert spy.keys == [SECRET]
    assert other.keys == []

    # the gateway uses beta_free: the first fast model of that chain is called
    expected = _chains()["beta_free"].tiers["fast"][0].model
    comps.gateway.call("fast", [{"role": "user", "content": "PÁGINAS DISPONIBLES:"}])
    assert spy.provider.calls[0]["model"] == expected

    service = bs.build_service(env, provider_factories={"gemini_free": FactorySpy()})
    assert type(service).__name__ == "ChatService"


# --- CA2 ---------------------------------------------------------------------


def test_15_ca2_kb_chain_selects_and_unknown_is_none(tmp_path, caplog):
    """@15 CA2 KB_CHAIN picks a valid chain; an unknown name gives None + chain_unknown."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    data = yaml.safe_load((root / "server" / "chains.yaml").read_text(encoding="utf-8"))
    alt = json.loads(json.dumps(data["chains"]["beta_free"]))
    for tier in ("fast", "smart"):
        for entry in alt[tier]:
            entry["model"] = "alt-" + entry["model"]
    data["chains"]["beta_alt"] = alt
    (root / "server" / "chains.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")

    spy = FactorySpy()
    env = _env(tmp_path, KB_ROOT=str(root), KB_CHAIN="beta_alt")
    comps = bs.build_components(env, provider_factories={"gemini_free": spy})
    comps.gateway.call("fast", [{"role": "user", "content": "PÁGINAS DISPONIBLES:"}])
    assert spy.provider.calls[0]["model"] == alt["fast"][0]["model"]

    # KB_CHAIN="" is treated as absent -> beta_free
    spy2 = FactorySpy()
    env2 = _env(tmp_path, KB_ROOT=str(root), KB_CHAIN="")
    comps2 = bs.build_components(env2, provider_factories={"gemini_free": spy2})
    comps2.gateway.call("fast", [{"role": "user", "content": "PÁGINAS DISPONIBLES:"}])
    assert (
        spy2.provider.calls[0]["model"]
        == data["chains"]["beta_free"]["fast"][0]["model"]
    )

    caplog.set_level(logging.WARNING, logger=LOGGER)
    spy3 = FactorySpy()
    env3 = _env(tmp_path, KB_ROOT=str(root), KB_CHAIN="no_such_chain")
    assert bs.build_service(env3, provider_factories={"gemini_free": spy3}) is None
    assert spy3.keys == []
    _assert_failed(caplog, "chain_unknown")


# --- CA3 ---------------------------------------------------------------------


@pytest.mark.parametrize("key", [None, "", "   "])
def test_15_ca3_missing_key_none_and_503(tmp_path, caplog, key):
    """@15 CA3 missing/blank GEMINI_API_KEY -> None + missing_api_key; create_app(None) -> 503."""
    bs = _bootstrap()
    caplog.set_level(logging.WARNING, logger=LOGGER)
    env = _env(tmp_path)
    if key is None:
        del env["GEMINI_API_KEY"]
    else:
        env["GEMINI_API_KEY"] = key
    spy = FactorySpy()
    assert bs.build_service(env, provider_factories={"gemini_free": spy}) is None
    assert spy.keys == []
    _assert_failed(caplog, "missing_api_key")

    resp = _post(None, "hola")
    assert resp.status_code == 503
    assert resp.json() == {"error": "chat_unavailable"}


# --- CA4 ---------------------------------------------------------------------


def test_15_ca4_chain_without_adapter_none(tmp_path, caplog):
    """@15 CA4 chain dev (ref_provider_a, no adapter) -> None + provider_without_adapter, no provider built."""
    bs = _bootstrap()
    assert "ref_provider_a" not in bs.ADAPTERS
    caplog.set_level(logging.WARNING, logger=LOGGER)
    spy = FactorySpy()
    ref = FactorySpy()
    env = _env(tmp_path, KB_CHAIN="dev")
    assert (
        bs.build_service(
            env, provider_factories={"gemini_free": spy, "ref_provider_a": ref}
        )
        is None
    )
    assert spy.keys == [] and ref.keys == []
    _assert_failed(caplog, "provider_without_adapter")


# --- CA5 ---------------------------------------------------------------------


def test_15_ca5_free_chain_rejects_non_synthetic_wiki(tmp_path, caplog, monkeypatch):
    """@15 CA5 beta_free with a wiki_dir other than tests/fixtures/wiki -> None, nothing built."""
    bs = _bootstrap()
    other = tmp_path / "other-wiki"
    shutil.copytree(SYNTH_WIKI, other)
    link = tmp_path / "link-wiki"
    link.symlink_to(other, target_is_directory=True)

    built: list[str] = []
    for name in ("Gateway", "WikiReader"):
        if hasattr(bs, name):
            orig = getattr(bs, name)

            def _spy(*a, _n=name, _o=orig, **k):
                built.append(_n)
                return _o(*a, **k)

            monkeypatch.setattr(bs, name, _spy)

    cases = [str(other), str(link), "wiki", "server/tests/fixtures/../fixtures/other"]
    for wiki in cases:
        caplog.clear()
        caplog.set_level(logging.WARNING, logger=LOGGER)
        spy = FactorySpy()
        env = _env(tmp_path, KB_WIKI_DIR=wiki)
        assert bs.build_service(env, provider_factories={"gemini_free": spy}) is None, (
            wiki
        )
        assert spy.keys == [], wiki
        _assert_failed(caplog, "free_chain_requires_synthetic_wiki")
    assert built == []

    # a relative path that resolves to the synthetic wiki is accepted
    env = _env(tmp_path, KB_WIKI_DIR="server/tests/fixtures/../fixtures/wiki")
    assert (
        bs.build_service(env, provider_factories={"gemini_free": FactorySpy()})
        is not None
    )


# --- CA6 ---------------------------------------------------------------------


def _break(root: Path, what: str, monkeypatch) -> None:
    if what == "chains_invalid":
        (root / "server" / "chains.yaml").write_text(
            "chains: [unclosed\n", encoding="utf-8"
        )
    elif what == "chains_unreadable":
        (root / "server" / "chains.yaml").unlink()
    elif what == "messages_invalid":
        (root / "server" / "messages" / "es-CL.yaml").write_text(
            "- not\n- a mapping\n", encoding="utf-8"
        )
    elif what == "prompts_unavailable":
        (root / "server" / "prompts" / "navigator-select.md").unlink()
    elif what == "answer_prompt_unavailable":
        (root / "server" / "prompts" / "answer.md").unlink()
    elif what == "wiki_unavailable":
        shutil.rmtree(root / "server" / "tests" / "fixtures" / "wiki")
    elif what == "logs_unavailable":
        import gaplog

        def _boom(*a, **k):
            raise PermissionError("/secret/path/logs not writable")

        monkeypatch.setattr(gaplog, "LogWriter", _boom)
        bs = _bootstrap()
        if hasattr(bs, "LogWriter"):
            monkeypatch.setattr(bs, "LogWriter", _boom)


@pytest.mark.parametrize(
    ("what", "code"),
    [
        ("chains_invalid", "chains_invalid"),
        ("chains_unreadable", "chains_invalid"),
        ("messages_invalid", "messages_invalid"),
        ("prompts_unavailable", "prompts_unavailable"),
        ("answer_prompt_unavailable", "prompts_unavailable"),
        ("wiki_unavailable", "wiki_unavailable"),
        ("logs_unavailable", "logs_unavailable"),
    ],
)
def test_15_ca6_invalid_config_returns_none(tmp_path, caplog, monkeypatch, what, code):
    """@15 CA6 broken config -> None + fixed code, never raises; route answers 503."""
    bs = _bootstrap()
    assert code in bs.BOOTSTRAP_CODES
    root = _make_root(tmp_path)
    _break(root, what, monkeypatch)
    caplog.set_level(logging.WARNING, logger=LOGGER)
    env = _env(tmp_path, KB_ROOT=str(root))
    service = bs.build_service(env, provider_factories={"gemini_free": FactorySpy()})
    assert service is None
    _assert_failed(caplog, code)
    with pytest.raises(bs.BootstrapError) as exc:
        bs.build_components(env, provider_factories={"gemini_free": FactorySpy()})
    assert exc.value.code == code

    resp = _post(service, "hola")
    assert resp.status_code == 503
    assert resp.json() == {"error": "chat_unavailable"}


# --- CA7 ---------------------------------------------------------------------


def test_15_ca7_log_has_only_code_no_key_or_paths(tmp_path, caplog, monkeypatch):
    """@15 CA7 bootstrap log: only code (+ chain name); never key, paths or exception text."""
    bs = _bootstrap()
    root = _make_root(tmp_path)
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    scenarios = [
        _env(tmp_path, KB_ROOT=str(root), KB_CHAIN="dev"),
        _env(tmp_path, KB_ROOT=str(root), KB_WIKI_DIR=str(tmp_path / "x")),
        _env(tmp_path, KB_ROOT=str(root), KB_CHAIN="missing_chain"),
    ]
    for env in scenarios:
        assert (
            bs.build_service(env, provider_factories={"gemini_free": FactorySpy()})
            is None
        )
    _break(root, "logs_unavailable", monkeypatch)
    assert (
        bs.build_service(
            _env(tmp_path, KB_ROOT=str(root)),
            provider_factories={"gemini_free": FactorySpy()},
        )
        is None
    )

    records = [r for r in caplog.records if r.name == LOGGER]
    assert records
    for r in records:
        assert r.levelno == logging.WARNING
        text = r.getMessage() + repr(r.args) + str(r.exc_info) + str(r.exc_text)
        assert SECRET not in text
        assert str(tmp_path) not in text and "/" not in r.getMessage()
        assert "not writable" not in text
        assert r.exc_info is None
        words = set(r.getMessage().replace(":", " ").replace("=", " ").split())
        assert words & set(bs.BOOTSTRAP_CODES), r.getMessage()


# --- CA8 ---------------------------------------------------------------------


def assert_app_wiring(src: str) -> None:
    """@30 CA13 main.py creates `app` exactly once, with this call (formatting-proof)."""
    expected = ast.parse(
        "app = create_app(build_service(), build_auth(), build_admin(), "
        "allowed_origins=build_allowed_origins())"
    ).body[0]
    found = [
        ast.dump(node)
        for node in ast.parse(src).body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "app" for t in node.targets)
    ]
    assert found == [ast.dump(expected)]


def test_15_ca8_main_app_503_without_key(monkeypatch):
    """@15 CA8 @25 CA8 @30 CA13 main.app from os.environ; no key/DB/secret -> 503 chat and auth."""
    from fastapi.testclient import TestClient

    assert_app_wiring((REPO / "server" / "main.py").read_text(encoding="utf-8"))
    for name in ("main.py", "bootstrap.py"):
        code = (REPO / "server" / name).read_text(encoding="utf-8")
        assert "dotenv" not in code and "'.env'" not in code and '".env"' not in code

    for name in (
        "DATABASE_URL",
        "SESSION_SECRET",
        "KB_ALLOWED_ORIGINS",
        "GEMINI_API_KEY",
        "KB_CHAIN",
    ):
        monkeypatch.delenv(name, raising=False)
    main = importlib.reload(importlib.import_module("main"))
    client = TestClient(main.app)
    resp = client.post("/chat/stream", json={"question": "hola"})
    assert resp.status_code == 503
    assert resp.json() == {"error": "chat_unavailable"}
    resp = client.get("/v1/me")
    assert resp.status_code == 503
    assert resp.json() == {"error": "auth_unavailable"}


# --- CA9 ---------------------------------------------------------------------


def _service(tmp_path, provider):
    bs = _bootstrap()
    env = _env(tmp_path)
    service = bs.build_service(
        env, provider_factories={"gemini_free": FactorySpy(provider)}
    )
    assert service is not None
    return service


def test_15_ca9_end_to_end_sse_with_fake_provider(tmp_path):
    """@15 CA9 wiring end to end over tests/fixtures/wiki with a scripted gemini_free double."""
    full = ScriptedProvider(
        select={"pages": ["horarios"]},
        assess={"covered_by": ["horarios"], "missing": []},
        answer=["Respuesta guionizada ", "[[p:horarios]]"],
    )
    events = _parse_sse(
        _post(_service(tmp_path, full), "¿A qué hora abren el sábado?").text
    )
    names = [n for n, _ in events]
    assert names[0] == "status"
    assert names[-2:] == ["sources", "done"]
    assert "token" in names and "error" not in names
    sources = dict(events)["sources"]["pages"]
    assert "horarios" in [p["id"] for p in sources]
    assert events[-1][1] == {"coverage": "full"}

    none = ScriptedProvider(
        select={"pages": ["horarios"]},
        assess={"covered_by": [], "missing": ["clave del wifi"]},
    )
    events = _parse_sse(
        _post(_service(tmp_path, none), "¿Cuál es la clave del wifi?").text
    )
    names = [n for n, _ in events]
    assert names[0] == "status" and names[-2:] == ["sources", "done"]
    assert events[-1][1] == {"coverage": "none"}
    assert not [c for c in none.calls if c["kind"] == "stream"]

    from config import load_settings
    from coverage import require_no_answer
    from messages import load_messages

    expected = require_no_answer(load_messages(load_settings({}).messages_path))
    text = "".join(d["text"] for n, d in events if n == "token")
    assert expected in text


# --- CA10 --------------------------------------------------------------------


def test_15_ca10_synthetic_wiki_loads():
    """@15 CA10 tests/fixtures/wiki: exactly 4 titled pages, nothing skipped, non-empty index."""
    from wiki_tools import WikiReader

    reader = WikiReader(SYNTH_WIKI)
    pages = reader.list_pages()
    assert sorted(p.id for p in pages) == [
        "horarios",
        "medios-de-pago",
        "menu",
        "reservas",
    ]
    assert all(p.title and p.title.strip() for p in pages)
    assert reader.skipped == ()
    assert reader.read_index().strip()
    corpus = " ".join(reader.read_page(p.id).text for p in pages).lower()
    assert "taza azul" in (corpus + reader.read_index().lower())
    assert "wifi" not in corpus and "delivery" not in corpus
