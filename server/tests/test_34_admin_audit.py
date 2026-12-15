"""Tests de @34: `GET /v1/admin/audit`, lectura de eventos de auditoría para el Admin.

Plan: docs/plans/specs/beta-2-0/34-lectura-auditoria-admin.md (CA1-CA11).
Sin red ni base de datos: la app es la de `test_30` (dobles de `fake_repos.py`,
wiki y logs sintéticos en `tmp_path`). Lo que @34 agrega a la app se importa
dentro de cada test para que la colección no falle antes de que exista.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import logging
import uuid
from contextlib import nullcontext
from datetime import timedelta, timezone

import pytest
from conftest import require_local_doc
from fake_repos import InMemoryAuditRepo
from repo_contract import check_audit_recent_contract
from test_21_secrets_stage1 import section
from test_25_auth_routes import API_MANUAL, PW, SECRET, SENTINEL, TC_IP, _cells
from test_30_admin_escalation import (
    ADMIN_EMAIL,
    ADMIN_UNAVAILABLE,
    AUTH_UNAVAILABLE,
    BAD_LIMITS,
    COVERAGE,
    FORBIDDEN,
    INVALID_LIMIT,
    INVENTED,
    SESSION_REQUIRED,
    T0,
    TRACES,
    USER_EMAIL,
    SpyLock,
    _admin_paths,
    _admin_routes,
    _assert_error,
    _dependency_calls,
    _events,
    _get,
    _raiser,
    _token,
    _with_bad_limit,
    _world,
)

from repos import AUDIT_EVENTS

AUDIT = "/v1/admin/audit"
WIKI = "/v1/admin/wiki"
KEYS = {"ts", "event", "access_id", "target"}
TS0 = "2026-01-05T12:00:00.000+00:00"  # T0 con el formato de las trazas
HEX32 = "0123456789abcdef0123456789abcdef"
SOME_UUID = "12345678-1234-4234-8234-123456789abc"
EMAIL_TARGET = "otra@example.test"
IP_TARGET = "203.0.113.7"


# --------------------------------------------------------------------------- dobles


class CannedAudit(InMemoryAuditRepo):
    """`list_recent` entrega filas fijas: sirve para las que `record` no acepta."""

    def __init__(self, rows: list) -> None:
        super().__init__()
        self._rows = rows

    def list_recent(self, limit: int) -> list:
        return self._rows[:limit]


def _row(event: str, *, target=None, actor_id=None, at=T0):
    from repos import AuditEvent

    return AuditEvent(at=at, event=event, actor_id=actor_id, target=target)


def _fresh_audit(w) -> InMemoryAuditRepo:
    """Auditoría vacía con el reloj de la app (los logins previos no quedan)."""
    w.audit._inner = InMemoryAuditRepo(now=w.clock)
    w.audit.calls.clear()
    return w.audit._inner


def _audit(w, token: str, query: str = "") -> list[dict]:
    """Los eventos de un 200; comprueba también las claves exactas."""
    resp = _get(w, AUDIT + query, token)
    assert resp.status_code == 200, (query, resp.text)
    body = resp.json()
    assert set(body) == {"events"}, query
    assert all(set(item) == KEYS for item in body["events"]), query
    return body["events"]


def _pairs(events: list[dict]) -> list[tuple]:
    return [(e["event"], e["target"]) for e in events]


def _auth_logs(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "auth"]


# --------------------------------------------------------------------------- CA1


def test_34_ca1_route_and_capability(tmp_path):
    """@34 CA1 admin.audit es capacidad solo de admin; APIRoute GET con REQUIRE_ADMIN y endpoint no async."""
    perms = importlib.import_module("permissions")
    assert perms.ROLE_CAPABILITIES["admin"] == {
        "chat",
        "me",
        "admin.traces",
        "admin.coverage",
        "admin.wiki",
        "admin.audit",
    }
    assert perms.ROLE_CAPABILITIES["user"] == {"chat", "me"}

    routes = [r for r in _admin_routes(_world(tmp_path).app) if r.path == AUDIT]
    assert len(routes) == 1
    route = routes[0]
    assert route.methods == {"GET"}
    assert route.name == "admin.audit"
    assert perms.REQUIRE_ADMIN in _dependency_calls(route.dependant)
    assert not inspect.iscoroutinefunction(route.endpoint)


# --------------------------------------------------------------------------- CA2


def test_34_ca2_fields_order_and_empty(tmp_path):
    """@34 CA2 últimos N eventos por orden de registro, claves exactas y `ts` en UTC con milisegundos."""
    from auth import derive_access_id

    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    repo = _fresh_audit(w)
    access_id = derive_access_id(SECRET, w.user.id)

    # el tercero tiene una hora anterior: manda el orden de registro, no la hora
    for second, event in ((1, "login_ok"), (3, "logout"), (2, "login_ok")):
        w.clock.t = T0 + timedelta(seconds=second)
        repo.record(event, actor_id=w.user.id)
    w.clock.t = T0
    repo.record("login_failed")
    newest = [
        {"ts": TS0, "event": "login_failed", "access_id": None, "target": None},
        *(
            {
                "ts": f"2026-01-05T12:00:0{second}.000+00:00",
                "event": event,
                "access_id": access_id,
                "target": None,
            }
            for second, event in ((2, "login_ok"), (3, "logout"), (1, "login_ok"))
        ),
    ]
    assert _audit(w, token, "?limit=2") == newest[:2]
    # la consulta anterior dejó un admin_view; hay menos filas que el límite
    assert _audit(w, token, "?limit=200")[1:] == newest

    # otra zona horaria y microsegundos: sale en UTC y con milisegundos
    other_zone = timezone(timedelta(hours=-3))
    at = (T0 + timedelta(microseconds=123456)).astimezone(other_zone)
    w.audit._inner = CannedAudit([_row("login_ok", at=at)])
    assert [e["ts"] for e in _audit(w, token)] == ["2026-01-05T12:00:00.123+00:00"]

    w.audit._inner = CannedAudit([])
    assert _audit(w, token) == []


# --------------------------------------------------------------------------- CA3


def test_34_ca3_limit_rules_before_reading(tmp_path):
    """@34 CA3 `limit` de @30: 50 por defecto, 1 a 200; inválido → 422 sin tocar la auditoría."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    repo = _fresh_audit(w)
    for _ in range(205):
        repo.record("login_failed")

    for query, limit in (
        ("", 50),
        ("?limit=1", 1),
        ("?limit=200", 200),
        ("?limit=3&event=login_ok&access_id=otro&offset=2", 3),  # se ignoran
        ("?event=login_ok&access_id=otro&offset=2", 50),
    ):
        w.audit.calls.clear()
        assert len(_audit(w, token, query)) == limit, query
        assert w.audit.calls == [
            ("list_recent", (limit,)),
            ("record", ("admin_view",)),
        ], query

    w.audit.calls.clear()
    for query in BAD_LIMITS:
        url = f"{AUDIT}?{query}"
        _assert_error(_get(w, url, token), 422, INVALID_LIMIT, url)
    assert w.audit.calls == []


# --------------------------------------------------------------------------- CA4


def test_34_ca4_access_id_never_identifiers(tmp_path):
    """@34 CA4 el actor sale como el access_id de /v1/me, o null; nunca UUID, email ni ip_hash."""
    from auth import derive_access_id

    w = _world(tmp_path)
    admin_token, user_token = _token(w, ADMIN_EMAIL), _token(w, USER_EMAIL)
    mine = {
        name: _get(w, "/v1/me", token).json()["access_id"]
        for name, token in (("admin", admin_token), ("user", user_token))
    }
    assert mine["user"] == derive_access_id(SECRET, w.user.id)
    assert mine["user"] != mine["admin"]

    _fresh_audit(w)
    w.auth.login(USER_EMAIL, PW, previous_token=None, ip=TC_IP)
    w.auth.login(USER_EMAIL, "clave-incorrecta", previous_token=None, ip=TC_IP)
    _assert_error(_get(w, WIKI, user_token), 403, FORBIDDEN)
    assert _get(w, WIKI, admin_token).status_code == 200
    stored = _events(w)
    assert all(row[3] == w.ip_hash for row in stored)  # control: hay qué filtrar

    # una cuenta deshabilitada conserva su access_id
    w.users._inner.disable(w.user.id, T0)
    resp = _get(w, AUDIT, admin_token)
    assert resp.status_code == 200, resp.text
    assert [(e["event"], e["access_id"]) for e in resp.json()["events"]] == [
        ("admin_view", mine["admin"]),
        ("access_denied", mine["user"]),
        ("login_failed", None),
        ("login_ok", mine["user"]),
    ]
    for hidden in (
        *(str(u.id) for u in (w.user, w.admin)),
        *(u.id.hex for u in (w.user, w.admin)),
        USER_EMAIL,
        ADMIN_EMAIL,
        w.ip_hash,
        TC_IP,
        "actor_id",
        "user_id",
        "email",
        "ip_hash",
    ):
        assert hidden not in resp.text, hidden


# --------------------------------------------------------------------------- CA5

NEVER_SHOWN = [
    SOME_UUID,
    EMAIL_TARGET,
    IP_TARGET,
    f"{TRACES}?limit=5",
    "texto libre",
    "",
]
PATH_EVENTS = ("access_denied", "admin_view")
PATHS_OK = [TRACES, COVERAGE, AUDIT, "/v1/admin/con-guion/y_bajo"]
PATHS_BAD = [
    *NEVER_SHOWN,
    HEX32,
    "/v1/admin",
    "/v1/admin/",
    f"{TRACES}/",
    f"{TRACES}\n",
    f" {TRACES}",
    "/v1/admin//traces",
    "/v1/admin/Traces",
    "/v1/admin/-traces",
    f"/v1/admin/{SOME_UUID}",
    f"/v1/admin/{IP_TARGET}",
    f"/v1/admin/{EMAIL_TARGET}",
    "/v1/me",
]
HEX_BAD = [
    *NEVER_SHOWN,
    TRACES,
    HEX32.upper(),
    HEX32[:-1],
    f"{HEX32}0",
    f"{HEX32}\n",
]


def test_34_ca5_target_rules_by_event(tmp_path):
    """@34 CA5 `target` sale solo si calza completo con la regla de su evento; evento desconocido → null."""
    from auth import derive_access_id

    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)

    def shown(event: str, targets: list) -> list[dict]:
        rows = [_row(event, target=t, actor_id=w.user.id) for t in targets]
        w.audit._inner = CannedAudit(rows)
        return _audit(w, token, "?limit=200")

    def check(event: str, good: list, bad: list) -> None:
        for targets, visible in ((good, True), (bad, False)):
            events = shown(event, targets)
            assert [e["event"] for e in events] == [event] * len(targets)
            got = [(t, e["target"]) for t, e in zip(targets, events, strict=True)]
            assert got == [(t, t if visible else None) for t in targets], event

    for event in PATH_EVENTS:
        check(event, PATHS_OK, [*PATHS_BAD, None])
    check("user_created", [HEX32], [*HEX_BAD, None])

    others = [e for e in AUDIT_EVENTS if e not in (*PATH_EVENTS, "user_created")]
    assert others
    for event in others:
        check(event, [], [*PATHS_OK, *PATHS_BAD, *HEX_BAD])

    # evento fuera de AUDIT_EVENTS: sin nombre ni target, con su access_id
    hidden = {
        "ts": TS0,
        "event": None,
        "access_id": derive_access_id(SECRET, w.user.id),
        "target": None,
    }
    for event in ("evento_raro", "", EMAIL_TARGET, "login_ok\n"):
        assert event not in AUDIT_EVENTS
        assert shown(event, [TRACES, HEX32, None]) == [hidden] * 3, event


def test_34_ca5_admin_paths_match_target_rule(tmp_path):
    """@34 CA5 el path de cada /v1/admin/* de la app calza con la regla de access_denied y admin_view."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    paths = _admin_paths(w.app)
    assert AUDIT in paths
    rows = [(event, path) for event in PATH_EVENTS for path in paths]
    w.audit._inner = CannedAudit([_row(e, target=path) for e, path in rows])
    assert _pairs(_audit(w, token, "?limit=200")) == rows


# --------------------------------------------------------------------------- CA6


def test_34_ca6_denied_without_admin(tmp_path):
    """@34 CA6 User → 403 con un solo access_denied; sin sesión o cookie inválida → 401; nunca se lee."""
    w = _world(tmp_path)
    token = _token(w, USER_EMAIL)
    assert AUDIT in _admin_paths(w.app)  # los recorridos de @30 la incluyen

    for url in (AUDIT, f"{AUDIT}?limit=500"):
        _fresh_audit(w)
        _assert_error(_get(w, url, token), 403, FORBIDDEN, url)
        assert w.audit.calls == [("record", ("access_denied",))], url
        stored = _events(w)
        assert stored == [("access_denied", w.user.id, AUDIT, w.ip_hash)], url

        w.audit.calls.clear()
        for cookie in (None, "corta", INVENTED):
            _assert_error(_get(w, url, cookie), 401, SESSION_REQUIRED, (url, cookie))
        assert w.audit.calls == [], url


# --------------------------------------------------------------------------- CA7


def test_34_ca7_own_view_appears_next_time(tmp_path):
    """@34 CA7 (a) la consulta deja un solo admin_view, que no está en su respuesta y encabeza la siguiente."""
    from auth import derive_access_id

    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    _fresh_audit(w).record("login_failed")

    first = _audit(w, token)
    assert _pairs(first) == [("login_failed", None)]
    assert _events(w)[1:] == [("admin_view", w.admin.id, AUDIT, w.ip_hash)]

    own = {
        "ts": TS0,
        "event": "admin_view",
        "access_id": derive_access_id(SECRET, w.admin.id),
        "target": AUDIT,
    }
    assert _audit(w, token) == [own, *first]


def test_34_ca7_admin_views_listed_with_other_events(tmp_path):
    """@34 CA7 (b) los admin_view salen intercalados con los demás, en orden inverso al de registro."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    repo = _fresh_audit(w)
    recorded = [
        ("login_ok", None),
        ("admin_view", TRACES),
        ("access_denied", WIKI),
        ("admin_view", COVERAGE),
        ("login_ok", None),
        ("admin_view", WIKI),
        ("access_denied", AUDIT),
        ("admin_view", AUDIT),
    ]
    for event, target in recorded:
        actor = w.admin if event == "admin_view" else w.user
        repo.record(event, actor_id=actor.id, target=target)
    assert _pairs(_audit(w, token)) == recorded[::-1]


def test_34_ca7_limit_200_recovers_hidden_access_denied(tmp_path):
    """@34 CA7 (c) 50 admin_view tapan un access_denied en la lista por defecto; limit=200 lo recupera."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    repo = _fresh_audit(w)
    repo.record("access_denied", actor_id=w.user.id, target=WIKI)
    for _ in range(50):
        repo.record("admin_view", actor_id=w.admin.id, target=TRACES)

    assert _pairs(_audit(w, token)) == [("admin_view", TRACES)] * 50
    assert _pairs(_audit(w, token, "?limit=200")) == [
        ("admin_view", AUDIT),  # el de la consulta anterior
        *[("admin_view", TRACES)] * 50,
        ("access_denied", WIKI),
    ]


# --------------------------------------------------------------------------- CA8


def test_34_ca8_failures_never_return_events(tmp_path, monkeypatch, caplog):
    """@34 CA8 lectura o registro caídos: 503 sin eventos; 422 y admin_unavailable ganan sin leer."""
    w = _world(tmp_path)
    token = _token(w, ADMIN_EMAIL)
    _fresh_audit(w).record("login_ok", actor_id=w.user.id)
    caplog.set_level(logging.DEBUG)

    # (a) falla la lectura: no se intenta registrar
    w.audit.down = True
    _assert_error(_get(w, AUDIT, token), 503, AUTH_UNAVAILABLE)
    assert w.audit.calls == [("list_recent", (50,))]
    assert _auth_logs(caplog) == ["auth_failed op=recent_events"]

    # (c) con `limit` inválido y la auditoría caída: 422
    w.audit.calls.clear()
    _assert_error(_get(w, f"{AUDIT}?limit=0", token), 422, INVALID_LIMIT)
    assert w.audit.calls == []

    # (b) la lectura funciona y falla el registro
    w.audit.down = False
    with monkeypatch.context() as m:
        m.setattr(w.audit._inner, "record", _raiser(RuntimeError(SENTINEL)))
        _assert_error(_get(w, AUDIT, token), 503, AUTH_UNAVAILABLE)
    assert w.audit.calls == [("list_recent", (50,)), ("record", ("admin_view",))]
    assert _auth_logs(caplog)[1:] == ["auth_failed op=record_event"]

    # (d) sin AdminData: no se lee, tampoco con `limit` inválido
    w = _world(tmp_path, with_admin=False)
    token = _token(w, ADMIN_EMAIL)
    w.audit.calls.clear()
    for url in _with_bad_limit(AUDIT):
        _assert_error(_get(w, url, token), 503, ADMIN_UNAVAILABLE, url)
    assert w.audit.calls == []

    assert SENTINEL not in caplog.text


# --------------------------------------------------------------------------- CA9


def test_34_ca9_in_memory_recent_contract():
    """@34 CA9 InMemoryAuditRepo.list_recent cumple el contrato compartido con Postgres."""
    check_audit_recent_contract(
        lambda: (InMemoryAuditRepo(now=lambda: T0), uuid.uuid4(), nullcontext)
    )


# --------------------------------------------------------------------------- CA10


def test_34_ca10_recent_events_lock_and_errors(caplog):
    """@34 CA10 recent_events: lee con el lock tomado, entrega AuditEntry sin UUID; falla → AuthUnavailable."""
    import auth as auth_mod

    lock = SpyLock()
    actor = uuid.UUID(SOME_UUID)
    rows = [
        _row("admin_view", target=TRACES, actor_id=actor),
        _row("login_failed"),
    ]
    calls: list[tuple] = []

    class Audit:
        fail = False

        def list_recent(self, limit, /):
            calls.append((limit, lock.held))
            if self.fail:
                raise RuntimeError(SENTINEL)
            return rows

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

    entries = auth.recent_events(7)
    assert calls == [(7, True)]
    assert (lock.entered, lock.held) == (1, False)
    access_id = auth_mod.derive_access_id(SECRET, actor)
    assert entries == [
        auth_mod.AuditEntry(
            at=T0, event="admin_view", access_id=access_id, target=TRACES
        ),
        auth_mod.AuditEntry(at=T0, event="login_failed", access_id=None, target=None),
    ]
    fields = [f.name for f in dataclasses.fields(auth_mod.AuditEntry)]
    assert fields == ["at", "event", "access_id", "target"]
    assert SOME_UUID not in repr(entries) and actor.hex not in repr(entries)
    assert _auth_logs(caplog) == []

    audit.fail = True
    with pytest.raises(auth_mod.AuthUnavailable) as info:
        auth.recent_events(7)
    assert str(info.value) == "auth_unavailable"
    assert info.value.__cause__ is None
    assert lock.held is False
    assert _auth_logs(caplog) == ["auth_failed op=recent_events"]
    assert SENTINEL not in caplog.text


# --------------------------------------------------------------------------- CA11


def test_34_ca11_manual_documents_audit_route():
    """@34 CA11 manual local: cadenas exactas de la ruta y una sola fila @34 en §9, sin la fila `idea`."""
    require_local_doc(API_MANUAL)
    manual = API_MANUAL.read_text(encoding="utf-8")
    for needle in (
        f"GET {AUDIT}?limit=N",
        "ts, event, access_id, target",
        (
            "En la auditoría, `access_id` es `null` si el evento no tiene sesión "
            "(`login_failed`, `login_throttled`, `user_created`) "
            "o si la cuenta fue borrada."
        ),
    ):
        assert needle in manual, needle

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    spec_col = _cells(rows[0]).index("Spec")
    audit_rows = [row for row in rows if f"GET {AUDIT}" in row]
    assert len(audit_rows) == 1, audit_rows
    assert _cells(audit_rows[0])[spec_col] == "@34"
    assert TRACES not in audit_rows[0]
    assert [row for row in rows if "plan por crear" in row] == []
