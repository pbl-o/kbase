"""Tests de @30: `require_role("admin")`, rutas `/v1/admin/*` y pruebas de escalada.

Plan: docs/plans/specs/beta-2-0/30-roles-admin-escalada.md (primer commit: CA1-CA6,
CA10-CA13, CA15-CA17). Sin red ni base de datos: `Auth` (@24) usa los dobles de
`fake_repos.py`; la wiki y los logs son sintéticos y viven en `tmp_path`. Los tests
recorren las rutas de la app, no una lista fija: una ruta de Admin nueva queda
cubierta sin reescribirlos. Los módulos de la app se importan dentro de cada test
para que la colección no falle antes de que existan.
"""

from __future__ import annotations

import importlib
import inspect
import json
import logging
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_25_auth_routes import (
    ALLOWED,
    ORIGIN,
    PW,
    SECRET,
    SENTINEL,
    TC_IP,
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
# Rutas mínimas que el recorrido debe encontrar (ruta -> name). El segundo commit
# agrega aquí /v1/admin/traces y /v1/admin/retrieval/coverage.
EXPECTED_ADMIN = {"/v1/admin/wiki": "admin.wiki"}
DOC_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
BOOT_LOGGER = "kb.bootstrap"

FORBIDDEN = {"error": "forbidden"}
SESSION_REQUIRED = {"error": "session_required"}
AUTH_UNAVAILABLE = {"error": "auth_unavailable"}
ADMIN_UNAVAILABLE = {"error": "admin_unavailable"}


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
        for url in (path, f"{path}?x=dato-en-query"):
            before = len(_events(w))
            _assert_error(_get(w, url, token), 403, FORBIDDEN, url)
            new = _events(w)[before:]
            assert new == [("access_denied", w.user.id, path, w.ip_hash)], url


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
        _assert_error(_get(w, path, admin_token), 503, ADMIN_UNAVAILABLE, path)
        _assert_error(_get(w, path, user_token), 403, FORBIDDEN, path)
        _assert_error(_get(w, path), 401, SESSION_REQUIRED, path)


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
        assert w.audit.calls == [("record", ("admin_view",))]


# --------------------------------------------------------------------------- CA17


@pytest.mark.parametrize("with_admin", [True, False])
def test_30_ca17_auth_unavailable_by_failing_repo(tmp_path, with_admin):
    """@30 CA17 Auth ausente o repositorio caído: 503 auth_unavailable; sin cookie o sin sesión: 401."""
    w = _world(tmp_path, with_admin=with_admin)
    paths = _admin_paths(w.app)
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
    for path in _admin_paths(w.app):
        for cookie in (None, INVENTED):
            _assert_error(_get(w, path, cookie), 503, AUTH_UNAVAILABLE, path)
