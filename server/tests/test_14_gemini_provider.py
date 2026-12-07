"""Tests de @14: parámetros de cadena del gateway, adaptador Gemini y beta_free.

Sin red: el adaptador usa httpx.Client(transport=httpx.MockTransport(...)) y una
clave sintética. Los YAML de cadenas del gateway son sintéticos en tmp_path,
salvo CA18-CA20, que revisan el server/chains.yaml real. Ningún contenido de wiki/.
Los módulos bajo prueba se importan dentro de cada test.
"""

import ast
import importlib
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import httpx
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
CHAINS_YAML = API_DIR / "chains.yaml"
GEMINI_PY = API_DIR / "providers" / "gemini.py"

KEY = "AIzaSyntheticKEY_NO_DEBE_APARECER_123"
S = "SISTEMA_SECRETO_S"
U1 = "PREGUNTA_SECRETA_U1"
A1 = "RESPUESTA_SECRETA_A1"
U2 = "PREGUNTA_SECRETA_U2"
M = [
    {"role": "system", "content": S},
    {"role": "user", "content": U1},
    {"role": "assistant", "content": A1},
    {"role": "user", "content": U2},
]
BODY_SECRET = "CUERPO_SECRETO_DEL_PROVEEDOR"
SECRETS = (KEY, S, U1, A1, U2, BODY_SECRET)


def _gateway():
    return importlib.import_module("gateway")


def _base():
    return importlib.import_module("providers.base")


def _gemini():
    return importlib.import_module("providers.gemini")


# --------------------------------------------------------------------------
# Gateway: proveedores dobles y YAML sintético
# --------------------------------------------------------------------------


def _write_chains(tmp_path: Path, chains: dict, providers: dict | None = None) -> Path:
    providers = providers or {
        "good": {"no_training": True},
        "free": {"no_training": False},
    }
    path = tmp_path / "chains.yaml"
    path.write_text(
        yaml.safe_dump({"providers": providers, "chains": chains}), encoding="utf-8"
    )
    return path


def _chain_body(provider_a="good", provider_b="good", **extra) -> dict:
    body = {
        "first_token_timeout_s": 5,
        "fast": [
            {"provider": provider_a, "model": "fa"},
            {"provider": provider_b, "model": "fb"},
        ],
        "smart": [
            {"provider": provider_a, "model": "sa"},
            {"provider": provider_b, "model": "sb"},
        ],
    }
    body.update(extra)
    return body


class ScriptedProvider:
    """Proveedor doble: por modelo, un error a lanzar o tokens/texto a devolver."""

    def __init__(self, script: dict) -> None:
        self.script = script
        self.calls: list[str] = []

    def complete(self, model, messages, tools, timeout_s):
        self.calls.append(model)
        item = self.script[model]
        if isinstance(item, BaseException):
            raise item
        return "".join(item)

    def stream(self, model, messages, tools, timeout_s):
        self.calls.append(model)
        item = self.script[model]

        def gen():
            if isinstance(item, BaseException):
                raise item
            for token in item:
                if isinstance(token, BaseException):
                    raise token
                yield token

        return gen()


def _gw_for(tmp_path, script, failover=None):
    gw = _gateway()
    extra = {} if failover is None else {"failover": failover}
    chains = gw.load_chains(_write_chains(tmp_path, {"c": _chain_body(**extra)}))
    provider = ScriptedProvider(script)
    return gw.Gateway(chains["c"], {"good": provider}), provider


def _non_transient_errors():
    b = _base()
    return [
        b.ProviderBadRequest(),
        b.ProviderAuthError(401),
        b.ProviderError(404),
        b.ProviderConnectionError(),
        b.ProviderInvalidResponse(),
    ]


def test_14_ca1_require_no_training_default(tmp_path):
    """@14 CA1 sin la clave → True; proveedor no_training false → ChainConfigError."""
    gw = _gateway()
    chains = gw.load_chains(_write_chains(tmp_path, {"c": _chain_body()}))
    assert chains["c"].require_no_training is True
    for extra in ({}, {"require_no_training": True}):
        path = _write_chains(tmp_path, {"c": _chain_body("good", "free", **extra)})
        with pytest.raises(gw.ChainConfigError):
            gw.load_chains(path)


def test_14_ca2_require_no_training_false(tmp_path):
    """@14 CA2 false admite no_training false; otra cadena sin la clave falla; no booleano falla."""
    gw = _gateway()
    path = _write_chains(
        tmp_path, {"c": _chain_body("free", "good", require_no_training=False)}
    )
    chains = gw.load_chains(path)
    assert chains["c"].require_no_training is False

    path = _write_chains(
        tmp_path,
        {
            "relaxed": _chain_body("free", "good", require_no_training=False),
            "strict": _chain_body("free", "good"),
        },
    )
    with pytest.raises(gw.ChainConfigError):
        gw.load_chains(path)

    for bad in ("false", 0, None):
        path = _write_chains(tmp_path, {"c": _chain_body(require_no_training=bad)})
        with pytest.raises(gw.ChainConfigError):
            gw.load_chains(path)


def test_14_ca3_failover_default_and_validation(tmp_path):
    """@14 CA3 failover por defecto transient; solo transient|any; clave desconocida rechazada."""
    gw = _gateway()
    assert gw.FAILOVER_MODES == ("transient", "any")
    chains = gw.load_chains(_write_chains(tmp_path, {"c": _chain_body()}))
    assert chains["c"].failover == "transient"
    for ok in ("transient", "any"):
        chains = gw.load_chains(
            _write_chains(tmp_path, {"c": _chain_body(failover=ok)})
        )
        assert chains["c"].failover == ok
    for bad in ("all", 1, None):
        with pytest.raises(gw.ChainConfigError):
            gw.load_chains(_write_chains(tmp_path, {"c": _chain_body(failover=bad)}))
    with pytest.raises(gw.ChainConfigError):
        gw.load_chains(_write_chains(tmp_path, {"c": _chain_body(unknown_key=1)}))


@pytest.mark.parametrize("failover", [None, "transient"])
def test_14_ca4_transient_unchanged(tmp_path, failover):
    """@14 CA4 en transient los errores no transitorios se propagan sin probar la entrada 2."""
    for error in _non_transient_errors():
        gateway, provider = _gw_for(tmp_path, {"fa": error, "fb": ["ok"]}, failover)
        with pytest.raises(type(error)):
            gateway.call("fast", M)
        assert provider.calls == ["fa"]

        gateway, provider = _gw_for(tmp_path, {"fa": error, "fb": ["ok"]}, failover)
        with pytest.raises(type(error)):
            list(gateway.call("fast", M, stream=True))
        assert provider.calls == ["fa"]


def test_14_ca4_test_05_suite_untouched():
    """@14 CA4 server/tests/test_05_gateway.py no se modifica respecto de git (si está versionado).

    @19: ruta nueva tras el movimiento; "versionado" = presente en HEAD.
    """
    rel = "server/tests/test_05_gateway.py"
    tracked = subprocess.run(
        ["git", "cat-file", "-e", f"HEAD:{rel}"],
        check=False,
        cwd=ROOT,
        capture_output=True,
    )
    if tracked.returncode != 0:
        pytest.skip(
            "test_05_gateway.py aún no está versionado; se verifica corriendo la suite"
        )
    diff = subprocess.run(
        check=False, args=["git", "diff", "--quiet", "HEAD", "--", rel], cwd=ROOT
    )
    assert diff.returncode == 0


def test_14_ca5_failover_any_complete(tmp_path):
    """@14 CA5 any: cualquier ProviderError pasa a la siguiente; todos fallan → GatewayUnavailable."""
    gw, b = _gateway(), _base()
    errors = _non_transient_errors() + [b.ProviderRateLimit(), b.ProviderTimeout()]
    for error in errors:
        gateway, provider = _gw_for(tmp_path, {"fa": error, "fb": ["segunda"]}, "any")
        assert gateway.call("fast", M) == "segunda"
        assert provider.calls == ["fa", "fb"]

    gateway, _ = _gw_for(
        tmp_path, {"fa": b.ProviderError(404), "fb": b.ProviderAuthError(403)}, "any"
    )
    with pytest.raises(gw.GatewayUnavailable) as info:
        gateway.call("fast", M)
    assert [(a.model, a.reason) for a in info.value.attempts] == [
        ("fa", "not_found"),
        ("fb", "auth"),
    ]

    gateway, provider = _gw_for(tmp_path, {"fa": ValueError("bug"), "fb": ["x"]}, "any")
    with pytest.raises(ValueError):
        gateway.call("fast", M)
    assert provider.calls == ["fa"]


def test_14_ca6_failover_any_stream(tmp_path):
    """@14 CA6 any+stream: falla antes del 1er token → sin RESTART; después → RESTART."""
    gw, b = _gateway(), _base()
    gateway, _ = _gw_for(
        tmp_path, {"sa": b.ProviderBadRequest(), "sb": ["Ho", "la"]}, "any"
    )
    out = list(gateway.call("smart", M, stream=True))
    assert out == ["Ho", "la"]
    assert gw.RESTART not in out

    gateway, _ = _gw_for(
        tmp_path, {"sa": ["X", b.ProviderInvalidResponse()], "sb": ["Ho", "la"]}, "any"
    )
    out = list(gateway.call("smart", M, stream=True))
    assert out == ["X", gw.RESTART, "Ho", "la"]

    gateway, provider = _gw_for(tmp_path, {"sa": ValueError("bug"), "sb": ["x"]}, "any")
    with pytest.raises(ValueError):
        list(gateway.call("smart", M, stream=True))
    assert provider.calls == ["sa"]


def test_14_ca7_failure_reason_table():
    """@14 CA7 tabla de failure_reason; nuevas clases sin status ni reintento en transient."""
    b = _base()
    table = [
        (b.ProviderTimeout(), "timeout"),
        (b.ProviderRateLimit(), "rate_limit"),
        (b.ProviderServerError(503), "server_error"),
        (b.ProviderBadRequest(), "bad_request"),
        (b.ProviderAuthError(403), "auth"),
        (b.ProviderError(404), "not_found"),
        (b.ProviderConnectionError(), "connection"),
        (b.ProviderInvalidResponse(), "invalid_response"),
        (b.ProviderError(418), "other"),
        (b.ProviderError(None), "other"),
    ]
    for error, reason in table:
        assert b.failure_reason(error) == reason, type(error).__name__
    for cls in (b.ProviderConnectionError, b.ProviderInvalidResponse):
        error = cls()
        assert isinstance(error, b.ProviderError)
        assert error.status is None
        assert b.retry_reason(error) is None
        assert b.is_retryable(error) is False


# --------------------------------------------------------------------------
# Adaptador Gemini con httpx.MockTransport
# --------------------------------------------------------------------------


class RecordingStream(httpx.SyncByteStream):
    """Cuerpo en trozos; registra close(); puede lanzar tras los trozos."""

    def __init__(self, chunks: list[bytes], error: BaseException | None = None) -> None:
        self.chunks = chunks
        self.error = error
        self.closed = False

    def __iter__(self):
        yield from self.chunks
        if self.error is not None:
            raise self.error

    def close(self) -> None:
        self.closed = True


def _sse(*events) -> list[bytes]:
    return [f"data: {json.dumps(e)}\n\n".encode() for e in events]


def _parts(*texts) -> dict:
    return {
        "candidates": [
            {"content": {"role": "model", "parts": [{"text": t} for t in texts]}}
        ]
    }


class Recorder:
    """Doble de transporte: guarda peticiones y responde con un callable."""

    def __init__(self, respond) -> None:
        self.respond = respond
        self.requests: list[httpx.Request] = []
        self.streams: list[RecordingStream] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        response = self.respond(request)
        if isinstance(response.stream, RecordingStream):
            self.streams.append(response.stream)
        return response


def _provider(respond):
    rec = Recorder(respond)
    client = httpx.Client(transport=httpx.MockTransport(rec))
    return _gemini().GeminiProvider(KEY, client=client), rec, client


def _json(status: int, payload) -> callable:
    return lambda req: httpx.Response(status, json=payload)


def _sse_response(chunks, error=None, status=200):
    return lambda req: httpx.Response(
        status,
        headers={"content-type": "text/event-stream"},
        stream=RecordingStream(chunks, error),
    )


def _complete(p):
    return p.complete("m1", M, None, 5)


def _stream_first(p):
    it = p.stream("m1", M, None, 5)
    return list(it)


def test_14_ca8_message_mapping():
    """@14 CA8 POST único a generateContent con el cuerpo exacto; sin system no hay systemInstruction."""
    g = _gemini()
    p, rec, _ = _provider(_json(200, _parts("ok")))
    assert _complete(p) == "ok"
    assert len(rec.requests) == 1
    req = rec.requests[0]
    assert req.method == "POST"
    assert str(req.url) == f"{g.GEMINI_BASE_URL}/models/m1:generateContent"
    assert json.loads(req.content) == {
        "systemInstruction": {"parts": [{"text": S}]},
        "contents": [
            {"role": "user", "parts": [{"text": U1}]},
            {"role": "model", "parts": [{"text": A1}]},
            {"role": "user", "parts": [{"text": U2}]},
        ],
    }

    p, rec, _ = _provider(_json(200, _parts("ok")))
    p.complete("m1", M[1:], None, 5)
    assert "systemInstruction" not in json.loads(rec.requests[0].content)

    p, rec, _ = _provider(_json(200, _parts("ok")))
    two_sys = [
        {"role": "system", "content": "a"},
        {"role": "system", "content": "b"},
        M[1],
    ]
    p.complete("m1", two_sys, None, 5)
    body = json.loads(rec.requests[0].content)
    assert body["systemInstruction"] == {"parts": [{"text": "a\n\nb"}]}

    p, rec, _ = _provider(_sse_response(_sse(_parts("x"))))
    assert _stream_first(p) == ["x"]
    body = json.loads(rec.requests[0].content)
    assert body["contents"][1] == {"role": "model", "parts": [{"text": A1}]}
    assert body["systemInstruction"] == {"parts": [{"text": S}]}


def _bad_inputs():
    return [
        {"model": "m1", "messages": M, "tools": []},
        {"model": "m1", "messages": M, "tools": [{"name": "t"}]},
        {"model": "m1", "messages": [{"role": "tool", "content": "x"}], "tools": None},
        {
            "model": "m1",
            "messages": [{"role": "user", "content": ["x"]}],
            "tools": None,
        },
        {"model": "../m1", "messages": M, "tools": None},
        {"model": "m1?key=x", "messages": M, "tools": None},
        {"model": "", "messages": M, "tools": None},
        {"model": "-m1", "messages": M, "tools": None},
    ]


def test_14_ca9_rejected_inputs_no_request():
    """@14 CA9 tools, rol, content o model inválidos → ProviderBadRequest y 0 peticiones."""
    b = _base()
    for kwargs in _bad_inputs():
        p, rec, _ = _provider(_json(200, _parts("ok")))
        with pytest.raises(b.ProviderBadRequest):
            p.complete(timeout_s=5, **kwargs)
        it = p.stream(timeout_s=5, **kwargs)
        with pytest.raises(b.ProviderBadRequest):
            next(it)
        assert rec.requests == [], kwargs


def test_14_ca10_complete_text_and_empty():
    """@14 CA10 concatena partes, ignora thought y sin text; vacío o bloqueado → ""."""
    p, _, _ = _provider(_json(200, _parts("Ho", "la")))
    assert _complete(p) == "Hola"

    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "pensando", "thought": True},
                        {"text": "Ho"},
                        {"inlineData": {}},
                        {"text": "la"},
                    ]
                }
            }
        ]
    }
    p, _, _ = _provider(_json(200, payload))
    assert _complete(p) == "Hola"

    for empty in (
        {},
        {"promptFeedback": {"blockReason": "SAFETY"}},
        {"candidates": [{"finishReason": "SAFETY"}]},
    ):
        p, _, _ = _provider(_json(200, empty))
        assert _complete(p) == ""


def test_14_ca11_stream_sse_chunks_and_empty():
    """@14 CA11 streamGenerateContent?alt=sse entrega ["Ho","la"]; sin eventos o bloqueado → vacío."""
    g = _gemini()
    chunks = [b": comentario\n\n"] + _sse(_parts("Ho"), _parts(""), _parts("la"))
    p, rec, _ = _provider(_sse_response(chunks))
    assert _stream_first(p) == ["Ho", "la"]
    assert len(rec.requests) == 1
    assert rec.requests[0].method == "POST"
    assert (
        str(rec.requests[0].url)
        == f"{g.GEMINI_BASE_URL}/models/m1:streamGenerateContent?alt=sse"
    )

    for chunks in (
        [],
        _sse({"candidates": [{"finishReason": "SAFETY"}]}),
        _sse({"promptFeedback": {"blockReason": "OTHER"}}),
    ):
        p, _, _ = _provider(_sse_response(chunks))
        assert _stream_first(p) == []


def _status_cases():
    b = _base()
    return [
        (429, b.ProviderRateLimit, None),
        (500, b.ProviderServerError, 500),
        (503, b.ProviderServerError, 503),
        (400, b.ProviderBadRequest, None),
        (401, b.ProviderAuthError, 401),
        (403, b.ProviderAuthError, 403),
        (404, b.ProviderError, 404),
        (418, b.ProviderError, 418),
        (302, b.ProviderError, 302),
    ]


def _exact_base_error(err, status):
    b = _base()
    subclasses = (
        b.ProviderRateLimit,
        b.ProviderServerError,
        b.ProviderBadRequest,
        b.ProviderAuthError,
        b.ProviderTimeout,
    )
    assert type(err) is b.ProviderError or not isinstance(err, subclasses)
    assert err.status == status


def test_14_ca12_status_to_error_class():
    """@14 CA12 estado HTTP → clase de error en complete y en el primer next() de stream."""
    b = _base()
    for status, cls, expected_status in _status_cases():
        body = {"error": {"code": status, "message": BODY_SECRET}}
        for call in (_complete, _stream_first):
            p, _, _ = _provider(_json(status, body))
            with pytest.raises(cls) as info:
                call(p)
            if expected_status is not None:
                assert info.value.status == expected_status
            if cls is b.ProviderError:
                _exact_base_error(info.value, status)

    def boom(req):
        raise httpx.ConnectError("sin conexión", request=req)

    for call in (_complete, _stream_first):
        p, _, _ = _provider(boom)
        with pytest.raises(b.ProviderConnectionError):
            call(p)


def test_14_ca13_stream_error_event_and_invalid_json():
    """@14 CA13 evento error con code → clase CA12; sin code o JSON inválido → InvalidResponse."""
    b = _base()
    for status, cls, _ in _status_cases():
        p, _, _ = _provider(
            _sse_response(_sse({"error": {"code": status, "message": BODY_SECRET}}))
        )
        with pytest.raises(cls):
            _stream_first(p)
    for event in ({"error": {"message": BODY_SECRET}}, {"error": {"code": "429"}}):
        p, _, _ = _provider(_sse_response(_sse(event)))
        with pytest.raises(b.ProviderInvalidResponse):
            _stream_first(p)
    p, _, _ = _provider(_sse_response([b"data: {no es json\n\n"]))
    with pytest.raises(b.ProviderInvalidResponse):
        _stream_first(p)

    for respond in (
        lambda req: httpx.Response(200, content=b"<html>no json</html>"),
        _json(200, ["lista"]),
        _json(200, {"candidates": "no-lista"}),
    ):
        p, _, _ = _provider(respond)
        with pytest.raises(b.ProviderInvalidResponse):
            _complete(p)


TIMEOUTS = (
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
    httpx.WriteTimeout,
    httpx.PoolTimeout,
)


def test_14_ca14_timeout():
    """@14 CA14 TimeoutException → ProviderTimeout, con o sin tokens; timeout en las 4 fases."""
    b = _base()
    for exc in TIMEOUTS:

        def raiser(req, exc=exc):
            raise exc("lento", request=req)

        for call in (_complete, _stream_first):
            p, _, _ = _provider(raiser)
            with pytest.raises(b.ProviderTimeout):
                call(p)

    p, _, _ = _provider(
        _sse_response(_sse(_parts("Ho")), error=httpx.ReadTimeout("lento"))
    )
    it = p.stream("m1", M, None, 5)
    assert next(it) == "Ho"
    with pytest.raises(b.ProviderTimeout):
        next(it)

    for call in (
        lambda p: p.complete("m1", M, None, 7.5),
        lambda p: list(p.stream("m1", M, None, 7.5)),
    ):
        p, rec, _ = _provider(
            lambda req: (
                httpx.Response(200, json=_parts("x"))
                if req.url.path.endswith("generateContent")
                else httpx.Response(200, stream=RecordingStream(_sse(_parts("x"))))
            )
        )
        call(p)
        timeout = rec.requests[0].extensions["timeout"]
        assert timeout == {"connect": 7.5, "read": 7.5, "write": 7.5, "pool": 7.5}


def _assert_clean(err):
    text = " ".join([str(err), repr(err), repr(err.args)])
    for secret in SECRETS:
        assert secret not in text, type(err).__name__
    assert err.__cause__ is None
    assert err.__suppress_context__ is True


def test_14_ca15_key_not_in_url_nor_errors():
    """@14 CA15 clave solo en x-goog-api-key; errores sin clave, mensajes ni cuerpo; from None."""
    b = _base()
    p, rec, _ = _provider(_json(200, _parts("ok")))
    _complete(p)
    req = rec.requests[0]
    assert req.headers["x-goog-api-key"] == KEY
    assert KEY not in str(req.url)
    assert "key" not in req.url.params

    def secret_body(status):
        return lambda req: httpx.Response(
            status, json={"error": {"code": status, "message": f"{BODY_SECRET} {KEY}"}}
        )

    cases = []
    for kwargs in _bad_inputs():
        cases.append(
            (
                lambda p, kw=kwargs: p.complete(timeout_s=5, **kw),
                _json(200, _parts("x")),
            )
        )
    for status, _, _ in _status_cases():
        for call in (_complete, _stream_first):
            cases.append((call, secret_body(status)))

    def connect_err(req):
        raise httpx.ConnectError(f"{KEY} {BODY_SECRET}", request=req)

    def timeout_err(req):
        raise httpx.ReadTimeout(f"{KEY} {BODY_SECRET}", request=req)

    for respond in (connect_err, timeout_err):
        for call in (_complete, _stream_first):
            cases.append((call, respond))
    cases.append(
        (_stream_first, _sse_response([f"data: {{{BODY_SECRET}\n\n".encode()]))
    )
    cases.append(
        (_complete, lambda req: httpx.Response(200, content=BODY_SECRET.encode()))
    )
    cases.append(
        (_stream_first, _sse_response(_sse({"error": {"message": BODY_SECRET}})))
    )

    for call, respond in cases:
        p, _, _ = _provider(respond)
        with pytest.raises(b.ProviderError) as info:
            call(p)
        _assert_clean(info.value)


def test_14_ca16_stream_close_closes_response():
    """@14 CA16 close() del iterador tras el 1er token cierra la respuesta; también ante errores."""
    p, rec, _ = _provider(_sse_response(_sse(_parts("Ho"), _parts("la"))))
    it = p.stream("m1", M, None, 5)
    assert next(it) == "Ho"
    it.close()
    assert rec.streams and rec.streams[0].closed is True

    b = _base()
    error_responders = [
        _sse_response(_sse({"error": {"code": 500}})),
        _sse_response([b"data: {x\n\n"]),
        _sse_response(_sse(_parts("Ho")), error=httpx.ReadTimeout("lento")),
        _sse_response([], status=429),
        _sse_response([], status=404),
    ]
    for respond in error_responders:
        p, rec, _ = _provider(respond)
        with pytest.raises(b.ProviderError):
            list(p.stream("m1", M, None, 5))
        assert rec.streams[0].closed is True


def test_14_ca17_constructor_client_and_no_sdk(monkeypatch):
    """@14 CA17 api_key inválida → ValueError sin el valor; cliente inyectado vs propio; sin SDK."""
    g = _gemini()
    for bad in ("", "   ", None, 123):
        with pytest.raises(ValueError) as info:
            g.GeminiProvider(bad)
        if isinstance(bad, str) and bad.strip():
            assert bad not in str(info.value)
    with pytest.raises(ValueError) as info:
        g.GeminiProvider(" \t ")
    assert repr(" \t ") not in str(info.value)

    p, rec, client = _provider(_json(200, _parts("ok")))
    _complete(p)
    _stream_first(p)
    assert len(rec.requests) == 2
    p.close()
    assert client.is_closed is False
    client.close()

    created: list[httpx.Client] = []
    real_client = httpx.Client

    class OwnClient(real_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(
                lambda req: httpx.Response(200, json=_parts("x"))
            )
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(httpx, "Client", OwnClient)
    own = g.GeminiProvider(KEY)
    assert own.complete("m1", M, None, 5) == "x"
    assert len(created) == 1
    own.close()
    assert created[0].is_closed is True

    tree = ast.parse(GEMINI_PY.read_text(encoding="utf-8"))
    allowed_local = {"httpx", "providers", "__future__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            roots = [] if node.level else [(node.module or "").split(".")[0]]
            if node.level:
                continue
        else:
            continue
        for root in roots:
            assert root not in {"google", "genai"}
            assert root in allowed_local or root in sys.stdlib_module_names, root
            if root == "providers":
                assert node.module in ("providers", "providers.base")


# --------------------------------------------------------------------------
# Configuración real, gateway real con beta_free, alarma y dependencias
# --------------------------------------------------------------------------


def test_14_ca18_chains_beta_free_and_dev_untouched():
    """@14 CA18 dev intacta; gemini_free no_training false; beta_free any/20s/≥2 modelos distintos."""
    gw = _gateway()
    raw = yaml.safe_load(CHAINS_YAML.read_text(encoding="utf-8"))
    assert raw["chains"]["dev"] == {
        "first_token_timeout_s": 15,
        "fast": [
            {"provider": "ref_provider_a", "model": "ref-fast-a"},
            {"provider": "ref_provider_b", "model": "ref-fast-b"},
        ],
        "smart": [
            {"provider": "ref_provider_a", "model": "ref-smart-a"},
            {"provider": "ref_provider_b", "model": "ref-smart-b"},
        ],
    }
    assert raw["providers"]["gemini_free"] == {"no_training": False}

    chains = gw.load_chains(CHAINS_YAML)
    dev, beta = chains["dev"], chains["beta_free"]
    assert dev.require_no_training is True and dev.failover == "transient"
    assert dev.first_token_timeout_s == 15
    assert beta.require_no_training is False
    assert beta.failover == "any"
    assert beta.first_token_timeout_s == 20
    for tier in gw.TIERS:
        entries = beta.tiers[tier]
        assert len(entries) >= 2
        assert {e.provider for e in entries} == {"gemini_free"}
        assert len({e.model for e in entries}) == len(entries)

    text = CHAINS_YAML.read_text(encoding="utf-8")
    comments = [line for line in text.splitlines() if line.lstrip().startswith("#")]
    assert any("@05 CA4" in c for c in comments)
    assert any("@14 CA18" in c for c in comments)
    assert any("referencial" in c.lower() for c in comments)
    assert any(
        "beta_free" in c or "sintética" in c for c in comments if "sintética" in c
    )


def _beta_gateway(status_by_model):
    gw, g = _gateway(), _gemini()
    chain = gw.load_chains(CHAINS_YAML)["beta_free"]
    seen: list[str] = []

    def respond(req):
        model = req.url.path.rsplit("/", 1)[-1].split(":")[0]
        seen.append(model)
        status = status_by_model.get(model, 200)
        if status != 200:
            return httpx.Response(status, json={"error": {"code": status}})
        if req.url.path.endswith(":streamGenerateContent"):
            return httpx.Response(
                200, stream=RecordingStream(_sse(_parts(f"T-{model}")))
            )
        return httpx.Response(200, json=_parts(f"T-{model}"))

    client = httpx.Client(transport=httpx.MockTransport(respond))
    gateway = gw.Gateway(chain, {"gemini_free": g.GeminiProvider(KEY, client=client)})
    return gateway, chain, seen


def test_14_ca19_beta_free_fallback_real_gateway():
    """@14 CA19 beta_free real: 429/404 → segundo modelo; stream sin RESTART; todos fallan → motivos."""
    gw = _gateway()
    chain = gw.load_chains(CHAINS_YAML)["beta_free"]
    fast = [e.model for e in chain.tiers["fast"]]
    smart = [e.model for e in chain.tiers["smart"]]

    for status in (429, 404):
        gateway, _, seen = _beta_gateway({fast[0]: status})
        assert gateway.call("fast", M) == f"T-{fast[1]}"
        assert seen == fast[:2]

    gateway, _, seen = _beta_gateway({smart[0]: 429})
    out = list(gateway.call("smart", M, stream=True))
    assert out == [f"T-{smart[1]}"]
    assert gw.RESTART not in out

    statuses = [429, 404, 503, 403, 400]
    plan = {m: statuses[i % len(statuses)] for i, m in enumerate(fast)}
    gateway, _, seen = _beta_gateway(plan)
    with pytest.raises(gw.GatewayUnavailable) as info:
        gateway.call("fast", M)
    expected = {
        429: "rate_limit",
        404: "not_found",
        503: "server_error",
        403: "auth",
        400: "bad_request",
    }
    assert [a.reason for a in info.value.attempts] == [expected[plan[m]] for m in fast]
    assert seen == fast


def test_14_ca20_relaxed_chain_requires_synthetic_wiki():
    """@14 CA20 beta_free existe relajada; con una cadena relajada la wiki por defecto es la sintética."""
    gw = _gateway()
    config = importlib.import_module("config")
    chains = gw.load_chains(CHAINS_YAML)
    assert "beta_free" in chains
    assert chains["beta_free"].require_no_training is False
    if any(c.require_no_training is False for c in chains.values()):
        expected = ROOT / "server" / "tests" / "fixtures" / "wiki"
        assert Path(config.load_settings({}).wiki_dir).resolve() == expected.resolve()


def test_14_ca21_httpx_runtime_dependency():
    """@14 CA21 httpx en project.dependencies, no en dev; candados de uv sin cambios."""
    data = tomllib.loads((API_DIR / "pyproject.toml").read_text(encoding="utf-8"))

    def name(spec: str) -> str:
        return (
            spec.split(";")[0]
            .split("[")[0]
            .split("=")[0]
            .split(">")[0]
            .split("<")[0]
            .strip()
        )

    assert "httpx" in [name(d) for d in data["project"]["dependencies"]]
    assert "httpx" not in [name(d) for d in data["dependency-groups"]["dev"]]
    uv = data["tool"]["uv"]
    assert uv["exclude-newer"] == "3 days"
    assert uv["exclude-newer-package"] == {}
    assert uv["no-build"] is True
    assert uv["no-build-package"] == []
    lock = (API_DIR / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "httpx"' in lock


def test_14_ca22_env_example_placeholder():
    """@14 CA22 .env.example con GEMINI_API_KEY= y sin valores; .env ignorado, .env.example no."""
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "GEMINI_API_KEY=" in lines
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        assert "=" in stripped
        assert stripped.split("=", 1)[1] == "", "línea sin comentar con valor"

    def ignored(rel):
        return (
            subprocess.run(
                check=False, args=["git", "check-ignore", "-q", rel], cwd=ROOT
            ).returncode
            == 0
        )

    assert ignored(".env")
    assert not ignored(".env.example")
