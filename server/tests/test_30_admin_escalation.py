"""Tests de @30: `require_role("admin")`, rutas `/v1/admin/*` y pruebas de escalada.

Plan: docs/plans/specs/beta-2-0/30-roles-admin-escalada.md (CA1-CA18).
Sin red ni base de datos: `Auth` (@24) usa los dobles de
`fake_repos.py`; la wiki y los logs son sintéticos y viven en `tmp_path`. Los tests
recorren las rutas de la app, no una lista fija: una ruta de Admin nueva queda
cubierta sin reescribirlos. Los módulos de la app se importan dentro de cada test
para que la colección no falle antes de que existan.
"""

from __future__ import annotations

import builtins
import contextlib
import errno
import importlib
import inspect
import io
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import require_local_doc
from test_21_secrets_stage1 import section
from test_25_auth_routes import (
    ALLOWED,
    API_MANUAL,
    ORIGIN,
    PW,
    SECRET,
    SENTINEL,
    TC_IP,
    _cells,
    _invalid_credentials_message,
    _req,
    _set_cookies,
)

T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
USER_EMAIL = "ana@example.test"
ADMIN_EMAIL = "root@example.test"
INVENTED = "Z" * 43  # formato válido, sin sesión
WIKI_BODY_MARKER = "MARCA-UNICA-WIKI-7f3a"
ADMIN_PREFIX = "/v1/admin/"
TRACES = "/v1/admin/traces"
COVERAGE = "/v1/admin/retrieval/coverage"
# Rutas mínimas que el recorrido debe encontrar (ruta -> name).
EXPECTED_ADMIN = {
    TRACES: "admin.traces",
    COVERAGE: "admin.coverage",
    "/v1/admin/wiki": "admin.wiki",
}
# Rutas que leen `limit` y los logs que abre cada una.
LOG_ROUTES = {
    TRACES: ("traces.jsonl",),
    COVERAGE: ("traces.jsonl", "gaps.jsonl"),
}
DOC_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
BOOT_LOGGER = "kb.bootstrap"

FORBIDDEN = {"error": "forbidden"}
SESSION_REQUIRED = {"error": "session_required"}
AUTH_UNAVAILABLE = {"error": "auth_unavailable"}
ADMIN_UNAVAILABLE = {"error": "admin_unavailable"}
INVALID_LIMIT = {"error": "invalid_limit"}


# --------------------------------------------------------------------------- dobles


class Clock:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


class SwitchRepo:
    """Envuelve un repositorio: cuenta sus llamadas y, con `down`, todas fallan."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.down = False
        self.calls: list[tuple[str, tuple]] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name.startswith("_") or not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            self.calls.append((name, args))
            if self.down:
                raise RuntimeError(SENTINEL)
            return attr(*args, **kwargs)

        return wrapped


class SpyLock:
    """Lock que registra cuántas veces se tomó y si está tomado."""

    def __init__(self) -> None:
        self.held = False
        self.entered = 0

    def __enter__(self):
        self.entered += 1
        self.held = True
        return self

    def __exit__(self, *exc) -> bool:
        self.held = False
        return False


# --------------------------------------------------------------------------- wiki y logs


def _page(page_id: str, title: str, body: str) -> str:
    return f"---\nid: {page_id}\ntitle: {title}\n---\n{body}\n"


def _make_wiki(tmp_path: Path, *, index: bool = True) -> Path:
    """Wiki sintética: dos páginas válidas y dos archivos omitidos, todos con la marca."""
    wiki = tmp_path / "wiki"
    (wiki / "tramites").mkdir(parents=True)
    text = f"texto {WIKI_BODY_MARKER}"
    title = f"Titulo {WIKI_BODY_MARKER}"
    (wiki / "horarios.md").write_text(_page("horarios", title, text), "utf-8")
    (wiki / "tramites" / "alta.md").write_text(_page("alta", title, text), "utf-8")
    (wiki / "suelta.md").write_text(f"sin frontmatter {text}\n", "utf-8")
    (wiki / "enlace.md").symlink_to(wiki / "horarios.md")
    if index:
        (wiki / "_index.md").write_text(f"# Indice {text}\n", "utf-8")
    return wiki


def _make_logs(tmp_path: Path) -> Path:
    """Una traza y un vacío válidos, cada uno con una clave extra `text` con la marca."""
    logs = tmp_path / "logs"
    logs.mkdir()
    common = {
        "ts": "2026-01-05T12:00:00+00:00",
        "access_id": "acceso-sintetico",
        "question": "pregunta sintetica",
        "coverage": "none",
        "pages": ["horarios.md"],
        "missing": ["dato sintetico"],
        "missing_count": 1,
        "text": WIKI_BODY_MARKER,
    }
    trace = {
        **common,
        "provider": None,
        "latency_ms": 12,
        "error": None,
        "gap_id": "g1",
    }
    (logs / "traces.jsonl").write_text(json.dumps(trace) + "\n", "utf-8")
    (logs / "gaps.jsonl").write_text(json.dumps({"id": "g1", **common}) + "\n", "utf-8")
    return logs


def _trace(question: str, **over) -> dict:
    """Traza válida con exactamente las claves que entrega la API."""
    return {
        "ts": "2026-01-05T12:00:00.000+00:00",
        "access_id": "acceso-sintetico",
        "question": question,
        "coverage": "none",
        "pages": ["horarios.md", "tramites/alta.md"],
        "missing": ["dato sintetico"],
        "missing_count": 1,
        "provider": "proveedor-sintetico",
        "latency_ms": 12,
        "error": None,
        "gap_id": "g1",
        **over,
    }


def _gap(question: str, **over) -> dict:
    """Vacío válido con exactamente las claves que entrega la API."""
    return {
        "id": "g1",
        "ts": "2026-01-05T12:00:00.000+00:00",
        "access_id": "acceso-sintetico",
        "question": question,
        "coverage": "none",
        "pages": ["horarios.md"],
        "missing": ["dato sintetico"],
        "missing_count": 1,
        **over,
    }


def _write_log(w, name: str, lines: list) -> None:
    """Escribe el log sintético: dict → línea JSON como la de gaplog; bytes → tal cual."""
    data = [
        line
        if isinstance(line, bytes)
        else json.dumps(line, ensure_ascii=False).encode("utf-8")
        for line in lines
    ]
    (w.data.logs_dir / name).write_bytes(b"".join(d + b"\n" for d in data))


# --------------------------------------------------------------------------- app


def _world(tmp_path, *, with_admin=True, with_auth=True, index=True):
    """App con un User, un Admin, repositorios que se pueden caer y reloj inyectado."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo
    from fastapi.testclient import TestClient

    import auth as auth_mod
    from wiki_tools import WikiReader

    admin_mod = importlib.import_module("admin")
    main = importlib.import_module("main")
    clock = Clock(T0)
    raw_users = InMemoryUserRepo(now=clock)
    pw_hash = auth_mod.hash_password(PW)
    user = raw_users.create(USER_EMAIL, pw_hash, ["user"])
    admin = raw_users.create(ADMIN_EMAIL, pw_hash, ["admin"])
    users = SwitchRepo(raw_users)
    sessions = SwitchRepo(InMemorySessionRepo())
    audit = SwitchRepo(InMemoryAuditRepo())
    real = auth_mod.Auth(
        users,
        sessions,
        audit,
        secret=SECRET,
        invalid_credentials_message=_invalid_credentials_message(),
        now=clock,
    )
    data = None
    if with_admin:
        data = admin_mod.AdminData(
            logs_dir=_make_logs(tmp_path),
            wiki=WikiReader(_make_wiki(tmp_path, index=index)),
        )
    app = main.create_app(
        None, real if with_auth else None, data, allowed_origins=ALLOWED
    )
    return SimpleNamespace(
        app=app,
        client=TestClient(app),
        auth=real,
        clock=clock,
        user=user,
        admin=admin,
        users=users,
        sessions=sessions,
        audit=audit,
        data=data,
        ip_hash=auth_mod.hash_ip(SECRET, TC_IP),  # = client_ip(request) en TestClient
    )


def _token(w, email: str) -> str:
    result = w.auth.login(email, PW, previous_token=None, ip=None)
    assert result is not None
    return result[1]


def _get(w, path, token=None, **kw):
    return _req(w, "GET", path, token=token, origin=None, **kw)


def _events(w) -> list[tuple]:
    return w.audit._inner.read_events()


def _walk(app) -> list:
    """@30 CA3 (a): los APIRoute de la app; cualquier entrada desconocida hace fallar."""
    from fastapi.routing import APIRoute

    found = []
    for entry in app.routes:
        if isinstance(entry, APIRoute):
            found.append(entry)
            continue
        path = getattr(entry, "path", None)
        assert path in DOC_PATHS, f"entrada desconocida: {type(entry).__name__} {path}"
    return found


def _admin_routes(app) -> list:
    """Todas las rutas /v1/admin/* del recorrido; nunca vacío."""
    routes = [r for r in _walk(app) if r.path.startswith(ADMIN_PREFIX)]
    assert set(EXPECTED_ADMIN) <= {r.path for r in routes}
    return routes


def _admin_paths(app) -> list[str]:
    return [r.path for r in _admin_routes(app)]


def _with_bad_limit(path: str) -> tuple[str, str]:
    """La ruta sola y con un `limit` inválido (un error anterior debe ganarle)."""
    return path, f"{path}?limit=0"


def _dependency_calls(dependant) -> list:
    calls = []
    for sub in dependant.dependencies:
        calls.append(sub.call)
        calls.extend(_dependency_calls(sub))
    return calls


def _assert_error(resp, status: int, body: dict, ctx=None) -> None:
    """Estado y cuerpo exactos: el cuerpo no lleva datos ni detalles."""
    assert resp.status_code == status, (ctx, resp.text)
    assert resp.json() == body, ctx


# --------------------------------------------------------------------------- CA1


def test_30_ca1_role_capabilities_exact_values():
    """@30 CA1 capacidades exactas por rol; require_role: def (request: Request) o ValueError."""
    from fastapi import Request

    from repos import ROLES

    perms = importlib.import_module("permissions")
    assert set(perms.ROLE_CAPABILITIES) == set(ROLES)
    assert perms.ROLE_CAPABILITIES["admin"] == {
        "chat",
        "me",
        "admin.traces",
        "admin.coverage",
        "admin.wiki",
        "admin.audit",  # @34 CA1
    }
    assert perms.ROLE_CAPABILITIES["user"] == {"chat", "me"}

    for dep in (perms.require_role("admin"), perms.REQUIRE_ADMIN):
        assert not inspect.iscoroutinefunction(dep)
        params = inspect.signature(dep).parameters
        assert list(params) == ["request"]
        assert params["request"].annotation in (Request, "Request")
        assert params["request"].default is inspect.Parameter.empty

    with pytest.raises(ValueError):
        perms.require_role("otro")


# --------------------------------------------------------------------------- CA2


def test_30_ca2_admin_routes_require_admin(tmp_path):
    """@30 CA2 cada /v1/admin/* lleva REQUIRE_ADMIN, es def y su name es capacidad solo de admin."""
    w = _world(tmp_path)
    perms = importlib.import_module("permissions")
    only_admin = perms.ROLE_CAPABILITIES["admin"] - perms.ROLE_CAPABILITIES["user"]

    routes = _admin_routes(w.app)
    for route in routes:
        assert perms.REQUIRE_ADMIN in _dependency_calls(route.dependant), route.path
        assert not inspect.iscoroutinefunction(route.endpoint), route.path
        assert route.name in only_admin, (route.path, route.name)

    by_path = {r.path: r for r in routes}
    for path, name in EXPECTED_ADMIN.items():
        assert by_path[path].methods == {"GET"}, path
        assert by_path[path].name == name


# --------------------------------------------------------------------------- CA3


def test_30_ca3_all_routes_deny_without_session(tmp_path):
    """@30 CA3 sin cookie, toda ruta fuera de PUBLIC_ROUTES responde 401 session_required."""
    w = _world(tmp_path)
    perms = importlib.import_module("permissions")
    assert perms.PUBLIC_ROUTES == {
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/logout"),
    }

    every = {(m, r.path) for r in _walk(w.app) for m in r.methods}
    assert perms.PUBLIC_ROUTES <= every
    protected = every - perms.PUBLIC_ROUTES
    assert {("GET", "/v1/me"), ("POST", "/chat/stream")} <= protected
    assert {("GET", path) for path in EXPECTED_ADMIN} <= protected

    for method, path in sorted(protected):
        url = re.sub(r"\{[^}]*\}", "x", path)
        origin = None if method == "GET" else ORIGIN
        resp = _req(w, method, url, origin=origin)
        _assert_error(resp, 401, SESSION_REQUIRED, (method, path))


def test_30_ca3_walk_rejects_unknown_route_entries(tmp_path):
    """@30 CA3 el recorrido falla con include_router, Mount u otra entrada que no sea APIRoute."""
    from fastapi import APIRouter, FastAPI
    from starlette.responses import PlainTextResponse

    def endpoint():
        return {}

    def plain(_request):
        return PlainTextResponse("x")

    def with_router(app):
        router = APIRouter()
        router.add_api_route("/v1/admin/oculta", endpoint, methods=["GET"])
        app.include_router(router)

    changes = {
        "include_router": with_router,
        "mount": lambda app: app.mount("/v1/admin/sub", FastAPI()),
        "starlette_route": lambda app: app.add_route("/v1/admin/plana", plain),
    }
    for name, change in changes.items():
        app = FastAPI()
        app.add_api_route("/directa", endpoint, methods=["GET"])
        assert [r.path for r in _walk(app)] == ["/directa"]
        change(app)
        with pytest.raises(AssertionError, match="entrada desconocida"):
            _walk(app)
            pytest.fail(f"el recorrido aceptó {name}")

    # la app real pasa el mismo recorrido y contiene las rutas de Admin
    assert _admin_routes(_world(tmp_path).app)


# --------------------------------------------------------------------------- CA4


def test_30_ca4_user_gets_403_and_access_denied(tmp_path):
    """@30 CA4 User en /v1/admin/*: 403 forbidden y un solo access_denied (actor, path sin query, IP con hash)."""
    w = _world(tmp_path)
    token = _token(w, USER_EMAIL)
    for path in _admin_paths(w.app):
        # el rol se revisa antes que los parámetros: un `limit` inválido sigue en 403
        for url in (path, f"{path}?x=dato-en-query", f"{path}?limit=500"):
            before = len(_events(w))
            _assert_error(_get(w, url, token), 403, FORBIDDEN, url)
            new = _events(w)[before:]
            assert new == [("access_denied", w.user.id, path, w.ip_hash)], url


def test_30_ca4_audit_target_is_the_declared_path(tmp_path):
    """@30 CA4 CA12 un salto de línea codificado en la URL no llega a `target`."""
    w = _world(tmp_path)
    user_token, admin_token = _token(w, USER_EMAIL), _token(w, ADMIN_EMAIL)
    for path in _admin_paths(w.app):
        before = len(_events(w))
        _get(w, f"{path}%0A", user_token)
        _get(w, f"{path}%0A", admin_token)
        new = _events(w)[before:]
        assert [(e[0], e[2]) for e in new] in (
            [("access_denied", path), ("admin_view", path)],
            [],  # si el enrutador deja de aceptar esa URL (404), no hay registro
        ), path


# --------------------------------------------------------------------------- CA5


def test_30_ca5_client_supplied_role_ignored(tmp_path):
    """@30 CA5 un rol enviado por query, encabezado, cookie o cuerpo no cambia el 403."""
    w = _world(tmp_path)
    token = _token(w, USER_EMAIL)
    variants = [
        {"params": {"role": "admin"}},
        {"params": {"roles": "admin"}},
        {"headers": {"X-Role": "admin"}},
        {"headers": {"X-User-Roles": "admin"}},
        {"extra_cookie": "role=admin"},
        {"json": {"role": "admin"}},
    ]
    for path in _admin_paths(w.app):
        for kw in variants:
            _assert_error(_get(w, path, token, **kw), 403, FORBIDDEN, (path, kw))


# --------------------------------------------------------------------------- CA6


def test_30_ca6_bad_cookies_401_and_fixation(tmp_path):
    """@30 CA6 cookie alterada, revocada, vencida o fijada antes del login: 401 en /v1/admin/*."""
    from auth import SESSION_IDLE_TTL

    w = _world(tmp_path)
    paths = _admin_paths(w.app)
    token = _token(w, ADMIN_EMAIL)
    tampered = ("B" if token[0] != "B" else "C") + token[1:]
    revoked = _token(w, ADMIN_EMAIL)
    w.auth.logout(revoked, ip=None)

    for path in paths:
        assert _get(w, path, token).status_code == 200, path  # control
        for bad in (tampered, revoked):
            _assert_error(_get(w, path, bad), 401, SESSION_REQUIRED, path)

    w.clock.t = T0 + SESSION_IDLE_TTL + timedelta(seconds=1)
    for path in paths:
        _assert_error(_get(w, path, token), 401, SESSION_REQUIRED, path)

    # fijación: el valor puesto antes del login nunca pasa a ser una sesión
    body = {"email": ADMIN_EMAIL, "password": PW}
    resp = _req(w, "POST", "/v1/auth/login", token=INVENTED, json=body)
    assert resp.status_code == 200, resp.text
    cookies = _set_cookies(resp)
    assert len(cookies) == 1
    fresh = cookies[0][0]
    assert fresh != INVENTED
    for path in paths:
        assert _get(w, path, fresh).status_code == 200, path
        _assert_error(_get(w, path, INVENTED), 401, SESSION_REQUIRED, path)


# --------------------------------------------------------------------------- CA7


def test_30_ca7_idor_other_user_ids(tmp_path):
    """@30 CA7 ids de otro usuario en la URL: 403, datos propios y 404; nunca sus identificadores."""
    from auth import derive_access_id

    w = _world(tmp_path)
    other_access = derive_access_id(SECRET, w.admin.id)
    other_uuid = str(w.admin.id)
    _write_log(w, "traces.jsonl", [_trace("q1", access_id=other_access)])
    token = _token(w, USER_EMAIL)

    responses = {
        "traces": _get(w, f"{TRACES}?access_id={other_access}", token),
        "me": _get(w, f"/v1/me?user_id={other_uuid}", token),
        "users": _get(w, f"/v1/users/{other_uuid}", token),
    }
    _assert_error(responses["traces"], 403, FORBIDDEN)
    assert responses["me"].status_code == 200
    assert responses["me"].json() == {
        "access_id": derive_access_id(SECRET, w.user.id),
        "roles": ["user"],
    }
    assert responses["users"].status_code == 404
    for name, resp in responses.items():
        assert other_access not in resp.text, name
        assert other_uuid not in resp.text, name


# --------------------------------------------------------------------------- CA8


def _traces(w, token, query: str = "") -> dict:
    resp = _get(w, TRACES + query, token)
    assert resp.status_code == 200, (query, resp.text)
    return resp.json()


def test_30_ca8_traces_fields_order_limit(tmp_path):
    """@30 CA8 trazas de la última línea hacia atrás, claves exactas, `limit` 50 por defecto y tope 200."""
    logreader = importlib.import_module("logreader")
    assert (logreader.DEFAULT_LIMIT, logreader.MAX_LIMIT) == (50, 200)
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)

    lines = [_trace(f"q{i}") for i in range(205)]
    _write_log(w, "traces.jsonl", lines)
    newest = lines[::-1]
    for query, count in (
        ("", 50),
        ("?limit=1", 1),
        ("?limit=2", 2),
        ("?limit=200", 200),
        ("?limit=2&access_id=otro&role=user", 2),  # otros parámetros se ignoran
        ("?limite=0", 50),
    ):
        expected = {"traces": newest[:count], "invalid_lines": 0}
        assert _traces(w, token, query) == expected, query

    # clave ausente → null; cualquier otra se descarta; texto con separador Unicode
    only_coverage = dict.fromkeys(_trace("x")) | {"coverage": "full"}
    odd = _trace(f"ñandú{chr(0x2028)}{chr(0x85)}fin", coverage=None, error="timeout")
    extra = odd | {"text": WIKI_BODY_MARKER, "id": "x", "otra": {"a": [1]}}
    _write_log(w, "traces.jsonl", [{"coverage": "full"}, extra])
    body = _traces(w, token)
    assert body == {"traces": [odd, only_coverage], "invalid_lines": 0}
    assert all(set(item) == set(_trace("x")) for item in body["traces"])

    # archivo vacío o inexistente
    log = w.data.logs_dir / "traces.jsonl"
    log.write_bytes(b"")
    assert _traces(w, token) == {"traces": [], "invalid_lines": 0}
    log.unlink()
    assert _traces(w, token) == {"traces": [], "invalid_lines": 0}
    assert not log.exists()


BAD_LIMITS = [
    "limit=1&limit=2",
    "limit=5&limit=5",
    "limit=",
    "limit=0",
    "limit=201",
    "limit=1000",
    "limit=-1",
    "limit=%2B5",
    "limit=1_0",
    "limit=05",
    "limit=5.0",
    "limit=abc",
    "limit=%205",
    "limit=5%20",
    "limit=5%0A",
    "limit=%D9%A5",  # 5 arábigo-índico
    "limit=%EF%BC%95",  # 5 de ancho completo
]


def test_30_ca8_invalid_limit_422(tmp_path):
    """@30 CA8 CA9 `limit` inválido → 422 invalid_limit (nunca `detail`); la ruta de la wiki no lo lee."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    for query in BAD_LIMITS:
        for path in LOG_ROUTES:
            url = f"{path}?{query}"
            _assert_error(_get(w, url, token), 422, INVALID_LIMIT, url)
        assert _get(w, f"/v1/admin/wiki?{query}", token).status_code == 200, query


def _raw(value: bytes, key: bytes = b"missing_count") -> bytes:
    """Línea mínima con `value` tal cual; con un valor normal es válida."""
    return b'{"coverage":"none","' + key + b'":' + value + b"}"


def _dumps(**fields) -> bytes:
    return json.dumps({"coverage": "none", **fields}).encode("utf-8")


# Inválidas en los dos archivos (§2 "Línea válida").
INVALID_LINES = {
    "texto": b"no-json",
    "truncada": b'{"coverage":"none"',
    "lista": b"[]",
    "pages null": b'{"coverage":"none","pages":null}',
    "cadena": b'"none"',
    "numero": b"1",
    "null": b"null",
    "utf8": _raw(b'"\xff"'),
    "nan": _raw(b"NaN"),
    "infinity": _raw(b"Infinity"),
    "-infinity": _raw(b"-Infinity"),
    "1e999": _raw(b"1e999"),
    "-1e999": _raw(b"-1e999"),
    "nan en clave descartada": _raw(b'{"a":[NaN]}', b"extra"),
    "1e999 en clave descartada": _raw(b"1e999", b"extra"),
    "sustituto en valor": _raw(b'"\\ud800"', b"question"),
    "sustituto anidado": _raw(b'["\\ud800"]', b"missing"),
    "sustituto en clave": _raw(b"1", b"\\ud800"),
    "anidamiento": _raw(b"[" * 100_000 + b"]" * 100_000),
    "entero enorme": _raw(b"9" * 5000),
    "sin coverage": b"{}",
    "coverage vacio": b'{"coverage":""}',
    "coverage otro": b'{"coverage":"otra"}',
    "coverage numero": b'{"coverage":1}',
    "coverage lista": b'{"coverage":["none"]}',
    "coverage objeto": b'{"coverage":{"none":1}}',
    "pages absoluta": _dumps(pages=["/srv/x.md"]),
    "pages ..": _dumps(pages=["../x.md"]),
    "pages .. interno": _dumps(pages=["a.md", "a/../x.md"]),
    "pages .": _dumps(pages=["./x.md"]),
    "pages salto final": _dumps(pages=["x.md\n"]),
    "pages otra extension": _dumps(pages=["x.txt"]),
    "pages cadena": _dumps(pages="x.md"),
    "pages objeto": _dumps(pages={"x.md": 1}),
    "pages numero": _dumps(pages=[1]),
    "pages null dentro": _dumps(pages=[None]),
    "pages lista dentro": _dumps(pages=[["x.md"]]),
}
BLANK_LINES = [b"", b"   ", b" \t "]


def test_30_ca8_invalid_lines_counted_never_500(tmp_path):
    """@30 CA8 CA9 una línea inválida se cuenta y se salta, nunca da 500; las líneas en blanco no cuentan."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    t1, t2, g1, g2 = _trace("q1"), _trace("q2"), _gap("q1"), _gap("q2")
    zero = {"full": 0, "partial": 0, "none": 0, "error": 0}

    def coverage(query=""):
        resp = _get(w, COVERAGE + query, token)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def check(trace_lines, gap_lines, bad_traces, bad_gaps, ctx):
        _write_log(w, "traces.jsonl", [*trace_lines, t1, *BLANK_LINES, t2])
        _write_log(w, "gaps.jsonl", [*gap_lines, g1, *BLANK_LINES, g2])
        # con limit=1 igual se cuentan las inválidas de todo el archivo
        for query, count in (("", 2), ("?limit=1", 1)):
            assert _traces(w, token, query) == {
                "traces": [t2, t1][:count],
                "invalid_lines": bad_traces,
            }, ctx
            assert coverage(query) == {
                "totals": zero | {"none": 2},
                "gaps": [g2, g1][:count],
                "invalid_lines": bad_traces + bad_gaps,
            }, ctx

    check([], [], 0, 0, "control")
    for name, line in INVALID_LINES.items():
        check([line], [line], 1, 1, name)
    every = list(INVALID_LINES.values())
    check(every, [], len(every), 0, "todas en traces")
    check([], every, 0, len(every), "todas en gaps")
    # `full` y null solo valen en traces.jsonl
    check([], [_gap("x", coverage="full")], 0, 1, "gap full")
    check([], [_gap("x", coverage=None)], 0, 1, "gap null")

    # última línea a medias (la API escribe mientras se lee)
    _write_log(w, "traces.jsonl", [t1])
    with (w.data.logs_dir / "traces.jsonl").open("ab") as handle:
        handle.write(b'{"ts":"2026')
    assert _traces(w, token) == {"traces": [t1], "invalid_lines": 1}

    # anidamiento intermedio: válida o no, nunca un 500
    deep = b"[" * 5000 + b"]" * 5000
    for key in (b"missing_count", b"extra"):
        for name in ("traces.jsonl", "gaps.jsonl"):
            _write_log(w, name, [_raw(deep, key)])
        for path in LOG_ROUTES:
            assert _get(w, path, token).status_code == 200, (path, key)


# Contenido que `gaplog` nunca escribe, por campo común a los dos archivos.
BAD_FIELDS = {
    "ts": ["/srv/x", "ayer", "", 5, None, {}],
    "access_id": ["/srv/x", "a b", "", "a" * 65, 5, {}],
    "question": [None, 5, {"t": "x"}, ["x"]],
    "missing": ["x", {"a": 1}, [1], [None], [["x"]]],
    "missing_count": [-1, 1.5, True, "1", None, []],
}
BAD_TRACE_FIELDS = {
    "provider": ["/srv/x", "", 5, {"t": "x"}],
    "latency_ms": [-1, 1.5, True, "hola", None, {}],
    "error": ["/srv/app/secreto.txt", "Error X", "", 5, {}],
    "gap_id": ["/srv/x", "a.b", "", 5, []],
}
BAD_GAP_FIELDS = {"id": ["/srv/x", "a.b", "", 5, None, []]}


def test_30_ca8_field_content_validated(tmp_path):
    """@30 CA8 CA9 un campo con tipo o formato que gaplog no escribe invalida la línea."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)

    def counts():
        resp = _get(w, COVERAGE, token)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        traces = _traces(w, token)
        return len(traces["traces"]), sum(body["totals"].values()), len(body["gaps"])

    _write_log(w, "traces.jsonl", [_trace("q")])
    _write_log(w, "gaps.jsonl", [_gap("q")])
    assert counts() == (1, 1, 1)  # control
    for field, values in (BAD_FIELDS | BAD_TRACE_FIELDS).items():
        for value in values:
            _write_log(w, "traces.jsonl", [_trace("q") | {field: value}])
            assert counts() == (0, 0, 1), (field, value)
            assert _traces(w, token)["invalid_lines"] == 1, (field, value)
    _write_log(w, "traces.jsonl", [_trace("q")])
    for field, values in (BAD_FIELDS | BAD_GAP_FIELDS).items():
        for value in values:
            _write_log(w, "gaps.jsonl", [_gap("q") | {field: value}])
            assert counts() == (1, 1, 0), (field, value)
            body = _get(w, COVERAGE, token).json()
            assert body["invalid_lines"] == 1, (field, value)


def test_30_ca8_everything_gaplog_writes_is_readable(tmp_path):
    """@30 CA8 CA9 escribe con LogWriter y lee por la API: si los formatos se separan, falla."""
    import logreader
    from gaplog import LogWriter

    # todo campo que sale tiene su regla; coverage se valida aparte
    shown = set(logreader.TRACE_FIELDS) | set(logreader.GAP_FIELDS)
    assert set(logreader._CHECKS) == shown - {"coverage"}

    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    for name in ("traces.jsonl", "gaps.jsonl"):
        (w.data.logs_dir / name).unlink()
    writer = LogWriter(w.data.logs_dir)
    cases = [
        {"coverage": "full", "pages": ["a/b.md"], "missing": []},
        {"coverage": "partial", "pages": ["a.md"], "missing": ["dato"]},
        {"coverage": "none", "pages": [], "missing": ["x" * 600, "y" * 600]},
        {"coverage": None, "pages": [], "missing": []},
    ]
    for access_id in (None, "a" * 32):
        for case in cases:
            gap_id = None
            if case["coverage"] in ("partial", "none"):
                gap_id = writer.record_gap(access_id=access_id, question="¿q?", **case)
                assert gap_id
            assert writer.record_trace(
                access_id=access_id,
                question="¿q?",
                provider=None if access_id is None else "gemini_free",
                latency_ms=0,
                error="internal_error" if case["coverage"] is None else None,
                gap_id=gap_id,
                **case,
            )
    body = _traces(w, token)
    assert (len(body["traces"]), body["invalid_lines"]) == (8, 0)
    resp = _get(w, COVERAGE, token).json()
    assert resp["totals"] == {"full": 2, "partial": 2, "none": 2, "error": 2}
    assert (len(resp["gaps"]), resp["invalid_lines"]) == (4, 0)

    # mismas claves y valores que el archivo: detecta un campo renombrado o quitado
    def written(name):
        lines = (w.data.logs_dir / name).read_text("utf-8").splitlines()
        return [json.loads(line) for line in reversed(lines)]

    assert body["traces"] == written("traces.jsonl")
    assert resp["gaps"] == written("gaps.jsonl")


# --------------------------------------------------------------------------- CA9


def test_30_ca9_coverage_totals_and_gaps(tmp_path):
    """@30 CA9 totales de todas las trazas por coverage y vacíos con claves exactas, el más nuevo primero."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)

    def coverage(query=""):
        resp = _get(w, COVERAGE + query, token)
        assert resp.status_code == 200, (query, resp.text)
        return resp.json()

    counts = {"full": 60, "partial": 2, "none": 3, None: 1}
    traces = [_trace("q", coverage=c) for c, n in counts.items() for _ in range(n)]
    totals = {"full": 60, "partial": 2, "none": 3, "error": 1}
    gaps = [
        _gap(f"q{i}", id=f"g{i}", coverage=("none", "partial")[i % 2])
        for i in range(205)
    ]
    _write_log(w, "traces.jsonl", traces)
    _write_log(w, "gaps.jsonl", gaps)
    for query, count in (("", 50), ("?limit=2", 2), ("?limit=200", 200)):
        assert (
            coverage(query)
            == {
                "totals": totals,  # `limit` no acota los totales
                "gaps": gaps[::-1][:count],
                "invalid_lines": 0,
            }
        ), query

    # clave ausente → null; cualquier otra se descarta
    only_coverage = dict.fromkeys(_gap("x")) | {"coverage": "partial"}
    extra = _gap("q1") | {"text": WIKI_BODY_MARKER, "provider": "x"}
    _write_log(w, "gaps.jsonl", [{"coverage": "partial"}, extra])
    body = coverage()
    assert body["gaps"] == [_gap("q1"), only_coverage]
    assert all(set(item) == set(_gap("x")) for item in body["gaps"])

    # un archivo que no existe cuenta como vacío
    (w.data.logs_dir / "gaps.jsonl").unlink()
    assert coverage() == {"totals": totals, "gaps": [], "invalid_lines": 0}
    (w.data.logs_dir / "traces.jsonl").unlink()
    zero = dict.fromkeys(totals, 0)
    assert coverage() == {"totals": zero, "gaps": [], "invalid_lines": 0}


# --------------------------------------------------------------------------- CA10


@pytest.mark.parametrize("index", [True, False])
def test_30_ca10_wiki_status_metadata_only(tmp_path, index):
    """@30 CA10 estado de la wiki: índice, páginas {id, path} y omitidos; sin títulos ni texto."""
    w = _world(tmp_path, index=index)
    resp = _get(w, "/v1/admin/wiki", _token(w, ADMIN_EMAIL))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "index_present": index,
        "page_count": 2,
        "pages": [
            {"id": "alta", "path": "tramites/alta.md"},
            {"id": "horarios", "path": "horarios.md"},
        ],
        "skipped": [
            {"path": "enlace.md", "reason": "symlink"},
            {"path": "suelta.md", "reason": "no_frontmatter"},
        ],
    }
    assert str(tmp_path) not in resp.text


def test_30_ca10_non_utf8_file_name_never_500(tmp_path):
    """@30 CA10 un nombre de archivo que no es UTF-8 sale con `?`, nunca como 500."""
    w = _world(tmp_path)
    raw = os.fsencode(tmp_path / "wiki") + b"/mal\xff.md"
    with open(raw, "wb") as handle:
        handle.write(b"sin frontmatter\n")
    reader = type(w.data.wiki)(tmp_path / "wiki")
    w.app.state.admin = type(w.data)(logs_dir=w.data.logs_dir, wiki=reader)
    resp = _get(w, "/v1/admin/wiki", _token(w, ADMIN_EMAIL))
    assert resp.status_code == 200, resp.text
    assert "mal?.md" in [item["path"] for item in resp.json()["skipped"]]


# --------------------------------------------------------------------------- CA11


def test_30_ca11_no_wiki_text_in_admin_responses(tmp_path):
    """@30 CA11 ni el texto, ni los títulos, ni el índice, ni claves extra de los logs salen."""
    w = _world(tmp_path)
    # la marca sí está en lo que lee el servidor
    assert WIKI_BODY_MARKER in w.data.wiki.read_index()
    assert all(WIKI_BODY_MARKER in p.title for p in w.data.wiki.list_pages())
    token = _token(w, ADMIN_EMAIL)
    for path in _admin_paths(w.app):
        resp = _get(w, path, token)
        assert resp.status_code == 200, (path, resp.text)
        assert WIKI_BODY_MARKER not in resp.text, path
        assert str(tmp_path) not in resp.text, path


# --------------------------------------------------------------------------- CA12


def test_30_ca12_admin_view_audited(tmp_path):
    """@30 CA12 cada 200 del Admin deja un solo admin_view; un 503 ninguno; AUDIT_EVENTS crece al final."""
    from repos import AUDIT_EVENTS

    assert AUDIT_EVENTS[:8] == (
        "login_ok",
        "login_failed",
        "logout",
        "session_evicted",
        "user_created",
        "login_throttled",
        "access_denied",
        "admin_view",
    )

    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    for path in _admin_paths(w.app):
        for url in (path, f"{path}?x=dato-en-query"):
            before = len(_events(w))
            assert _get(w, url, token).status_code == 200, url
            new = _events(w)[before:]
            assert new == [("admin_view", w.admin.id, path, w.ip_hash)], url

    before = len(_events(w))
    for path in LOG_ROUTES:
        for query in ("limit=0", "limit=abc", "limit=1&limit=2"):
            url = f"{path}?{query}"
            _assert_error(_get(w, url, token), 422, INVALID_LIMIT, url)
    assert _events(w)[before:] == []

    w = _world(tmp_path, with_admin=False)
    token = _token(w, ADMIN_EMAIL)
    before = len(_events(w))
    for path in _admin_paths(w.app):
        assert _get(w, path, token).status_code == 503, path
    assert _events(w)[before:] == []


def test_30_ca12_encoding_failure_leaves_no_admin_view(tmp_path, monkeypatch):
    """@30 CA12 si la respuesta no se puede codificar, no queda un admin_view falso."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    admin_mod = importlib.import_module("admin")
    monkeypatch.setattr(admin_mod, "JSONResponse", _raiser(ValueError("sintetico")))
    for path in _admin_paths(w.app):
        before = len(_events(w))
        with pytest.raises(ValueError, match="sintetico"):
            _get(w, path, token)
        assert _events(w)[before:] == [], path


# --------------------------------------------------------------------------- CA13


def test_30_ca13_admin_unavailable_and_wiring(tmp_path):
    """@30 CA13 firma de create_app, app.state.admin y admin=None: 503 Admin, 403 User, 401 sin sesión."""
    main = importlib.import_module("main")
    params = inspect.signature(main.create_app).parameters
    assert list(params) == ["service", "auth", "admin", "allowed_origins"]
    assert params["admin"].default is None
    assert params["admin"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params["allowed_origins"].kind is inspect.Parameter.KEYWORD_ONLY

    w = _world(tmp_path)
    assert w.data is not None
    assert w.app.state.admin is w.data

    w = _world(tmp_path, with_admin=False)
    assert w.app.state.admin is None
    admin_token, user_token = _token(w, ADMIN_EMAIL), _token(w, USER_EMAIL)
    for path in _admin_paths(w.app):
        for url in _with_bad_limit(path):
            _assert_error(_get(w, url, admin_token), 503, ADMIN_UNAVAILABLE, url)
            _assert_error(_get(w, url, user_token), 403, FORBIDDEN, url)
            _assert_error(_get(w, url), 401, SESSION_REQUIRED, url)


def _deny_access(monkeypatch, logs: Path, bits: int) -> None:
    """os.access niega los permisos `bits` sobre `logs` (sin chmod: CI puede ser root)."""
    original = os.access

    def fake(path, mode, **kw):
        if Path(path) == logs:
            return not mode & bits
        return original(path, mode, **kw)

    monkeypatch.setattr(os, "access", fake)


def _raiser(exc: Exception):
    def boom(*_args, **_kwargs):
        raise exc

    return boom


def test_30_ca13_build_admin_codes_and_never_raises(tmp_path, monkeypatch, caplog):
    """@30 CA13 build_admin: AdminData, o None y un único WARNING con solo el código."""
    bs = importlib.import_module("bootstrap")
    build_admin = bs.build_admin
    admin_mod = importlib.import_module("admin")
    wiki, logs = _make_wiki(tmp_path), _make_logs(tmp_path)
    a_file = tmp_path / "archivo"
    a_file.write_text("x", "utf-8")
    missing = tmp_path / "no-existe"
    base = {"KB_WIKI_DIR": str(wiki), "KB_LOGS_DIR": str(logs)}
    caplog.set_level(logging.DEBUG, logger=BOOT_LOGGER)

    def records():
        return [r for r in caplog.records if r.name == BOOT_LOGGER]

    def check_ok(data):
        assert isinstance(data, admin_mod.AdminData)
        assert data.logs_dir == logs
        assert [p.id for p in data.wiki.list_pages()] == ["alta", "horarios"]
        assert records() == []

    def check_fails(code, variables):
        caplog.clear()
        assert build_admin(variables) is None
        found = records()
        assert [r.getMessage() for r in found] == [f"bootstrap_failed code={code}"]
        assert found[0].levelno == logging.WARNING
        assert found[0].exc_info is None

    check_ok(build_admin(base))
    with monkeypatch.context() as m:  # sin argumento → os.environ
        m.setenv("KB_WIKI_DIR", str(wiki))
        m.setenv("KB_LOGS_DIR", str(logs))
        check_ok(build_admin())
    with monkeypatch.context() as m:  # no exige permiso de escritura
        _deny_access(m, logs, os.W_OK)
        check_ok(build_admin(base))

    check_fails("wiki_unavailable", {**base, "KB_WIKI_DIR": str(missing)})
    check_fails("logs_unavailable", {**base, "KB_LOGS_DIR": str(missing)})
    check_fails("logs_unavailable", {**base, "KB_LOGS_DIR": str(a_file)})
    # orden: la wiki se revisa primero
    check_fails(
        "wiki_unavailable",
        {"KB_WIKI_DIR": str(missing), "KB_LOGS_DIR": str(missing)},
    )
    for bits in (os.R_OK, os.X_OK):
        with monkeypatch.context() as m:
            _deny_access(m, logs, bits)
            check_fails("logs_unavailable", base)

    # excepciones inesperadas: nunca se propagan
    unexpected = RuntimeError(f"{SENTINEL} {tmp_path}")
    for owner, name, code in (
        (bs, "load_settings", "wiki_unavailable"),
        (bs, "WikiReader", "wiki_unavailable"),
        (os, "access", "logs_unavailable"),
    ):
        with monkeypatch.context() as m:
            m.setattr(owner, name, _raiser(unexpected))
            check_fails(code, base)


# --------------------------------------------------------------------------- CA14


def test_30_ca14_manual_documents_admin_routes():
    """@30 CA14 manual local: rutas de Admin, respuestas, errores, audit_events.target y fila @30 en §9."""
    require_local_doc(API_MANUAL)
    manual = API_MANUAL.read_text(encoding="utf-8")
    for needle in (
        *(f"GET {path}" for path in EXPECTED_ADMIN),
        "invalid_lines",
        "totals",
        "index_present",
        "page_count",
        "skipped",
        "forbidden",
        "admin_unavailable",
        "invalid_limit",
        "audit_events.target",
        "access_denied",
        "admin_view",
        "user_created",
    ):
        assert needle in manual, needle

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    spec_col = _cells(rows[0]).index("Spec")
    specs = [_cells(row)[spec_col] for row in rows if TRACES in row]
    assert specs and all("@30" in spec for spec in specs), specs


# --------------------------------------------------------------------------- CA15


def test_30_ca15_record_event_lock_hash_and_errors(caplog):
    """@30 CA15 record_event: una fila con ip_hash y lock tomado; AuthUnavailable o ValueError."""
    import auth as auth_mod
    from repos import AUDIT_EVENTS

    lock = SpyLock()
    rows: list[tuple] = []

    class Audit:
        fail = False

        def record(self, event, *, actor_id, target, ip_hash):
            rows.append((event, actor_id, target, ip_hash, lock.held))
            if self.fail:
                raise RuntimeError(SENTINEL)

    audit = Audit()
    # usuarios y sesiones no se usan: con None, cualquier acceso falla
    auth = auth_mod.Auth(
        None,
        None,
        audit,
        secret=SECRET,
        invalid_credentials_message="texto sintetico",
        lock=lock,
    )
    caplog.set_level(logging.DEBUG)
    actor, target, ip = uuid.uuid4(), "/v1/admin/wiki", "203.0.113.7"
    ip_hash = auth_mod.hash_ip(SECRET, ip)
    assert ip_hash and ip not in ip_hash

    for event in AUDIT_EVENTS:
        rows.clear()
        assert auth.record_event(event, actor_id=actor, target=target, ip=ip) is None
        assert rows == [(event, actor, target, ip_hash, True)]
        assert lock.held is False
    rows.clear()
    auth.record_event(AUDIT_EVENTS[0], actor_id=None, target=None, ip=None)
    assert rows == [(AUDIT_EVENTS[0], None, None, None, True)]
    assert [r for r in caplog.records if r.name == "auth"] == []

    audit.fail = True
    with pytest.raises(auth_mod.AuthUnavailable) as info:
        auth.record_event(AUDIT_EVENTS[0], actor_id=actor, target=target, ip=ip)
    assert str(info.value) == "auth_unavailable"
    assert lock.held is False
    logged = [r.getMessage() for r in caplog.records if r.name == "auth"]
    assert logged == ["auth_failed op=record_event"]
    assert SENTINEL not in caplog.text and ip not in caplog.text

    # evento desconocido: ValueError sin lock, sin repositorio y sin log
    rows.clear()
    caplog.clear()
    entered = lock.entered
    with pytest.raises(ValueError):
        auth.record_event("evento_raro", actor_id=actor, target=target, ip=ip)
    assert lock.entered == entered
    assert rows == []
    assert [r for r in caplog.records if r.name == "auth"] == []


# --------------------------------------------------------------------------- CA16


def test_30_ca16_audit_failure_never_returns_data(tmp_path):
    """@30 CA16 auditoría caída: el User sigue en 403 y el Admin recibe 503 sin datos."""
    w = _world(tmp_path)
    user_token, admin_token = _token(w, USER_EMAIL), _token(w, ADMIN_EMAIL)
    for path in _admin_paths(w.app):
        w.audit.down = False
        assert _get(w, path, admin_token).status_code == 200, path  # control

        w.audit.down = True
        w.audit.calls.clear()
        _assert_error(_get(w, path, user_token), 403, FORBIDDEN, path)
        assert w.audit.calls == [("record", ("access_denied",))]

        w.audit.calls.clear()
        _assert_error(_get(w, path, admin_token), 503, AUTH_UNAVAILABLE, path)
        # @34 CA8 la ruta de auditoría falla antes, al leer los eventos
        audit_route = path == "/v1/admin/audit"
        first = ("list_recent", (50,)) if audit_route else ("record", ("admin_view",))
        assert w.audit.calls == [first], path


# --------------------------------------------------------------------------- CA17


@pytest.mark.parametrize("with_admin", [True, False])
def test_30_ca17_auth_unavailable_by_failing_repo(tmp_path, with_admin):
    """@30 CA17 Auth ausente o repositorio caído: 503 auth_unavailable; sin cookie o sin sesión: 401."""
    w = _world(tmp_path, with_admin=with_admin)
    # con y sin `limit` inválido: los errores de sesión ganan siempre
    paths = [url for path in _admin_paths(w.app) for url in _with_bad_limit(path)]
    token = _token(w, ADMIN_EMAIL)

    # (b) sesiones caídas: basta una cookie con formato válido
    w.sessions.down = True
    for path in paths:
        for cookie in (INVENTED, token):
            _assert_error(_get(w, path, cookie), 503, AUTH_UNAVAILABLE, path)

    # (c) usuarios caídos: 503 solo con una sesión vigente
    w.sessions.down, w.users.down = False, True
    for path in paths:
        _assert_error(_get(w, path, token), 503, AUTH_UNAVAILABLE, path)
        _assert_error(_get(w, path, INVENTED), 401, SESSION_REQUIRED, path)

    # (d) todo caído, sin cookie (o con formato inválido): 401 sin consultar la base
    w.sessions.down = True
    w.sessions.calls.clear()
    w.users.calls.clear()
    for path in paths:
        for cookie in (None, "corta"):
            _assert_error(_get(w, path, cookie), 401, SESSION_REQUIRED, path)
    assert w.sessions.calls == [] and w.users.calls == []

    # (a) sin Auth, con o sin cookie
    sub = tmp_path / "sin-auth"
    sub.mkdir()
    w = _world(sub, with_admin=with_admin, with_auth=False)
    for path in paths:
        for cookie in (None, INVENTED):
            _assert_error(_get(w, path, cookie), 503, AUTH_UNAVAILABLE, path)


# --------------------------------------------------------------------------- CA18


def _empty_body(path: str, name: str) -> dict:
    """Respuesta esperada cuando `name` cuenta como vacío y el otro log tiene una línea."""
    if path == TRACES:
        return {"traces": [], "invalid_lines": 0}
    no_traces = name == "traces.jsonl"
    return {
        "totals": {
            "full": 0,
            "partial": 0,
            "none": 0 if no_traces else 1,
            "error": 0,
        },
        "gaps": [_gap("q-otro")] if no_traces else [],
        "invalid_lines": 0,
    }


def _release_fifo(path: Path) -> None:
    """Abre y cierra el FIFO para escribir: libera a un lector bloqueado."""
    with contextlib.suppress(OSError):
        os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))


def _get_bounded(w, path: str, token: str, fifo: Path):
    """GET en un hilo con tope: si la API se bloquea en el FIFO, falla en vez de colgar."""
    result: list = []

    def call() -> None:
        try:
            result.append(_get(w, path, token))
        except Exception as exc:  # noqa: BLE001 - se informa en el hilo del test
            result.append(exc)

    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    thread.join(timeout=5)
    blocked = thread.is_alive()
    deadline = time.monotonic() + 5
    while thread.is_alive() and time.monotonic() < deadline:
        _release_fifo(fifo)
        thread.join(timeout=0.1)
    assert not blocked, f"{path} quedó bloqueada leyendo un FIFO"
    assert result and not isinstance(result[0], Exception), result
    return result[0]


@pytest.mark.parametrize("kind", ["symlink", "broken_symlink", "directory", "fifo"])
def test_30_ca18_symlink_or_non_regular_is_missing(tmp_path, kind):
    """@30 CA18 symlink, carpeta o FIFO en el lugar de un log: 200 como archivo vacío, sin bloquearse."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    valid = {"traces.jsonl": _trace("q-otro"), "gaps.jsonl": _gap("q-otro")}
    for path, names in LOG_ROUTES.items():
        for name in names:
            for other, line in valid.items():
                _write_log(w, other, [line])
            target = w.data.logs_dir / name
            moved = tmp_path / "destino.jsonl"
            target.rename(moved)  # un destino válido, para el symlink
            if kind == "symlink":
                target.symlink_to(moved)
            elif kind == "broken_symlink":
                target.symlink_to(tmp_path / "no-existe")
            elif kind == "directory":
                target.mkdir()
            else:
                os.mkfifo(target)

            resp = _get_bounded(w, path, token, target)
            assert resp.status_code == 200, (path, name, resp.text)
            assert resp.json() == _empty_body(path, name), (path, name)

            if kind == "directory":
                target.rmdir()
            else:
                target.unlink()


@pytest.mark.parametrize("kind", ["directory", "fifo"])
def test_30_ca18_non_regular_descriptor_is_closed(tmp_path, kind):
    """@30 CA18 descartar una carpeta o un FIFO no deja el descriptor abierto."""
    from logreader import open_log

    target = tmp_path / "traces.jsonl"
    target.mkdir() if kind == "directory" else os.mkfifo(target)
    probe = os.open(tmp_path, os.O_RDONLY)  # el próximo descriptor libre
    os.close(probe)
    assert open_log(target) is None
    with pytest.raises(OSError):
        os.fstat(probe)


def _open_raises(monkeypatch, name: str, exc: OSError) -> None:
    """os.open falla solo para el log `name`."""
    original = os.open

    def fake(path, flags, *args, **kwargs):
        if Path(os.fsdecode(path)).name == name:
            raise exc
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fake)


def _read_raises(monkeypatch, name: str) -> None:
    """os.open entrega un descriptor de solo escritura: abrir funciona, leer da EBADF."""
    original = os.open

    def fake(path, flags, *args, **kwargs):
        if Path(os.fsdecode(path)).name == name:
            flags = (flags & ~os.O_ACCMODE) | os.O_WRONLY
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fake)


def _spy_opens(monkeypatch) -> list[str]:
    """Nombres de los logs abiertos, por os.open, open() o Path.open()."""
    opened: list[str] = []

    def spy(original):
        def wrapped(path, *args, **kwargs):
            if not isinstance(path, int):
                name = Path(os.fsdecode(path)).name
                if name in LOG_ROUTES[COVERAGE]:
                    opened.append(name)
            return original(path, *args, **kwargs)

        return wrapped

    for owner in (os, builtins, io):
        monkeypatch.setattr(owner, "open", spy(owner.open))
    return opened


def test_30_ca18_unreadable_log_503_after_limit(tmp_path, monkeypatch, caplog):
    """@30 CA18 log ilegible: 503 admin_unavailable sin datos ni admin_view; con `limit` inválido, 422 sin abrir."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    logreader = importlib.import_module("logreader")
    caplog.set_level(logging.DEBUG)
    before = len(_events(w))
    denied = PermissionError(errno.EACCES, SENTINEL, str(w.data.logs_dir))
    io_error = OSError(errno.EIO, SENTINEL, str(w.data.logs_dir))

    def check(path, ctx):
        resp = _get(w, path, token)
        _assert_error(resp, 503, ADMIN_UNAVAILABLE, ctx)
        # el 422 se decide antes: gana aunque el log sea ilegible
        _assert_error(_get(w, f"{path}?limit=0", token), 422, INVALID_LIMIT, ctx)

    for path, names in LOG_ROUTES.items():
        for name in names:
            for exc in (denied, io_error):
                with monkeypatch.context() as m:
                    _open_raises(m, name, exc)
                    check(path, (path, name, type(exc).__name__))
            with monkeypatch.context() as m:
                _read_raises(m, name)
                check(path, (path, name, "lectura"))
    assert _events(w)[before:] == []
    assert SENTINEL not in caplog.text and str(tmp_path) not in caplog.text

    # la excepción interna lleva un mensaje fijo, sin la ruta ni la causa
    with monkeypatch.context() as m:
        _open_raises(m, "traces.jsonl", denied)
        with pytest.raises(logreader.LogUnreadable) as info:
            logreader.open_log(w.data.logs_dir / "traces.jsonl")
    assert str(info.value) == "log_unreadable"
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True

    # (c) con `limit` inválido no se abre ningún log
    with monkeypatch.context() as m:
        opened = _spy_opens(m)
        for path, names in LOG_ROUTES.items():
            opened.clear()
            _assert_error(_get(w, f"{path}?limit=abc", token), 422, INVALID_LIMIT, path)
            assert opened == [], path
            assert _get(w, path, token).status_code == 200, path  # control del espía
            assert set(opened) == set(names), path
