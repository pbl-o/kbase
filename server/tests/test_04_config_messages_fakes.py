"""Tests de @04: configuración central, catálogo de mensajes y FakeGateway.

Sin red ni proveedores. Los YAML y directorios de prueba se crean en tmp_path.
Los módulos bajo prueba se importan dentro de cada test para que la ausencia
de uno solo haga fallar sus tests y no la colección del archivo completo.
"""

import ast
import copy
import dataclasses
import importlib
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
CONFIG_PY = API_DIR / "config.py"
MESSAGES_PY = API_DIR / "messages.py"
FAKES_PY = ROOT / "server" / "tests" / "fakes.py"
PYPROJECT = API_DIR / "pyproject.toml"
REAL_MESSAGES = ROOT / "server" / "messages" / "es-CL.yaml"

KB_VARS = ("KB_ROOT", "KB_WIKI_DIR", "KB_LOGS_DIR", "KB_MESSAGES_PATH")

# Sufijos de las rutas derivadas de repo_root (CA1).
DERIVED = {
    "wiki_dir": ("server", "tests", "fixtures", "wiki"),
    "logs_dir": ("server", "logs"),
    "messages_path": ("server", "messages", "es-CL.yaml"),
    "prompts_dir": ("server", "prompts"),
    "chains_path": ("server", "chains.yaml"),
}
# Variable de entorno que sobrescribe cada ruta (CA2 b).
OVERRIDES = {
    "KB_WIKI_DIR": "wiki_dir",
    "KB_LOGS_DIR": "logs_dir",
    "KB_MESSAGES_PATH": "messages_path",
}

_NAME_END = re.compile(r"[<>=!~;\[ ]")

SECRET_TEXT = "TEXTO_SECRETO_NO_DEBE_APARECER"


def _config():
    mod = importlib.import_module("config")
    assert Path(mod.__file__).resolve() == CONFIG_PY
    return mod


def _messages():
    mod = importlib.import_module("messages")
    # Debe ser server/messages.py y no la carpeta messages/ de la raíz.
    assert mod.__file__ is not None
    assert Path(mod.__file__).resolve() == MESSAGES_PY
    return mod


def _fakes():
    mod = importlib.import_module("fakes")
    assert Path(mod.__file__).resolve() == FAKES_PY
    return mod


def _expected_paths(root: Path) -> dict[str, Path]:
    return {name: root.joinpath(*parts) for name, parts in DERIVED.items()}


def _assert_paths(settings, root: Path, overrides: dict[str, Path] | None = None):
    expected = _expected_paths(root)
    expected.update(overrides or {})
    assert settings.repo_root == root
    for name, path in expected.items():
        assert getattr(settings, name) == path, name


def _write(tmp_path: Path, text: str, name: str = "msgs.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# --- Configuración (server/config.py) -------------------------------------------


def test_04_ca1_default_paths():
    """@04 CA1 sin variables KB_* las rutas cuelgan de la raíz del repo."""
    config = _config()
    settings = config.load_settings({})

    assert isinstance(settings, config.Settings)
    repo_root = CONFIG_PY.resolve().parents[1]
    _assert_paths(settings, repo_root)


def test_04_ca2_env_overrides(tmp_path):
    """@04 CA2 KB_ROOT absoluto y sobrescrituras absolutas, relativas y vacías."""
    config = _config()

    # a) KB_ROOT absoluto
    _assert_paths(config.load_settings({"KB_ROOT": str(tmp_path)}), tmp_path)

    # b) cada sobrescritura: absoluta, relativa y vacía; solo cambia esa ruta
    other = tmp_path / "otra"
    for var, attr in OVERRIDES.items():
        absolute = other / var.lower()
        settings = config.load_settings({"KB_ROOT": str(tmp_path), var: str(absolute)})
        _assert_paths(settings, tmp_path, {attr: absolute})

        settings = config.load_settings({"KB_ROOT": str(tmp_path), var: "rel/x"})
        _assert_paths(settings, tmp_path, {attr: tmp_path / "rel" / "x"})

        settings = config.load_settings({"KB_ROOT": str(tmp_path), var: ""})
        _assert_paths(settings, tmp_path)

    # Ejemplo del plan: KB_ROOT + KB_LOGS_DIR absolutos
    settings = config.load_settings(
        {"KB_ROOT": "/srv/kb", "KB_LOGS_DIR": "/var/kb-logs"}
    )
    _assert_paths(settings, Path("/srv/kb"), {"logs_dir": Path("/var/kb-logs")})

    # KB_ROOT vacío se trata como no definido
    default = config.load_settings({})
    assert config.load_settings({"KB_ROOT": ""}) == default
    assert config.load_settings({"KB_WIKI_DIR": ""}) == default


def test_04_ca2_relative_kb_root_resolves_against_cwd(tmp_path, monkeypatch):
    """@04 CA2 (c, provisional P6) KB_ROOT relativo se resuelve contra el cwd."""
    config = _config()
    monkeypatch.chdir(tmp_path)

    settings = config.load_settings({"KB_ROOT": "rel"})

    _assert_paths(settings, (tmp_path / "rel").resolve())


def test_04_ca3_frozen_and_reads_os_environ(tmp_path, monkeypatch):
    """@04 CA3 Settings es inmutable y load_settings() lee os.environ."""
    config = _config()
    settings = config.load_settings({})
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.wiki_dir = tmp_path  # type: ignore[misc]

    for var in KB_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("KB_ROOT", str(tmp_path))
    monkeypatch.setenv("KB_LOGS_DIR", str(tmp_path / "logs-env"))

    _assert_paths(config.load_settings(), tmp_path, {"logs_dir": tmp_path / "logs-env"})


def test_04_ca4_ignores_dotenv_and_missing_dirs(tmp_path):
    """@04 CA4 no lee .env ni toca el disco; rutas inexistentes no fallan."""
    config = _config()

    root = tmp_path / "con_env"
    root.mkdir()
    (root / ".env").write_text("KB_WIKI_DIR=/otra/ruta\n", encoding="utf-8")
    settings = config.load_settings({"KB_ROOT": str(root)})
    assert settings.wiki_dir == root / "server" / "tests" / "fixtures" / "wiki"
    assert sorted(p.name for p in root.iterdir()) == [".env"]

    missing = tmp_path / "no_existe"
    settings = config.load_settings({"KB_ROOT": str(missing)})
    assert settings.wiki_dir == missing / "server" / "tests" / "fixtures" / "wiki"
    assert not missing.exists()


# --- Catálogo de mensajes (server/messages.py) ----------------------------------


def test_04_ca5_catalog_get_empty_null_and_missing_key(tmp_path):
    """@04 CA5 get() con texto, vacío, null y clave inexistente."""
    messages = _messages()
    path = _write(tmp_path, 'no_answer: "texto A"\notra_clave: ""\nnula: null\n')

    catalog = messages.load_messages(path)

    assert isinstance(catalog, messages.MessageCatalog)
    assert catalog.get("no_answer") == "texto A"
    assert catalog.get("otra_clave") == ""
    assert catalog.get("nula") == ""
    assert issubclass(messages.MissingMessageError, KeyError)
    with pytest.raises(messages.MissingMessageError) as exc:
        catalog.get("inexistente")
    assert "inexistente" in str(exc.value)


# (id, contenido o None si el archivo no existe, clave que debe aparecer)
INVALID_CATALOGS = [
    ("missing_file", None, None),
    ("empty_yaml", "", None),
    ("top_level_list", f"- {SECRET_TEXT}\n- no_answer\n", None),
    ("top_level_scalar", f"{SECRET_TEXT}\n", None),
    ("non_text_key", f'no_answer: "{SECRET_TEXT}"\n123: "{SECRET_TEXT}"\n', "123"),
    ("number_value", f'no_answer: "{SECRET_TEXT}"\nmala: 987\n', "mala"),
    ("list_value", f'no_answer: "{SECRET_TEXT}"\nmala: ["{SECRET_TEXT}"]\n', "mala"),
    ("without_no_answer", f'otra: "{SECRET_TEXT}"\n', "no_answer"),
    (
        "python_object_tag",
        (
            f'no_answer: "{SECRET_TEXT}"\n'
            "obj: !!python/object/apply:builtins.SystemExit [99]\n"
        ),
        None,
    ),
]


@pytest.mark.parametrize(
    ("content", "key"),
    [pytest.param(c, k, id=i) for i, c, k in INVALID_CATALOGS],
)
def test_04_ca6_invalid_catalogs_rejected(tmp_path, content, key):
    """@04 CA6 catálogos inválidos → MessageCatalogError con ruta, sin el texto."""
    messages = _messages()
    if content is None:
        path = tmp_path / "no_existe.yaml"
    else:
        path = _write(tmp_path, content)

    with pytest.raises(messages.MessageCatalogError) as exc:
        messages.load_messages(path)

    text = str(exc.value)
    assert str(path) in text
    if key is not None:
        assert key in text
    assert SECRET_TEXT not in text


def test_04_ca6_uses_safe_load_only():
    """@04 CA6 server/messages.py no usa yaml.load, yaml.unsafe_load ni yaml.full_load."""
    tree = ast.parse(MESSAGES_PY.read_text(encoding="utf-8"))
    forbidden = {"load", "unsafe_load", "full_load", "load_all", "unsafe_load_all"}
    used = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "yaml"
    }
    assert "safe_load" in used
    assert not (used & forbidden)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "yaml":
            assert not ({a.name for a in node.names} & forbidden)


def test_04_ca7_real_catalog_has_no_answer_key():
    """@04 CA7 messages/es-CL.yaml real tiene no_answer vacío etiquetado # @04 CA7."""
    config = _config()
    messages = _messages()

    path = config.load_settings({}).messages_path
    assert path == REAL_MESSAGES
    catalog = messages.load_messages(path)
    assert isinstance(catalog.get("no_answer"), str)

    raw = yaml.safe_load(REAL_MESSAGES.read_text(encoding="utf-8"))
    assert "no_answer" in raw
    assert raw["no_answer"] in ("", None)

    lines = REAL_MESSAGES.read_text(encoding="utf-8").splitlines()
    idx = next(i for i, line in enumerate(lines) if line.startswith("no_answer:"))
    assert idx > 0
    assert lines[idx - 1].strip() == "# @04 CA7"


# --- Doble de pruebas (tests/fakes.py) ---------------------------------------


def test_04_ca8_reply_and_call_recording():
    """@04 CA8 Reply con stream False/True y registro de llamadas con copia profunda."""
    fakes = _fakes()

    for stream in (False, True):
        msgs = [{"role": "user", "content": "hola"}]
        tools = [{"name": "read_page", "params": {"path": "a.md"}}]
        fake = fakes.FakeGateway(script=[fakes.Reply(["Ho", "la"])])

        result = fake.call("fast", msgs, tools=tools, stream=stream)

        if stream:
            assert isinstance(result, Iterator)
            assert next(result) == "Ho"
            assert next(result) == "la"
            with pytest.raises(StopIteration):
                next(result)
        else:
            assert result == "Hola"

        expected = {
            "tier": "fast",
            "messages": copy.deepcopy(msgs),
            "tools": copy.deepcopy(tools),
            "stream": stream,
        }
        assert fake.calls[-1] == expected

        msgs[0]["content"] = "mutado"
        msgs.append({"role": "user", "content": "otro"})
        tools[0]["params"]["path"] = "b.md"
        assert fake.calls[-1] == expected

    fake = fakes.FakeGateway(script=[fakes.Reply(["x"])])
    assert fake.call("smart", []) == "x"
    assert fake.calls[-1] == {
        "tier": "smart",
        "messages": [],
        "tools": None,
        "stream": False,
    }


def test_04_ca9_invalid_tier_and_exhausted_script():
    """@04 CA9 tier inválido → ValueError sin registro; guion agotado → AssertionError."""
    fakes = _fakes()

    fake = fakes.FakeGateway(script=[fakes.Reply(["ok"])])
    for tier in ("turbo", "", "FAST"):
        with pytest.raises(ValueError):
            fake.call(tier, [])
    assert fake.calls == []
    assert fake.call("fast", []) == "ok"  # el guion no se consumió
    assert len(fake.calls) == 1

    with pytest.raises(AssertionError) as exc:
        fake.call("smart", [{"role": "user", "content": "q"}])
    assert "script exhausted" in str(exc.value)
    assert len(fake.calls) == 2
    assert fake.calls[-1]["tier"] == "smart"

    empty = fakes.FakeGateway(script=[])
    with pytest.raises(AssertionError) as exc:
        empty.call("fast", [])
    assert "script exhausted" in str(exc.value)
    assert empty.calls == [
        {"tier": "fast", "messages": [], "tools": None, "stream": False}
    ]


def test_04_ca10_fail_and_fail_mid_stream():
    """@04 CA10 Fail lanza al llamar; FailMidStream entrega tokens y luego lanza."""
    fakes = _fakes()

    class Boom(Exception):
        pass

    err = Boom("fallo")
    fake = fakes.FakeGateway(
        script=[
            fakes.Fail(err),
            fakes.Fail(err),
            fakes.FailMidStream(["a", "b"], err),
            fakes.FailMidStream(["a", "b"], err),
        ]
    )

    with pytest.raises(Boom) as exc:
        fake.call("fast", [], stream=False)
    assert exc.value is err

    with pytest.raises(Boom) as exc:
        fake.call("fast", [], stream=True)  # lanza al llamar, no al iterar
    assert exc.value is err

    stream = fake.call("smart", [], stream=True)
    assert next(stream) == "a"
    assert next(stream) == "b"
    with pytest.raises(Boom) as exc:
        next(stream)
    assert exc.value is err

    with pytest.raises(Boom) as exc:
        fake.call("smart", [], stream=False)
    assert exc.value is err

    assert [c["stream"] for c in fake.calls] == [False, True, True, False]


def test_04_ca11_fake_error_statuses():
    """@04 CA11 códigos de estado de los errores falsos y su jerarquía."""
    fakes = _fakes()

    assert issubclass(fakes.FakeProviderError, Exception)
    assert fakes.FakeProviderError().status is None
    assert fakes.FakeProviderError(418).status == 418
    assert fakes.FakeRateLimit().status == 429
    assert fakes.FakeServerError().status == 500
    assert fakes.FakeServerError(503).status == 503
    assert fakes.FakeServerError(599).status == 599
    for bad in (499, 600):
        with pytest.raises(ValueError):
            fakes.FakeServerError(bad)
    assert fakes.FakeBadRequest().status == 400
    assert fakes.FakeAuthError().status == 401
    assert fakes.FakeTimeout().status is None

    for cls in (
        fakes.FakeRateLimit,
        fakes.FakeServerError,
        fakes.FakeBadRequest,
        fakes.FakeAuthError,
        fakes.FakeTimeout,
    ):
        assert issubclass(cls, fakes.FakeProviderError), cls.__name__


# --- Aislamiento y dependencias ----------------------------------------------


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                found.add("." * node.level + (node.module or ""))
            else:
                found.add(node.module.split(".")[0])
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "__import__"
        ):
            found.add("__import__")
    return found


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        pytest.param(
            CONFIG_PY,
            {"__future__", "os", "dataclasses", "pathlib", "collections", "typing"},
            id="config",
        ),
        pytest.param(
            MESSAGES_PY,
            {"__future__", "dataclasses", "pathlib", "collections", "typing", "yaml"},
            id="messages",
        ),
        pytest.param(
            FAKES_PY,
            {"__future__", "copy", "dataclasses", "collections", "typing"},
            id="fakes",
        ),
    ],
)
def test_04_ca12_allowed_imports_only(path, allowed):
    """@04 CA12 cada módulo solo importa módulos de su lista permitida."""
    assert path.is_file(), path
    imported = _imported_modules(path)
    assert imported <= allowed, sorted(imported - allowed)
    assert "# @04 CA12" in path.read_text(encoding="utf-8")


def test_04_ca13_pyyaml_dependency_and_tag():
    """@04 CA13 dependencias exactas {fastapi, pyyaml} y etiqueta en pyproject."""
    with PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    names = {
        _NAME_END.split(d.strip(), maxsplit=1)[0].lower()
        for d in data["project"]["dependencies"]
    }
    # @14 CA21 · @23 CA5 · @24 CA15
    assert names == {"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}

    lines = PYPROJECT.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# @01 CA1"
    idx = next(i for i, line in enumerate(lines) if line.startswith("dependencies"))
    assert lines[idx - 1].strip() == "# @04 CA13"

    test_01 = (ROOT / "server" / "tests" / "test_01_api_base.py").read_text(
        encoding="utf-8"
    )
    # @14 CA21 · @23 CA5 · @24 CA15 la línea de test_01 empieza con este texto (sigue un comentario)
    prefix = 'assert deps == {"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}'
    assert any(ln.strip().startswith(prefix) for ln in test_01.splitlines())
