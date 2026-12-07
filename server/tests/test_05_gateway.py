"""Tests de @05: gateway de LLM con cadena de respaldo.

Sin red ni proveedores reales: los proveedores e iteradores falsos se definen
aquí (fakes.py no puede importar server/, @04 CA12). Los YAML de cadenas son
sintéticos y se escriben en tmp_path, salvo CA4, que revisa solo la estructura
de server/chains.yaml (nunca nombres de proveedor o modelo, P1).
Los módulos bajo prueba se importan dentro de cada test para que la ausencia
de uno solo haga fallar sus tests y no la colección del archivo completo.
"""

import ast
import copy
import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
GATEWAY_PY = API_DIR / "gateway.py"
PROVIDERS_DIR = API_DIR / "providers"
BASE_PY = PROVIDERS_DIR / "base.py"
PROVIDERS_INIT = PROVIDERS_DIR / "__init__.py"
CONFIG_PY = API_DIR / "config.py"

DEV_MIN_ENTRIES_PER_TIER = 2  # provisional (P2)

SECRET_TEXT = "TEXTO_SECRETO_NO_DEBE_APARECER"
SECRET_KEY = "sk-CLAVE_SECRETA_NO_DEBE_APARECER"


# --------------------------------------------------------------------------
# Importación de los módulos bajo prueba
# --------------------------------------------------------------------------


def _gateway():
    mod = importlib.import_module("gateway")
    assert Path(mod.__file__).resolve() == GATEWAY_PY
    return mod


def _base():
    mod = importlib.import_module("providers.base")
    assert Path(mod.__file__).resolve() == BASE_PY
    return mod


def _config():
    mod = importlib.import_module("config")
    assert Path(mod.__file__).resolve() == CONFIG_PY
    return mod


# --------------------------------------------------------------------------
# Proveedor falso e iterador falso con close()
# --------------------------------------------------------------------------


@dataclass
class StreamScript:
    """Guion de stream(): tokens, luego error opcional; o error al llamarse."""

    tokens: list[str] = field(default_factory=list)
    error: BaseException | None = None
    raise_on_call: bool = False
    closable: bool = True


class FakeIteratorNoClose:
    """Iterador de proveedor sin close(); registra cuántas veces se leyó."""

    def __init__(self, name: str, events: list, script: StreamScript) -> None:
        self.name = name
        self.events = events
        self._tokens = list(script.tokens)
        self._error = script.error
        self.reads = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self) -> str:
        self.reads += 1
        if self._tokens:
            token = self._tokens.pop(0)
            self.events.append(("token", self.name, token))
            return token
        if self._error is not None:
            error, self._error = self._error, None
            self.events.append(("error", self.name))
            raise error
        raise StopIteration


class FakeIterator(FakeIteratorNoClose):
    """Iterador de proveedor que registra si fue cerrado."""

    def close(self) -> None:
        self.closed = True
        self.events.append(("close", self.name))


class FakeProvider:
    """Proveedor falso: registra llamadas y sigue un guion fijo."""

    def __init__(
        self,
        name: str,
        events: list,
        complete: str | BaseException | None = None,
        stream: StreamScript | None = None,
    ) -> None:
        self.name = name
        self.events = events
        self._complete = complete
        self._stream = stream
        self.calls: list[dict] = []
        self.iterators: list[FakeIteratorNoClose] = []

    def _record(self, method, model, messages, tools, timeout_s) -> None:
        self.calls.append(
            {
                "method": method,
                "model": model,
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "timeout_s": timeout_s,
            }
        )
        self.events.append((method, self.name))

    def complete(self, model, messages, tools, timeout_s):
        self._record("complete", model, messages, tools, timeout_s)
        if self._complete is None:
            raise AssertionError(f"{self.name}: complete() sin guion")
        if isinstance(self._complete, BaseException):
            raise self._complete
        return self._complete

    def stream(self, model, messages, tools, timeout_s):
        self._record("stream", model, messages, tools, timeout_s)
        script = self._stream
        if script is None:
            raise AssertionError(f"{self.name}: stream() sin guion")
        if script.raise_on_call:
            assert script.error is not None
            raise script.error
        cls = FakeIterator if script.closable else FakeIteratorNoClose
        it = cls(self.name, self.events, script)
        self.iterators.append(it)
        return it


MSGS = [
    {"role": "system", "content": "Responde solo con las páginas leídas."},
    {"role": "user", "content": SECRET_TEXT},
]
TOOLS = [{"name": "read_page", "params": {"path": "a.md"}}]


def _msgs() -> list[dict]:
    return copy.deepcopy(MSGS)


def _tools() -> list[dict]:
    return copy.deepcopy(TOOLS)


def _chain(gw, fast, smart=None, timeout=5.0, name="test"):
    """Chain sintético; fast/smart son listas de (provider, model)."""
    smart = fast if smart is None else smart
    return gw.Chain(
        name=name,
        tiers={
            "fast": tuple(gw.ChainEntry(p, m) for p, m in fast),
            "smart": tuple(gw.ChainEntry(p, m) for p, m in smart),
        },
        first_token_timeout_s=timeout,
    )


def _setup(gw, scripts: dict, timeout=5.0):
    """Gateway con fast = [p1/m1, p2/m2, ...] según el orden de `scripts`.

    `scripts` mapea nombre → kwargs de FakeProvider (complete/stream).
    """
    events: list = []
    providers = {
        name: FakeProvider(name, events, **kwargs) for name, kwargs in scripts.items()
    }
    entries = [(name, "m" + name[1:]) for name in scripts]
    chain = _chain(gw, entries, timeout=timeout)
    return gw.Gateway(chain, providers), providers, events


def _drain(it):
    """Itera hasta el final o hasta una excepción; devuelve (items, excepción)."""
    items: list = []
    try:
        items.extend(it)
    except Exception as exc:  # noqa: BLE001 - el test inspecciona cualquier error
        return items, exc
    return items, None


def _write(tmp_path: Path, content: str, name: str = "chains.yaml") -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# CA1–CA4 · load_chains
# --------------------------------------------------------------------------


def _valid_doc() -> dict:
    return {
        "providers": {"p1": {"no_training": True}, "p2": {"no_training": True}},
        "chains": {
            "dev": {
                "first_token_timeout_s": 5,
                "fast": [
                    {"provider": "p1", "model": "m1"},
                    {"provider": "p2", "model": "m2"},
                ],
                "smart": [{"provider": "p2", "model": "m3"}],
            }
        },
    }


def test_05_ca1_load_valid_chains(tmp_path):
    """@05 CA1 YAML válido → {"dev": Chain} con niveles en el orden del archivo."""
    gw = _gateway()
    path = _write(tmp_path, yaml.safe_dump(_valid_doc(), sort_keys=False))

    chains = gw.load_chains(path)

    assert set(chains) == {"dev"}
    dev = chains["dev"]
    assert isinstance(dev, gw.Chain)
    assert dev.name == "dev"
    assert dev.first_token_timeout_s == 5.0
    assert isinstance(dev.first_token_timeout_s, float)
    assert set(dev.tiers) == set(gw.TIERS) == {"fast", "smart"}
    assert dev.tiers["fast"] == (gw.ChainEntry("p1", "m1"), gw.ChainEntry("p2", "m2"))
    assert dev.tiers["smart"] == (gw.ChainEntry("p2", "m3"),)


def _mutate(fn: Callable[[dict], None]) -> str:
    doc = _valid_doc()
    fn(doc)
    return yaml.safe_dump(doc, sort_keys=False)


def _dev(doc: dict) -> dict:
    return doc["chains"]["dev"]


def _set(d: dict, key, value) -> None:
    d[key] = value


# (id, contenido o None si el archivo no existe, textos que debe nombrar el error)
INVALID_CHAINS = [
    ("missing_file", None, []),
    ("empty_yaml", "", []),
    ("top_level_list", "- providers\n- chains\n", []),
    ("top_level_scalar", "hola\n", []),
    ("missing_providers", _mutate(lambda d: d.pop("providers")), ["providers"]),
    ("missing_chains", _mutate(lambda d: d.pop("chains")), ["chains"]),
    ("empty_chains", _mutate(lambda d: _set(d, "chains", {})), ["chains"]),
    ("chain_without_fast", _mutate(lambda d: _dev(d).pop("fast")), ["dev", "fast"]),
    ("chain_without_smart", _mutate(lambda d: _dev(d).pop("smart")), ["dev", "smart"]),
    ("empty_tier_list", _mutate(lambda d: _set(_dev(d), "fast", [])), ["dev", "fast"]),
    (
        "unknown_tier",
        _mutate(lambda d: _set(_dev(d), "turbo", [{"provider": "p1", "model": "m"}])),
        ["dev", "turbo"],
    ),
    (
        "unknown_key_in_chain",
        _mutate(lambda d: _set(_dev(d), "retries", 3)),
        ["dev"],
    ),
    (
        "unknown_key_in_entry",
        _mutate(lambda d: _set(_dev(d)["fast"][0], "api_key", SECRET_KEY)),
        ["dev", "fast"],
    ),
    (
        "unknown_key_in_provider",
        _mutate(lambda d: _set(d["providers"]["p1"], "api_key", SECRET_KEY)),
        ["p1"],
    ),
    (
        "entry_without_provider",
        _mutate(lambda d: _dev(d)["fast"][0].pop("provider")),
        ["dev", "fast"],
    ),
    (
        "entry_without_model",
        _mutate(lambda d: _dev(d)["fast"][0].pop("model")),
        ["dev", "fast"],
    ),
    (
        "entry_empty_provider",
        _mutate(lambda d: _set(_dev(d)["fast"][0], "provider", "")),
        ["dev", "fast"],
    ),
    (
        "entry_empty_model",
        _mutate(lambda d: _set(_dev(d)["fast"][0], "model", "")),
        ["dev", "fast"],
    ),
    (
        "entry_model_not_text",
        _mutate(lambda d: _set(_dev(d)["fast"][0], "model", 123)),
        ["dev", "fast"],
    ),
    (
        "entry_provider_not_text",
        _mutate(lambda d: _set(_dev(d)["fast"][0], "provider", ["p1"])),
        ["dev", "fast"],
    ),
    (
        "entry_not_mapping",
        _mutate(lambda d: _set(_dev(d), "fast", ["p1/m1"])),
        ["dev", "fast"],
    ),
    (
        "undeclared_provider",
        _mutate(lambda d: _set(_dev(d)["smart"][0], "provider", "p9")),
        ["p9"],
    ),
    (
        "no_training_missing",
        _mutate(lambda d: _set(d["providers"], "p1", {})),
        ["p1"],
    ),
    (
        "no_training_not_bool_text",
        _mutate(lambda d: _set(d["providers"]["p1"], "no_training", "yes")),
        ["p1"],
    ),
    (
        "no_training_not_bool_int",
        _mutate(lambda d: _set(d["providers"]["p1"], "no_training", 1)),
        ["p1"],
    ),
    (
        "timeout_missing",
        _mutate(lambda d: _dev(d).pop("first_token_timeout_s")),
        ["dev"],
    ),
    (
        "timeout_bool",
        _mutate(lambda d: _set(_dev(d), "first_token_timeout_s", True)),
        ["dev"],
    ),
    (
        "timeout_text",
        _mutate(lambda d: _set(_dev(d), "first_token_timeout_s", "5")),
        ["dev"],
    ),
    (
        "timeout_zero",
        _mutate(lambda d: _set(_dev(d), "first_token_timeout_s", 0)),
        ["dev"],
    ),
    (
        "timeout_negative",
        _mutate(lambda d: _set(_dev(d), "first_token_timeout_s", -1.5)),
        ["dev"],
    ),
    (
        "python_object_tag",
        (
            yaml.safe_dump(_valid_doc(), sort_keys=False)
            + "obj: !!python/object/apply:builtins.SystemExit [99]\n"
        ),
        [],
    ),
]


@pytest.mark.parametrize(
    ("content", "names"),
    [pytest.param(c, n, id=i) for i, c, n in INVALID_CHAINS],
)
def test_05_ca2_invalid_chains_rejected(tmp_path, content, names):
    """@05 CA2 YAML inválido → ChainConfigError con la ruta y el nombre afectado."""
    gw = _gateway()
    if content is None:
        path = tmp_path / "no_existe.yaml"
    else:
        path = _write(tmp_path, content)

    with pytest.raises(gw.ChainConfigError) as exc:
        gw.load_chains(path)

    text = str(exc.value)
    assert str(path) in text
    for name in names:
        assert name in text, name
    assert SECRET_KEY not in text


def test_05_ca3_rejects_training_providers(tmp_path):
    """@05 CA3 proveedor usado con no_training: false → error; sin usar → válido."""
    gw = _gateway()

    doc = _valid_doc()
    doc["providers"]["p_entrena"] = {"no_training": False}
    doc["chains"]["dev"]["smart"].append({"provider": "p_entrena", "model": "mx"})
    path = _write(tmp_path, yaml.safe_dump(doc, sort_keys=False), "used.yaml")

    with pytest.raises(gw.ChainConfigError) as exc:
        gw.load_chains(path)
    text = str(exc.value)
    assert "p_entrena" in text
    assert "dev" in text

    doc = _valid_doc()
    doc["providers"]["p_entrena"] = {"no_training": False}
    path = _write(tmp_path, yaml.safe_dump(doc, sort_keys=False), "unused.yaml")

    chains = gw.load_chains(path)
    assert set(chains) == {"dev"}
    used = {e.provider for tier in chains["dev"].tiers.values() for e in tier}
    assert "p_entrena" not in used


def test_05_ca4_real_chains_structure():
    """@05 CA4 server/chains.yaml real: cadena dev válida, sin comparar nombres (P1)."""
    gw = _gateway()
    path = _config().load_settings({}).chains_path

    chains = gw.load_chains(path)

    assert "dev" in chains
    dev = chains["dev"]
    assert len(dev.tiers["fast"]) >= DEV_MIN_ENTRIES_PER_TIER
    assert len(dev.tiers["smart"]) >= DEV_MIN_ENTRIES_PER_TIER
    assert dev.first_token_timeout_s > 0

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    used = {e.provider for tier in dev.tiers.values() for e in tier}
    for name in used:
        assert raw["providers"][name]["no_training"] is True, name

    lines = path.read_text(encoding="utf-8").splitlines()
    assert any(
        line.lstrip().startswith("#") and "referencial" in line.lower()
        for line in lines
    )
    idx = lines.index("  dev:")
    assert idx > 0
    assert lines[idx - 1] == "  # @05 CA4"


# --------------------------------------------------------------------------
# CA5 · construcción y validación de tier
# --------------------------------------------------------------------------


def test_05_ca5_registry_and_tier_validation():
    """@05 CA5 proveedor sin registrar → ChainConfigError; tier inválido → ValueError."""
    gw = _gateway()
    events: list = []
    p1 = FakeProvider("p1", events, complete="x", stream=StreamScript(["x"]))

    chain = _chain(gw, [("p1", "m1"), ("p2", "m2")])
    with pytest.raises(gw.ChainConfigError) as exc:
        gw.Gateway(chain, {"p1": p1})
    assert "p2" in str(exc.value)

    chain = _chain(gw, [("p1", "m1")])
    gateway = gw.Gateway(chain, {"p1": p1})
    for tier in ("turbo", "", "FAST"):
        for stream in (False, True):
            with pytest.raises(ValueError):
                gateway.call(tier, _msgs(), stream=stream)
    assert p1.calls == []
    assert events == []


# --------------------------------------------------------------------------
# CA6–CA9 · sin streaming
# --------------------------------------------------------------------------


def test_05_ca6_first_provider_success():
    """@05 CA6 el primer proveedor responde: una llamada, argumentos intactos."""
    gw = _gateway()
    events: list = []
    p1 = FakeProvider("p1", events, complete="Hola")
    p2 = FakeProvider("p2", events, complete="smart-ok")
    chain = _chain(gw, [("p1", "m1"), ("p2", "m2")], [("p2", "m3")], timeout=7.5)
    gateway = gw.Gateway(chain, {"p1": p1, "p2": p2})

    msgs, tools = _msgs(), _tools()
    result = gateway.call("fast", msgs, tools=tools)

    assert result == "Hola"
    assert p1.calls == [
        {
            "method": "complete",
            "model": "m1",
            "messages": MSGS,
            "tools": TOOLS,
            "timeout_s": chain.first_token_timeout_s,
        }
    ]
    assert p2.calls == []
    assert msgs == MSGS
    assert tools == TOOLS

    result = gateway.call("smart", msgs)
    assert result == "smart-ok"
    assert len(p1.calls) == 1
    assert p2.calls == [
        {
            "method": "complete",
            "model": "m3",
            "messages": MSGS,
            "tools": None,
            "timeout_s": 7.5,
        }
    ]
    assert msgs == MSGS


RETRYABLE = [
    pytest.param(lambda b: b.ProviderRateLimit(), "rate_limit", id="rate_limit"),
    pytest.param(lambda b: b.ProviderServerError(503), "server_error", id="server_503"),
    pytest.param(lambda b: b.ProviderError(502), "server_error", id="generic_502"),
    pytest.param(lambda b: b.ProviderError(429), "rate_limit", id="generic_429"),
    pytest.param(lambda b: b.ProviderTimeout(), "timeout", id="timeout"),
]


@pytest.mark.parametrize(("make_error", "reason"), RETRYABLE)
def test_05_ca7_retryable_errors_and_fallback(make_error, reason):
    """@05 CA7 status de errores, retry_reason/is_retryable y respaldo a p2."""
    base = _base()
    gw = _gateway()

    # a) status fijados por subclase
    assert base.ProviderRateLimit().status == 429
    assert base.ProviderServerError().status == 500
    assert base.ProviderBadRequest().status == 400
    assert base.ProviderAuthError().status == 401
    assert base.ProviderTimeout().status is None
    for cls in (
        base.ProviderRateLimit,
        base.ProviderServerError,
        base.ProviderBadRequest,
        base.ProviderAuthError,
        base.ProviderTimeout,
    ):
        assert issubclass(cls, base.ProviderError)

    # b) razón de reintento
    error = make_error(base)
    assert base.retry_reason(error) == reason
    assert base.is_retryable(error) is True

    # c) respaldo: p1 falla, p2 responde con los mismos argumentos
    gateway, providers, _ = _setup(
        gw, {"p1": {"complete": error}, "p2": {"complete": "ok"}}
    )
    msgs, tools = _msgs(), _tools()
    assert gateway.call("fast", msgs, tools=tools) == "ok"
    p1, p2 = providers["p1"], providers["p2"]
    assert len(p1.calls) == 1
    assert len(p2.calls) == 1
    assert p2.calls[0]["model"] == "m2"
    assert p2.calls[0]["messages"] == MSGS
    assert p2.calls[0]["tools"] == TOOLS
    assert p2.calls[0]["messages"] == p1.calls[0]["messages"]
    assert msgs == MSGS


NON_RETRYABLE = [
    pytest.param(lambda b: b.ProviderBadRequest(), id="bad_request_400"),
    pytest.param(lambda b: b.ProviderAuthError(), id="auth_401"),
    pytest.param(lambda b: b.ProviderAuthError(403), id="auth_403"),
    pytest.param(lambda b: b.ProviderError(404), id="generic_404"),
    pytest.param(lambda b: b.ProviderError(None), id="generic_none"),
    pytest.param(lambda b: RuntimeError("x"), id="runtime_error"),
]


@pytest.mark.parametrize("make_error", NON_RETRYABLE)
def test_05_ca8_no_fallback_on_non_retryable(make_error):
    """@05 CA8 error no reintentable → se propaga la misma excepción, p2 sin llamadas."""
    base = _base()
    gw = _gateway()
    error = make_error(base)

    assert base.is_retryable(error) is False
    assert base.retry_reason(error) is None

    gateway, providers, _ = _setup(
        gw, {"p1": {"complete": error}, "p2": {"complete": "ok"}}
    )
    with pytest.raises(type(error)) as exc:
        gateway.call("fast", _msgs())
    assert exc.value is error
    assert len(providers["p1"].calls) == 1
    assert providers["p2"].calls == []


def test_05_ca9_all_providers_fail():
    """@05 CA9 todos fallan → GatewayUnavailable con attempts en orden, sin mensajes."""
    base = _base()
    gw = _gateway()
    gateway, providers, _ = _setup(
        gw,
        {
            "p1": {"complete": base.ProviderRateLimit()},
            "p2": {"complete": base.ProviderTimeout()},
        },
    )

    with pytest.raises(gw.GatewayUnavailable) as exc:
        gateway.call("fast", _msgs(), tools=_tools())

    assert exc.value.attempts == (
        gw.Attempt("p1", "m1", "rate_limit"),
        gw.Attempt("p2", "m2", "timeout"),
    )
    text = str(exc.value)
    for msg in MSGS:
        assert msg["content"] not in text
    assert SECRET_TEXT not in text
    assert "read_page" not in text
    assert len(providers["p1"].calls) == 1
    assert len(providers["p2"].calls) == 1


# --------------------------------------------------------------------------
# CA10–CA12 · con streaming
# --------------------------------------------------------------------------


def test_05_ca10_stream_success_eager_first_token():
    """@05 CA10 call(stream=True) lee el primer token antes de devolver."""
    gw = _gateway()
    gateway, providers, _ = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["Ho", "la"])},
            "p2": {"stream": StreamScript(["no"])},
        },
        timeout=3.0,
    )
    p1, p2 = providers["p1"], providers["p2"]
    msgs, tools = _msgs(), _tools()

    it = gateway.call("fast", msgs, tools=tools, stream=True)

    # antes de iterar: stream llamado y primer token ya leído
    assert len(p1.calls) == 1
    assert p1.calls[0] == {
        "method": "stream",
        "model": "m1",
        "messages": MSGS,
        "tools": TOOLS,
        "timeout_s": 3.0,
    }
    assert len(p1.iterators) == 1
    assert p1.iterators[0].reads >= 1

    items = list(it)
    assert items == ["Ho", "la"]
    assert gw.RESTART not in items
    assert all(isinstance(i, str) for i in items)
    assert p2.calls == []
    assert msgs == MSGS

    # stream sin tokens → iterador vacío, sin probar p2
    gateway, providers, _ = _setup(
        gw, {"p1": {"stream": StreamScript([])}, "p2": {"stream": StreamScript(["no"])}}
    )
    it = gateway.call("fast", _msgs(), stream=True)
    assert providers["p1"].iterators[0].reads >= 1
    assert list(it) == []
    assert providers["p2"].calls == []


def test_05_ca11_stream_fallback_before_first_token():
    """@05 CA11 fallo antes del primer token: respaldo silencioso o excepción en call."""
    base = _base()
    gw = _gateway()

    # error reintentable al llamarse stream() o antes del primer token → solo "ok"
    for p1_script in (
        StreamScript(error=base.ProviderRateLimit(), raise_on_call=True),
        StreamScript(error=base.ProviderTimeout()),
        StreamScript(error=base.ProviderServerError(502)),
    ):
        gateway, providers, _ = _setup(
            gw, {"p1": {"stream": p1_script}, "p2": {"stream": StreamScript(["ok"])}}
        )
        it = gateway.call("fast", _msgs(), tools=_tools(), stream=True)
        assert len(providers["p2"].calls) == 1
        assert providers["p2"].calls[0]["messages"] == MSGS
        assert providers["p2"].calls[0]["tools"] == TOOLS
        assert list(it) == ["ok"]

    # error no reintentable antes del primer token → lo lanza call, p2 sin llamadas
    for make_error, on_call in (
        (base.ProviderBadRequest, False),
        (base.ProviderBadRequest, True),
        (base.ProviderAuthError, False),
        (lambda: RuntimeError("x"), True),
    ):
        error = make_error()
        gateway, providers, _ = _setup(
            gw,
            {
                "p1": {"stream": StreamScript(error=error, raise_on_call=on_call)},
                "p2": {"stream": StreamScript(["ok"])},
            },
        )
        with pytest.raises(type(error)) as exc:
            gateway.call("fast", _msgs(), stream=True)
        assert exc.value is error
        assert providers["p2"].calls == []

    # todos fallan antes del primer token → call lanza GatewayUnavailable
    gateway, providers, _ = _setup(
        gw,
        {
            "p1": {
                "stream": StreamScript(error=base.ProviderTimeout(), raise_on_call=True)
            },
            "p2": {"stream": StreamScript(error=base.ProviderServerError(503))},
            "p3": {"stream": StreamScript(error=base.ProviderRateLimit())},
        },
    )
    with pytest.raises(gw.GatewayUnavailable) as exc:
        gateway.call("fast", _msgs(), stream=True)
    assert exc.value.attempts == (
        gw.Attempt("p1", "m1", "timeout"),
        gw.Attempt("p2", "m2", "server_error"),
        gw.Attempt("p3", "m3", "rate_limit"),
    )
    assert SECRET_TEXT not in str(exc.value)


def _closed_before_next_stream(events: list, failing: str, following: str) -> bool:
    return events.index(("close", failing)) < events.index(("stream", following))


def _ca12_a(base, gw):
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], base.ProviderServerError())},
            "p2": {"stream": StreamScript(["b", "c"])},
        },
    )
    items, error = _drain(gateway.call("fast", _msgs(), tools=_tools(), stream=True))
    assert error is None
    assert items == ["a", gw.RESTART, "b", "c"]
    assert sum(1 for i in items if isinstance(i, gw.Restart)) == 1
    assert providers["p2"].calls[0]["messages"] == MSGS
    assert providers["p2"].calls[0]["tools"] == TOOLS
    assert providers["p2"].calls[0]["model"] == "m2"
    # h) cierre del iterador que falla antes de llamar al siguiente
    assert providers["p1"].iterators[0].closed
    assert _closed_before_next_stream(events, "p1", "p2")


def _ca12_b(base, gw):
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], base.ProviderRateLimit())},
            "p2": {"stream": StreamScript(error=base.ProviderTimeout())},
            "p3": {"stream": StreamScript(["z"])},
        },
    )
    it = gateway.call("fast", _msgs(), stream=True)
    assert next(it) == "a"
    assert next(it) is gw.RESTART
    # RESTART se emite cuando p3 ya entregó su primer token, no al fallar p2
    assert len(providers["p3"].iterators) == 1
    assert providers["p3"].iterators[0].reads >= 1
    rest, error = _drain(it)
    assert error is None
    assert rest == ["z"]
    # h) cierre
    assert providers["p1"].iterators[0].closed
    assert providers["p2"].iterators[0].closed
    assert _closed_before_next_stream(events, "p1", "p2")
    assert _closed_before_next_stream(events, "p2", "p3")


def _ca12_c(base, gw):
    error = base.ProviderBadRequest()
    gateway, providers, _ = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], error)},
            "p2": {"stream": StreamScript(["b"])},
        },
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert items == ["a"]
    assert raised is error
    assert providers["p2"].calls == []


def _ca12_d(base, gw):
    gateway, _providers, _ = _setup(
        gw, {"p1": {"stream": StreamScript(["a"], base.ProviderServerError())}}
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert items == ["a"]
    assert isinstance(raised, gw.GatewayUnavailable)
    assert raised.attempts == (gw.Attempt("p1", "m1", "server_error"),)


def _ca12_e(base, gw):
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], base.ProviderRateLimit())},
            "p2": {"stream": StreamScript(error=base.ProviderTimeout())},
        },
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert items == ["a"]
    assert isinstance(raised, gw.GatewayUnavailable)
    assert raised.attempts == (
        gw.Attempt("p1", "m1", "rate_limit"),
        gw.Attempt("p2", "m2", "timeout"),
    )
    assert SECRET_TEXT not in str(raised)
    # h) cierre
    assert providers["p1"].iterators[0].closed
    assert providers["p2"].iterators[0].closed
    assert _closed_before_next_stream(events, "p1", "p2")


def _ca12_f(base, gw):
    auth = base.ProviderAuthError()
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], base.ProviderRateLimit())},
            "p2": {"stream": StreamScript(error=auth)},
            "p3": {"stream": StreamScript(["z"])},
        },
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert items == ["a"]
    assert raised is auth
    assert providers["p3"].calls == []
    # h) cierre
    assert providers["p1"].iterators[0].closed
    assert providers["p2"].iterators[0].closed
    assert _closed_before_next_stream(events, "p1", "p2")


def _ca12_g(base, gw):
    gateway, _providers, _ = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a"], base.ProviderServerError())},
            "p2": {"stream": StreamScript([])},
        },
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert raised is None
    assert items == ["a", gw.RESTART]


def _ca12_h(base, gw):
    # CA11: iterador que falla antes del primer token se cierra antes del siguiente
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(error=base.ProviderTimeout())},
            "p2": {"stream": StreamScript(["ok"])},
        },
    )
    assert list(gateway.call("fast", _msgs(), stream=True)) == ["ok"]
    assert providers["p1"].iterators[0].closed
    assert _closed_before_next_stream(events, "p1", "p2")

    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(error=base.ProviderBadRequest())},
            "p2": {"stream": StreamScript(["ok"])},
        },
    )
    with pytest.raises(base.ProviderBadRequest):
        gateway.call("fast", _msgs(), stream=True)
    assert providers["p2"].calls == []

    # el consumidor cierra el iterador del gateway tras recibir "a"
    gateway, providers, events = _setup(
        gw,
        {
            "p1": {"stream": StreamScript(["a", "b"])},
            "p2": {"stream": StreamScript(["z"])},
        },
    )
    it = gateway.call("fast", _msgs(), stream=True)
    assert next(it) == "a"
    it.close()
    assert providers["p1"].iterators[0].closed
    assert providers["p2"].calls == []

    # iterador de proveedor sin close(): sin error
    gateway, providers, _ = _setup(
        gw,
        {
            "p1": {
                "stream": StreamScript(
                    ["a"], base.ProviderServerError(), closable=False
                )
            },
            "p2": {"stream": StreamScript(["b"], closable=False)},
        },
    )
    items, raised = _drain(gateway.call("fast", _msgs(), stream=True))
    assert raised is None
    assert items == ["a", gw.RESTART, "b"]
    assert not hasattr(providers["p1"].iterators[0], "close")


CA12_CASES = {
    "a": _ca12_a,
    "b": _ca12_b,
    "c": _ca12_c,
    "d": _ca12_d,
    "e": _ca12_e,
    "f": _ca12_f,
    "g": _ca12_g,
    "h": _ca12_h,
}


@pytest.mark.parametrize("case", sorted(CA12_CASES))
def test_05_ca12_stream_restart_mid_stream(case):
    """@05 CA12 fallo a mitad del stream: RESTART al confirmar el siguiente y cierre."""
    base = _base()
    gw = _gateway()
    CA12_CASES[case](base, gw)


# --------------------------------------------------------------------------
# CA13 · imports permitidos
# --------------------------------------------------------------------------

FORBIDDEN = {
    "httpx",
    "socket",
    "http",
    "urllib",
    "requests",
    "openai",
    "anthropic",
    "groq",
    "google",
    "mistralai",
    "cohere",
    "ollama",
    "together",
    "aiohttp",
}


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
            GATEWAY_PY,
            {
                "__future__",
                "collections",
                "dataclasses",
                "pathlib",
                "typing",
                "yaml",
                "providers",
            },
            id="gateway",
        ),
        pytest.param(
            BASE_PY,
            {"__future__", "collections", "dataclasses", "typing"},
            id="providers_base",
        ),
    ],
)
def test_05_ca13_allowed_imports_only(path, allowed):
    """@05 CA13 imports permitidos, __init__.py vacío y sin .gitkeep."""
    assert path.is_file(), path
    imported = _imported_modules(path)
    assert imported <= allowed, sorted(imported - allowed)
    assert not (imported & FORBIDDEN)
    assert "# @05 CA13" in path.read_text(encoding="utf-8")

    assert PROVIDERS_INIT.is_file()
    init_tree = ast.parse(PROVIDERS_INIT.read_text(encoding="utf-8"))
    assert init_tree.body == []
    assert not (PROVIDERS_DIR / ".gitkeep").exists()
