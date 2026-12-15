"""Tests de @25: rutas de login, logout y `/v1/me`; `Origin`; `/chat/stream` con sesión.

Plan: docs/plans/specs/beta-2-0/25-rutas-auth-http.md.
Sin red ni base de datos: `Auth` (@24) se arma con los dobles en memoria de
`fake_repos.py`; el chat usa el proveedor guionizado de `test_15`. Emails,
contraseñas y secretos son sintéticos. Los módulos de la app se importan dentro
de cada test para que la colección no falle antes de que exista `server/deps.py`.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from conftest import require_local_doc
from test_15_bootstrap import ScriptedProvider, _service
from test_21_secrets_stage1 import section

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
MAIN_PY = SERVER / "main.py"
ENV_EXAMPLE = ROOT / ".env.example"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"
RISKS = ROOT / "docs" / "RISKS.md"

SECRET = "secreto-sintetico-de-prueba-0123456789abcdef"
SENTINEL = "SENTINEL postgresql://u:p@h/db"
EMAIL = "ana@example.test"
PW = "Contrasena-sintetica-1"
ORIGIN = "http://localhost:3000"
ALLOWED = frozenset({ORIGIN})
TC_IP = "testclient"  # request.client.host de TestClient
LOGGER = "kb.bootstrap"
BAD_ORIGINS = [
    None,
    "null",
    "https://otro.test",
    "https://localhost:3000",
    "http://localhost:3001",
    "http://localhost:3000/",
    "http://LOCALHOST:3000",
]


# --------------------------------------------------------------------------- dobles


def _invalid_credentials_message() -> str:
    from config import load_settings
    from messages import load_messages

    return load_messages(load_settings({}).messages_path).get(
        "auth_invalid_credentials"
    )


def _in_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class CountingRepo:
    """Envuelve un repositorio y cuenta sus llamadas por nombre."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls: list[str] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name.startswith("_") or not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            self.calls.append(name)
            return attr(*args, **kwargs)

        return wrapped


class AuthSpy:
    """Envuelve `Auth`: registra login/resolve/logout y si corrían en el bucle de eventos."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls: list[SimpleNamespace] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def _rec(self, name, args, kwargs):
        self.calls.append(
            SimpleNamespace(name=name, args=args, kwargs=kwargs, in_loop=_in_loop())
        )

    def login(self, *args, **kwargs):
        self._rec("login", args, kwargs)
        return self._inner.login(*args, **kwargs)

    def resolve(self, *args, **kwargs):
        self._rec("resolve", args, kwargs)
        return self._inner.resolve(*args, **kwargs)

    def logout(self, *args, **kwargs):
        self._rec("logout", args, kwargs)
        return self._inner.logout(*args, **kwargs)

    def named(self, name: str) -> list[SimpleNamespace]:
        return [c for c in self.calls if c.name == name]


class ServiceSpy:
    """Envuelve un ChatService (o nada): registra las llamadas a `events`."""

    def __init__(self, inner=None) -> None:
        self._inner = inner
        self.calls: list[tuple[str, str | None]] = []
        self.too_long_message = "texto-sintetico-largo"

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def events(self, question, access_id=None):
        self.calls.append((question, access_id))
        if self._inner is None:
            return iter(())
        return self._inner.events(question, access_id=access_id)


class Failing:
    """Repositorio caído: cualquier método levanta un error con texto centinela."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def boom(*args, **kwargs):
            raise RuntimeError(SENTINEL)

        return boom


def _world(*, service=None, allowed=ALLOWED, with_auth=True, failing=False):
    """App con `Auth` de dobles (espiado), un User activo y un TestClient."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo
    from fastapi.testclient import TestClient

    import auth as auth_mod

    main = importlib.import_module("main")
    raw_users = InMemoryUserRepo()
    raw_sessions = InMemorySessionRepo()
    raw_audit = InMemoryAuditRepo()
    user = raw_users.create(EMAIL, auth_mod.hash_password(PW), ["user"])
    users = CountingRepo(raw_users)
    if failing:
        real = auth_mod.Auth(
            Failing(),
            Failing(),
            Failing(),
            secret=SECRET,
            invalid_credentials_message=_invalid_credentials_message(),
        )
    else:
        real = auth_mod.Auth(
            users,
            raw_sessions,
            raw_audit,
            secret=SECRET,
            invalid_credentials_message=_invalid_credentials_message(),
        )
    spy = AuthSpy(real)
    app = main.create_app(service, spy if with_auth else None, allowed_origins=allowed)
    return SimpleNamespace(
        mod=auth_mod,
        main=main,
        app=app,
        client=TestClient(app),
        auth=spy,
        real=real,
        user=user,
        raw_users=raw_users,
        users=users,
        sessions=raw_sessions,
        audit=raw_audit,
        access_id=auth_mod.derive_access_id(SECRET, user.id),
    )


def _session_token(w) -> str:
    """Sesión válida creada con Auth.login directo (fuera de HTTP y sin espiar)."""
    result = w.real.login(EMAIL, PW, previous_token=None, ip=None)
    assert result is not None
    return result[1]


def _req(w, method, url, *, token=None, origin=ORIGIN, extra_cookie="", **kw):
    """Petición con cookie explícita (TestClient no reenvía cookies Secure por http)."""
    w.client.cookies.clear()
    headers = dict(kw.pop("headers", {}) or {})
    if origin is not None:
        headers["Origin"] = origin
    cookies = []
    if token is not None:
        cookies.append(f"kb_session={token}")
    if extra_cookie:
        cookies.append(extra_cookie)
    if cookies:
        headers["Cookie"] = "; ".join(cookies)
    return w.client.request(method, url, headers=headers, **kw)


def _set_cookies(resp, name="kb_session") -> list[tuple[str, dict[str, str]]]:
    """Set-Cookie de `name` como (valor, atributos en minúsculas)."""
    out = []
    for raw in resp.headers.get_list("set-cookie"):
        parts = [p.strip() for p in raw.split(";")]
        key, _, value = parts[0].partition("=")
        if key.strip() != name:
            continue
        attrs: dict[str, str] = {}
        for p in parts[1:]:
            k, _, v = p.partition("=")
            attrs[k.strip().lower()] = v.strip().lower()
        out.append((value.strip(), attrs))
    return out


def _assert_cookie_attrs(attrs: dict[str, str], max_age: str) -> None:
    assert "httponly" in attrs, attrs
    assert "secure" in attrs, attrs
    assert attrs.get("samesite") == "lax", attrs
    assert attrs.get("path") == "/", attrs
    assert attrs.get("max-age") == max_age, attrs


def _assert_clear_cookie(resp) -> None:
    cookies = _set_cookies(resp)
    assert len(cookies) == 1, resp.headers.get_list("set-cookie")
    value, attrs = cookies[0]
    assert value in ("", '""'), value
    _assert_cookie_attrs(attrs, "0")


def _login(w, body, **kw):
    return _req(w, "POST", "/v1/auth/login", json=body, **kw)


# --------------------------------------------------------------------------- CA1


def test_25_ca1_login_ok_cookie_and_rotation():
    """@25 CA1 login 200 {access_id, roles}, cookie kb_session con atributos, ip y previous_token."""
    w = _world()
    from auth import SESSION_ABSOLUTE_TTL, hash_token

    resp = _login(w, {"email": EMAIL, "password": PW, "role": "admin"})
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"access_id": w.access_id, "roles": ["user"]}
    assert re.fullmatch(r"[0-9a-f]{32}", resp.json()["access_id"])

    cookies = _set_cookies(resp)
    assert len(cookies) == 1, resp.headers.get_list("set-cookie")
    token, attrs = cookies[0]
    _assert_cookie_attrs(attrs, str(int(SESSION_ABSOLUTE_TTL.total_seconds())))
    assert attrs["max-age"] == "86400"
    assert w.sessions.get(hash_token(token)) is not None

    # nada sensible en el cuerpo (el token solo va en Set-Cookie)
    for secret in (token, EMAIL, str(w.user.id), PW, w.user.password_hash, SECRET):
        assert secret not in resp.text

    logins = w.auth.named("login")
    assert len(logins) == 1
    assert logins[0].kwargs.get("ip") == TC_IP
    assert logins[0].kwargs.get("previous_token") is None

    # con una cookie previa válida: se reenvía como previous_token y queda revocada
    resp2 = _login(w, {"email": EMAIL, "password": PW}, token=token)
    assert resp2.status_code == 200, resp2.text
    logins = w.auth.named("login")
    assert len(logins) == 2
    assert logins[1].kwargs.get("previous_token") == token
    assert logins[1].kwargs.get("ip") == TC_IP
    assert w.sessions.get(hash_token(token)).revoked_at is not None
    new_token = _set_cookies(resp2)[0][0]
    assert new_token != token
    assert w.sessions.get(hash_token(new_token)).revoked_at is None


# --------------------------------------------------------------------------- CA2


def test_25_ca2_login_failures_identical_and_422():
    """@25 CA2 email inexistente, clave mala y deshabilitado → mismo 401; cuerpos inválidos → 422."""
    from auth import MAX_PASSWORD_CHARS

    w = _world()
    other = w.raw_users.create("beto@example.test", w.mod.hash_password(PW), ["user"])
    w.raw_users.disable(other.id, datetime.now(UTC))

    expected = {
        "error": "invalid_credentials",
        "message": _invalid_credentials_message(),
    }
    assert expected["message"] == w.real.invalid_credentials_message
    bodies = [
        {"email": "nadie@example.test", "password": PW},
        {"email": EMAIL, "password": "otra-clave-sintetica"},
        {"email": "beto@example.test", "password": PW},
    ]
    texts = []
    for body in bodies:
        resp = _login(w, body)
        assert resp.status_code == 401, (body, resp.text)
        assert resp.json() == expected
        assert _set_cookies(resp) == []
        texts.append(resp.text)
    assert len(set(texts)) == 1

    # 422 detectados antes de Auth.login (o en su validación): 0 llamadas al repo de usuarios
    w.users.calls.clear()
    pre_auth = [
        {"content": b"no-json", "headers": {"Content-Type": "application/json"}},
        {"json": [EMAIL, PW]},
        {"json": "texto"},
        {"json": {"password": PW}},
        {"json": {"email": EMAIL}},
        {"json": {"email": 123, "password": PW}},
        {"json": {"email": EMAIL, "password": None}},
        {"json": {"email": "", "password": PW}},
        {"json": {"email": EMAIL, "password": "x" * (MAX_PASSWORD_CHARS + 1)}},
    ]
    for kw in pre_auth:
        resp = _req(w, "POST", "/v1/auth/login", **kw)
        assert resp.status_code == 422, (kw, resp.text)
        assert resp.json() == {"error": "invalid_login"}
        assert _set_cookies(resp) == []
    assert w.users.calls == []


# --------------------------------------------------------------------------- CA3


def test_25_ca3_me_ignores_client_roles():
    """@25 CA3 /v1/me con sesión → {access_id, roles}; rol del cliente ignorado; sin sesión → 401."""
    w = _world()
    token = _session_token(w)

    variants = [
        {},
        {"params": {"role": "admin"}},
        {"headers": {"X-Role": "admin"}},
        {"extra_cookie": "role=admin"},
    ]
    for kw in variants:
        resp = _req(w, "GET", "/v1/me", token=token, origin=None, **kw)
        assert resp.status_code == 200, (kw, resp.text)
        body = resp.json()
        assert set(body) == {"access_id", "roles"}
        assert body == {"access_id": w.access_id, "roles": ["user"]}
        for secret in (EMAIL, str(w.user.id), w.user.password_hash, token, SECRET):
            assert secret not in resp.text

    tampered = ("B" if token[0] != "B" else "C") + token[1:]
    revoked = _session_token(w)
    w.real.logout(revoked, ip=None)
    for bad in (None, tampered, "no-es-un-token", revoked):
        resp = _req(w, "GET", "/v1/me", token=bad, origin=None)
        assert resp.status_code == 401, (bad, resp.text)
        assert resp.json() == {"error": "session_required"}


# --------------------------------------------------------------------------- CA4


def test_25_ca4_logout_revokes_and_clears_cookie():
    """@25 CA4 logout 204 + cookie de borrado; revoca y audita; sin sesión válida: 204 sin auditoría."""
    from auth import hash_token

    w = _world()
    token = _session_token(w)
    before = len(w.audit.read_events())

    resp = _req(w, "POST", "/v1/auth/logout", token=token)
    assert resp.status_code == 204, resp.text
    assert resp.content == b""
    _assert_clear_cookie(resp)
    logouts = w.auth.named("logout")
    assert len(logouts) == 1
    assert logouts[0].kwargs.get("ip") == TC_IP
    assert w.sessions.get(hash_token(token)).revoked_at is not None
    events = w.audit.read_events()[before:]
    assert [e[0] for e in events] == ["logout"]
    assert events[0][1] == w.user.id

    resp = _req(w, "GET", "/v1/me", token=token, origin=None)
    assert resp.status_code == 401
    assert resp.json() == {"error": "session_required"}

    # sin cookie, inventada, formato inválido o ya revocada: 204, borrado, sin auditoría
    before = len(w.audit.read_events())
    invented = "Z" * 43
    for bad in (None, invented, "corta", token):
        resp = _req(w, "POST", "/v1/auth/logout", token=bad)
        assert resp.status_code == 204, (bad, resp.text)
        assert resp.content == b""
        _assert_clear_cookie(resp)
    assert len(w.audit.read_events()) == before


# --------------------------------------------------------------------------- CA5


def test_25_ca5_allowed_origins_and_csrf_403(monkeypatch, caplog):
    """@25 CA5 build_allowed_origins (default, lista, inválidas, vacío) y 403 csrf_rejected sin tocar Auth."""
    bs = importlib.import_module("bootstrap")
    assert "allowed_origins_invalid" in bs.BOOTSTRAP_CODES
    default = frozenset({"http://localhost:3000"})

    caplog.set_level(logging.DEBUG, logger=LOGGER)
    for env in ({}, {"KB_ALLOWED_ORIGINS": ""}, {"KB_ALLOWED_ORIGINS": "   "}):
        assert bs.build_allowed_origins(env) == default, env
    monkeypatch.delenv("KB_ALLOWED_ORIGINS", raising=False)
    assert bs.build_allowed_origins() == default
    assert bs.build_allowed_origins(
        {"KB_ALLOWED_ORIGINS": "https://a.test, http://localhost:3000"}
    ) == frozenset({"https://a.test", "http://localhost:3000"})
    assert not [r for r in caplog.records if r.name == LOGGER]

    # dos entradas inválidas → se descartan y queda un solo registro, sin el valor
    caplog.clear()
    got = bs.build_allowed_origins(
        {"KB_ALLOWED_ORIGINS": "https://ok.test, https://Bad.test/, ftp://x.test"}
    )
    assert got == frozenset({"https://ok.test"})
    records = [r for r in caplog.records if r.name == LOGGER]
    assert len(records) == 1, [r.getMessage() for r in records]
    msg = records[0].getMessage()
    assert "bootstrap_failed" in msg and "allowed_origins_invalid" in msg
    assert "Bad.test" not in msg and "ftp" not in msg and "ok.test" not in msg

    # sin esquema → conjunto vacío (D1) y un registro
    caplog.clear()
    assert bs.build_allowed_origins({"KB_ALLOWED_ORIGINS": "localhost:3000"}) == (
        frozenset()
    )
    records = [r for r in caplog.records if r.name == LOGGER]
    assert len(records) == 1
    assert "allowed_origins_invalid" in records[0].getMessage()

    # 403 en los POST protegidos: sin Origin, null, distinto o conjunto vacío
    cases = [(ALLOWED, o) for o in BAD_ORIGINS] + [(frozenset(), ORIGIN)]
    for allowed, origin in cases:
        service = ServiceSpy()
        w = _world(service=service, allowed=allowed)
        token = _session_token(w)
        w.users.calls.clear()
        requests = [
            ("/v1/auth/login", {"json": {"email": EMAIL, "password": PW}}),
            ("/v1/auth/logout", {}),
            ("/chat/stream", {"json": {"question": "hola"}}),
            # cuerpo que no es JSON con origen incorrecto → 403, no 422
            (
                "/v1/auth/login",
                {
                    "content": b"no-json",
                    "headers": {"Content-Type": "application/json"},
                },
            ),
            (
                "/chat/stream",
                {
                    "content": b"no-json",
                    "headers": {"Content-Type": "application/json"},
                },
            ),
        ]
        for url, kw in requests:
            resp = _req(w, "POST", url, token=token, origin=origin, **kw)
            assert resp.status_code == 403, (allowed, origin, url, resp.text)
            assert resp.json() == {"error": "csrf_rejected"}
            assert _set_cookies(resp) == []
        assert w.auth.calls == [], (origin, w.auth.calls)
        assert w.users.calls == []
        assert service.calls == []
        assert w.app.state.allowed_origins == allowed


# --------------------------------------------------------------------------- CA6


def _full_provider() -> ScriptedProvider:
    return ScriptedProvider(
        select={"pages": ["horarios"]},
        assess={"covered_by": ["horarios"], "missing": []},
        answer=["Respuesta guionizada ", "[[p:horarios]]"],
    )


def _none_provider() -> ScriptedProvider:
    return ScriptedProvider(
        select={"pages": ["horarios"]},
        assess={"covered_by": [], "missing": ["clave del wifi"]},
    )


def _gap_rows(base: Path) -> list[dict]:
    path = base / "logs" / "gaps.jsonl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(ln) for ln in lines if ln.strip()]


def test_25_ca6_chat_requires_session_sse_unchanged(tmp_path):
    """@25 CA6 /chat/stream: sin sesión 401 sin llamar al servicio; con sesión, SSE igual y access_id."""
    from chat import format_sse

    # sin sesión válida → 401 antes de leer el cuerpo
    stub = ServiceSpy()
    w = _world(service=stub)
    for bad in (None, "Z" * 43):
        resp = _req(w, "POST", "/chat/stream", token=bad, content=b"no-json")
        assert resp.status_code == 401, resp.text
        assert resp.json() == {"error": "session_required"}
    assert stub.calls == []

    # orden: sesión (401) antes que service None (503); con sesión y sin servicio → 503
    w_none = _world(service=None)
    resp = _req(w_none, "POST", "/chat/stream", json={"question": "hola"})
    assert resp.status_code == 401
    assert resp.json() == {"error": "session_required"}
    resp = _req(
        w_none,
        "POST",
        "/chat/stream",
        token=_session_token(w_none),
        json={"question": "hola"},
    )
    assert resp.status_code == 503
    assert resp.json() == {"error": "chat_unavailable"}

    # con sesión y cuerpo inválido → 422 como hoy
    token = _session_token(w)
    resp = _req(w, "POST", "/chat/stream", token=token, json={"question": ""})
    assert resp.status_code == 422
    assert resp.json() == {"error": "invalid_question"}
    assert stub.calls == []

    cases = [
        ("full", _full_provider, "¿A qué hora abren el sábado?"),
        ("none", _none_provider, "¿Cuál es la clave del wifi?"),
    ]
    for label, make, question in cases:
        route_dir = tmp_path / label / "route"
        ref_dir = tmp_path / label / "ref"
        route_dir.mkdir(parents=True)
        ref_dir.mkdir(parents=True)
        service = ServiceSpy(_service(route_dir, make()))
        service2 = _service(ref_dir, make())

        w = _world(service=service)
        token = _session_token(w)
        resp = _req(w, "POST", "/chat/stream", token=token, json={"question": question})
        assert resp.status_code == 200, resp.text
        assert service.calls == [(question, w.access_id)]

        expected = "".join(
            format_sse(e) for e in service2.events(question, access_id=w.access_id)
        )
        assert resp.text == expected, label

        if label == "none":
            rows = _gap_rows(route_dir)
            assert rows, "la ruta no escribió gaps.jsonl"
            assert rows[-1]["access_id"] == w.access_id
            assert '"coverage":"none"' in resp.text


# --------------------------------------------------------------------------- CA7


def test_25_ca7_auth_unavailable_503_without_details():
    """@25 CA7 auth None o AuthUnavailable → 503 auth_unavailable / chat_unavailable, sin detalles."""
    collected = []
    fake_token = "A" * 43

    # auth None: 503 antes de mirar Origin
    w = _world(service=ServiceSpy(), with_auth=False)
    for origin in (None, "https://otro.test", ORIGIN):
        for method, url, kw in [
            ("POST", "/v1/auth/login", {"json": {"email": EMAIL, "password": PW}}),
            ("POST", "/v1/auth/logout", {}),
            ("GET", "/v1/me", {}),
        ]:
            resp = _req(w, method, url, token=fake_token, origin=origin, **kw)
            assert resp.status_code == 503, (origin, url, resp.text)
            assert resp.json() == {"error": "auth_unavailable"}
            collected.append(resp)
        resp = _req(
            w,
            "POST",
            "/chat/stream",
            token=fake_token,
            origin=origin,
            json={"question": "hola"},
        )
        assert resp.status_code == 503, (origin, resp.text)
        assert resp.json() == {"error": "chat_unavailable"}
        collected.append(resp)

    # repositorios caídos: Auth levanta AuthUnavailable
    stub = ServiceSpy()
    w = _world(service=stub, failing=True)
    for method, url, kw in [
        ("POST", "/v1/auth/login", {"json": {"email": EMAIL, "password": PW}}),
        ("POST", "/v1/auth/logout", {}),
        ("GET", "/v1/me", {}),
    ]:
        resp = _req(w, method, url, token=fake_token, **kw)
        assert resp.status_code == 503, (url, resp.text)
        assert resp.json() == {"error": "auth_unavailable"}
        collected.append(resp)
    resp = _req(w, "POST", "/chat/stream", token=fake_token, json={"question": "hola"})
    assert resp.status_code == 503, resp.text
    assert resp.json() == {"error": "chat_unavailable"}
    assert stub.calls == []
    collected.append(resp)

    # el resto de errores de las cuatro rutas: forma {"error": …}, nunca {"detail": …}
    w = _world(service=ServiceSpy())
    collected += [
        _req(w, "GET", "/v1/me", origin=None),
        _req(w, "POST", "/v1/auth/login", origin=None, json={}),
        _req(w, "POST", "/v1/auth/login", json={"email": 1, "password": PW}),
        _req(w, "POST", "/v1/auth/login", json={"email": EMAIL, "password": "mala"}),
        _req(w, "POST", "/v1/auth/logout", origin="https://otro.test"),
        _req(w, "POST", "/chat/stream", json={"question": "hola"}),
        _req(w, "POST", "/chat/stream", origin=None, json={"question": "hola"}),
    ]
    for resp in collected:
        assert resp.status_code in (401, 403, 422, 503), resp.status_code
        body = resp.json()
        assert "error" in body and "detail" not in body, body
        for bad in (SENTINEL, "postgresql", "Traceback", "DATABASE_URL", "SELECT"):
            assert bad not in resp.text, (bad, resp.text)


# --------------------------------------------------------------------------- CA8


def test_25_ca8_main_wiring_state_deps_and_threadpool():
    """@25 CA8 línea de app, application.state, deps (request), sin query, def y fuera del bucle."""
    from fastapi import Request
    from fastapi.routing import APIRoute

    src = MAIN_PY.read_text(encoding="utf-8")
    assert (
        "app = create_app(build_service(), build_auth(), "
        "allowed_origins=build_allowed_origins())"
    ) in src.splitlines()

    main = importlib.import_module("main")
    deps = importlib.import_module("deps")
    params = inspect.signature(main.create_app).parameters
    assert list(params)[:2] == ["service", "auth"]
    assert params["allowed_origins"].kind is inspect.Parameter.KEYWORD_ONLY
    assert main.DEFAULT_ALLOWED_ORIGINS == frozenset({"http://localhost:3000"})
    assert main.create_app(None, None).state.allowed_origins == (
        main.DEFAULT_ALLOWED_ORIGINS
    )

    stub = ServiceSpy()
    w = _world(service=stub)
    assert w.app.state.auth is w.auth
    assert w.app.state.allowed_origins == ALLOWED

    for name in (
        "require_auth",
        "require_chat_auth",
        "require_origin",
        "current_user",
        "chat_user",
    ):
        fn = getattr(deps, name)
        sig = inspect.signature(fn)
        assert list(sig.parameters) == ["request"], name
        ann = sig.parameters["request"].annotation
        assert ann is Request or ann == "Request", (name, ann)
        assert not inspect.iscoroutinefunction(fn), name

    paths = w.app.openapi()["paths"]
    for path, method in [
        ("/v1/auth/login", "post"),
        ("/v1/auth/logout", "post"),
        ("/v1/me", "get"),
        ("/chat/stream", "post"),
    ]:
        op = paths[path][method]
        query = [p for p in op.get("parameters", []) if p.get("in") == "query"]
        assert query == [], (path, query)

    endpoints = {}
    for route in w.app.routes:
        if isinstance(route, APIRoute):
            for m in route.methods:
                endpoints[(m, route.path)] = route.endpoint
    for key in [
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/logout"),
        ("GET", "/v1/me"),
    ]:
        assert key in endpoints, key
        assert inspect.iscoroutinefunction(endpoints[key]) is False, key

    # ninguna llamada a Auth corre con un bucle de eventos activo
    token = _session_token(w)
    assert _login(w, {"email": EMAIL, "password": PW}).status_code == 200
    assert _req(w, "GET", "/v1/me", token=token, origin=None).status_code == 200
    resp = _req(w, "POST", "/chat/stream", token=token, json={"question": "hola"})
    assert resp.status_code == 200, resp.text
    assert _req(w, "POST", "/v1/auth/logout", token=token).status_code == 204
    names = {c.name for c in w.auth.calls}
    assert names == {"login", "resolve", "logout"}, names
    assert len(w.auth.named("resolve")) >= 2
    assert [c for c in w.auth.calls if c.in_loop] == []
    assert stub.calls and stub.calls[0][1] == w.access_id


# --------------------------------------------------------------------------- CA9


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def test_25_ca9_docs_risks_env_example():
    """@25 CA9 manual (rutas, códigos, §2 KB_ALLOWED_ORIGINS, §9 @25), .env.example y RISKS R-chat-401."""
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert lines.count("KB_ALLOWED_ORIGINS=") == 1
    i = lines.index("KB_ALLOWED_ORIGINS=")
    assert i > 0
    assert lines[i - 1].startswith("#") and "# @25 CA9" in lines[i - 1], lines[i - 1]

    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")
    for needle in (
        "POST /v1/auth/login",
        "POST /v1/auth/logout",
        "GET /v1/me",
        "csrf_rejected",
        "session_required",
        "invalid_credentials",
        "invalid_login",
        "auth_unavailable",
        "allowed_origins_invalid",
    ):
        assert needle in manual, needle

    s2 = section(manual, "2. Variables de entorno")
    assert "KB_ALLOWED_ORIGINS" in s2
    for ln in manual.splitlines():
        assert not re.search(r"KB_ALLOWED_ORIGINS=\S", ln), ln

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    spec_col = _cells(rows[0]).index("Spec")

    def spec_of(needle: str) -> list[str]:
        return [_cells(r)[spec_col] for r in rows if needle in r]

    for needle in ("/v1/auth/login", "ChatService.events(question, access_id="):
        specs = spec_of(needle)
        assert specs, needle
        assert all("@25" in s for s in specs), (needle, specs)

    require_local_doc(RISKS)  # @21 CA10
    for line in RISKS.read_text(encoding="utf-8").splitlines():
        cells = _cells(line)
        if cells and cells[0] == "R-chat-401":
            row = " | ".join(cells)
            # @27 CA13 la fila puede estar abierta o cerrada; su estado lo verifica
            # test_27_ca13_risk_chat_401_closed. La mitigación conserva la frase.
            assert "se cierra con @27" in row, row
            break
    else:
        raise AssertionError("fila R-chat-401 no encontrada en docs/RISKS.md")
