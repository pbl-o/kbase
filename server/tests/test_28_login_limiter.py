"""Tests de @28: límite de intentos de login por cuenta y por IP; IP real tras proxies.

Plan: docs/plans/specs/beta-2-0/28-limite-intentos-login.md.
Sin red ni base de datos: `Auth` (@24) se arma con los dobles en memoria de
`fake_repos.py` y un `LoginLimiter` con reloj inyectado. Emails, contraseñas,
secretos e IP son sintéticos (IP de documentación y loopback). Los módulos de la
app se importan dentro de cada test para que la colección no falle antes de que
exista `server/ratelimit.py`.
"""

from __future__ import annotations

import importlib
import ipaddress
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from conftest import require_local_doc
from test_17_chat_screen import _YAML_SUBSET_LINE
from test_21_secrets_stage1 import section
from test_24_auth_domain import DB_URL_VALUE, GOOD_SECRET, _catalog, _spy_connect
from test_25_auth_routes import AuthSpy, CountingRepo, Failing, _set_cookies

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
MESSAGES_YAML = SERVER / "messages" / "es-CL.yaml"
ENV_EXAMPLE = ROOT / ".env.example"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"
LIMITER_MANUAL = ROOT / "docs" / "manuals" / "login-limiter.md"
RISKS = ROOT / "docs" / "RISKS.md"

SECRET = "secreto-sintetico-de-prueba-0123456789abcdef"
EMAIL = "ana@example.test"
OTHER_EMAIL = "beto@example.test"
GHOST_EMAIL = "nadie@example.test"
PW = "Contrasena-sintetica-1"
BAD_PW = "otra-clave-sintetica"
ORIGIN = "http://localhost:3000"
ALLOWED = frozenset({ORIGIN})
MSG_401 = "texto sintetico 401"
MSG_429 = "texto sintetico 429"
TC_IP = "testclient"
CLIENT_IP = "198.51.100.1"
T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
TOO_MANY_TEXT = "Hubo demasiados intentos. Espera unos minutos y vuelve a intentarlo."


# --------------------------------------------------------------------------- dobles


class Clock:
    """Reloj inyectable: devuelve `t`, que el test mueve a mano."""

    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t = self.t + timedelta(**kw)


class RaisingAudit:
    """Repositorio de auditoría caído: `record` siempre levanta."""

    def record(self, *args, **kwargs) -> None:
        raise RuntimeError("audit caido (sintetico)")

    def read_events(self) -> list:
        return []


def _world(
    *,
    clock: Clock | None = None,
    client: tuple[str, int] = (TC_IP, 50000),
    users=None,
    audit=None,
    limiter=True,
    spy: bool = False,
):
    """App con `Auth` + `LoginLimiter` sobre dobles, un User activo y un TestClient."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo
    from fastapi.testclient import TestClient

    import auth as auth_mod
    from ratelimit import LoginLimiter

    main = importlib.import_module("main")
    clock = clock or Clock(T0)
    raw_users = InMemoryUserRepo(now=clock)
    user = raw_users.create(EMAIL, auth_mod.hash_password(PW), ["user"])
    counting = CountingRepo(raw_users)
    raw_audit = audit if audit is not None else InMemoryAuditRepo()
    lim = LoginLimiter(now=clock) if limiter is True else limiter
    kwargs = {}
    if lim is not None:
        kwargs = {"limiter": lim, "too_many_attempts_message": MSG_429}
    real = auth_mod.Auth(
        users if users is not None else counting,
        InMemorySessionRepo(),
        raw_audit,
        secret=SECRET,
        invalid_credentials_message=MSG_401,
        now=clock,
        **kwargs,
    )
    wrapped = AuthSpy(real) if spy else real
    app = main.create_app(None, wrapped, allowed_origins=ALLOWED)
    return SimpleNamespace(
        mod=auth_mod,
        app=app,
        client=TestClient(app, client=client),
        auth=wrapped,
        real=real,
        limiter=lim,
        user=user,
        raw_users=raw_users,
        users=counting,
        audit=raw_audit,
        clock=clock,
    )


def _post(w, url, *, origin=ORIGIN, xff=None, token=None, **kw):
    w.client.cookies.clear()
    headers = dict(kw.pop("headers", {}) or {})
    if origin is not None:
        headers["Origin"] = origin
    if xff is not None:
        headers["X-Forwarded-For"] = xff
    if token is not None:
        headers["Cookie"] = f"kb_session={token}"
    return w.client.request("POST", url, headers=headers, **kw)


def _login(w, email, password, **kw):
    return _post(w, "/v1/auth/login", json={"email": email, "password": password}, **kw)


def _assert_429(resp) -> int:
    assert resp.status_code == 429, resp.text
    assert resp.json() == {"error": "too_many_attempts", "message": MSG_429}
    raw = resp.headers.get("retry-after")
    assert raw is not None and re.fullmatch(r"\d+", raw), raw
    assert int(raw) >= 1
    assert _set_cookies(resp) == []
    return int(raw)


def _header_names(resp) -> frozenset[str]:
    return frozenset(k.lower() for k in resp.headers)


# --------------------------------------------------------------------------- CA1


TRUSTED_SPEC = "127.0.0.1,::1,10.0.0.0/8"


@pytest.mark.parametrize(
    ("peer", "xff", "expected"),
    [
        pytest.param(
            "203.0.113.7", "198.51.100.1", "203.0.113.7", id="a-untrusted-peer"
        ),
        pytest.param("127.0.0.1", "198.51.100.1, 10.0.0.5", "198.51.100.1", id="b"),
        pytest.param("127.0.0.1", "192.0.2.9, 198.51.100.1", "198.51.100.1", id="c"),
        pytest.param("127.0.0.1", None, "127.0.0.1", id="d-none"),
        pytest.param("127.0.0.1", "", "127.0.0.1", id="d-empty"),
        pytest.param("127.0.0.1", "   ", "127.0.0.1", id="d-blank"),
        pytest.param(
            "127.0.0.1", "10.0.0.5, 127.0.0.1", "127.0.0.1", id="d-all-trusted"
        ),
        pytest.param("127.0.0.1", "x", "127.0.0.1", id="d-not-ip"),
        pytest.param("127.0.0.1", "198.51.100.1:80", "127.0.0.1", id="d-port"),
        pytest.param("127.0.0.1", "[2001:db8::1]", "127.0.0.1", id="d-brackets"),
        pytest.param(
            "127.0.0.1", "[2001:db8::1]:443", "127.0.0.1", id="d-brackets-port"
        ),
        pytest.param(
            "127.0.0.1", "198.51.100.1, , 10.0.0.5", "127.0.0.1", id="d-empty-entry"
        ),
        pytest.param("127.0.0.1", "fe80::1%eth0", "127.0.0.1", id="d-zone"),
        pytest.param(None, "198.51.100.1", None, id="e-no-peer"),
        pytest.param(None, None, None, id="e-no-peer-no-xff"),
        pytest.param("testclient", None, "testclient", id="f-testclient"),
        pytest.param("testclient", "198.51.100.1", "testclient", id="f-testclient-xff"),
        pytest.param("fe80::1%eth0", "198.51.100.1", "fe80::1%eth0", id="f-zone-peer"),
        pytest.param("0:0:0:0:0:0:0:1", None, "::1", id="g-canonical"),
        pytest.param(
            "::ffff:127.0.0.1", "198.51.100.1", "198.51.100.1", id="h-mapped-peer"
        ),
        pytest.param(
            "::ffff:203.0.113.7", None, "203.0.113.7", id="h-mapped-untrusted"
        ),
        pytest.param(
            "127.0.0.1", "::ffff:198.51.100.1", "198.51.100.1", id="h-mapped-xff"
        ),
        pytest.param(
            "127.0.0.1", "  198.51.100.1 ,10.0.0.5 ", "198.51.100.1", id="i-spaces"
        ),
        pytest.param(
            "127.0.0.1", "x, 198.51.100.1", "198.51.100.1", id="j-left-garbage"
        ),
    ],
)
def test_28_ca1_resolve_client_ip_rightmost_untrusted(peer, xff, expected):
    """@28 CA1 IP real = la de más a la derecha no confiable; formas de IP de D9."""
    from ratelimit import parse_trusted_proxies, resolve_client_ip

    trusted = parse_trusted_proxies(TRUSTED_SPEC)
    assert resolve_client_ip(peer, xff, trusted) == expected


# --------------------------------------------------------------------------- CA2


@pytest.mark.parametrize(
    "bad",
    [
        "abc",
        "10.0.0.0/33",
        "127.0.0.1,,",
        ",",
        "10.0.0.1/8",
        "[::1]",
        "::ffff:127.0.0.1",
        "fe80::1%eth0",
    ],
)
def test_28_ca2_parse_trusted_proxies_rejects(bad):
    """@28 CA2 entrada inválida → ValueError cuyo mensaje no contiene el valor."""
    from ratelimit import parse_trusted_proxies

    with pytest.raises(ValueError) as info:
        parse_trusted_proxies(bad)
    if any(ch.isalnum() for ch in bad):  # "," aparece en cualquier texto: no se revisa
        assert bad not in str(info.value)


def test_28_ca2_parse_trusted_proxies():
    """@28 CA2 sin valor → loopback por defecto; lista con espacios → esas redes."""
    from ratelimit import DEFAULT_TRUSTED_PROXIES, parse_trusted_proxies

    assert DEFAULT_TRUSTED_PROXIES == "127.0.0.1,::1"
    default = {ipaddress.ip_network("127.0.0.1/32"), ipaddress.ip_network("::1/128")}
    for value in (None, "", "   "):
        got = parse_trusted_proxies(value)
        assert isinstance(got, tuple), value
        assert len(got) == 2 and set(got) == default, (value, got)

    got = parse_trusted_proxies("127.0.0.1, 172.16.0.0/12")
    assert isinstance(got, tuple)
    assert len(got) == 2
    assert set(got) == {
        ipaddress.ip_network("127.0.0.1/32"),
        ipaddress.ip_network("172.16.0.0/12"),
    }


# --------------------------------------------------------------------------- CA3


def test_28_ca3_account_threshold_window_and_block():
    """@28 CA3 5 fallos por cuenta → bloqueo de 900 s; bordes exactos de bloqueo y ventana."""
    from ratelimit import (
        ACCOUNT_MAX_FAILURES,
        BLOCK_DURATION,
        FAILURE_WINDOW,
        LoginLimiter,
    )

    assert ACCOUNT_MAX_FAILURES == 5
    assert FAILURE_WINDOW == timedelta(minutes=15)
    assert BLOCK_DURATION == timedelta(minutes=15)

    clock = Clock(T0)
    lim = LoginLimiter(now=clock)
    for _ in range(4):
        assert lim.record_failure("acct-a", None) is False
        assert lim.check("acct-a", None) is None
    assert lim.record_failure("acct-a", None) is True  # el 5.º inicia el bloqueo
    retry = lim.check("acct-a", None)
    assert isinstance(retry, int) and not isinstance(retry, bool)
    assert 1 <= retry <= 900
    assert lim.record_failure("acct-a", None) is False  # ya bloqueada: no lo inicia

    # borde exacto del bloqueo iniciado en t = T0
    clock.t = T0 + timedelta(seconds=899)
    assert lim.check("acct-a", None) == 1
    clock.t = T0 + timedelta(seconds=900)
    assert lim.check("acct-a", None) is None
    # el contador parte de cero: 4 fallos no bloquean, el 5.º sí
    for _ in range(4):
        assert lim.record_failure("acct-a", None) is False
    assert lim.check("acct-a", None) is None
    assert lim.record_failure("acct-a", None) is True

    # ventana fija: abierta en t0 por el 1.er fallo; en t0 + 900 s abre una nueva
    clock2 = Clock(T0)
    lim2 = LoginLimiter(now=clock2)
    for s in (0, 10, 20, 30):
        clock2.t = T0 + timedelta(seconds=s)
        assert lim2.record_failure("acct-b", None) is False
    clock2.t = T0 + timedelta(seconds=900)
    assert lim2.record_failure("acct-b", None) is False  # 1.º de la ventana nueva
    assert lim2.check("acct-b", None) is None  # 5 fallos en total, no bloquea
    for _ in range(3):
        assert lim2.record_failure("acct-b", None) is False
    assert lim2.check("acct-b", None) is None
    assert lim2.record_failure("acct-b", None) is True  # 5.º de la ventana nueva


# --------------------------------------------------------------------------- CA4


def test_28_ca4_ip_threshold_across_accounts():
    """@28 CA4 20 fallos desde una IP en cuentas distintas bloquean la IP; ip=None solo cuenta."""
    from ratelimit import IP_MAX_FAILURES, LoginLimiter

    assert IP_MAX_FAILURES == 20
    clock = Clock(T0)
    lim = LoginLimiter(now=clock)
    for i in range(19):
        clock.t = T0 + timedelta(seconds=i)
        assert lim.record_failure(f"acct-{i:02d}", "ip-A") is False
        assert lim.check("acct-nueva", "ip-A") is None
    clock.t = T0 + timedelta(seconds=19)
    assert lim.record_failure("acct-19", "ip-A") is True

    for account in ("acct-00", "acct-19", "acct-nueva"):
        retry = lim.check(account, "ip-A")
        assert isinstance(retry, int) and 1 <= retry <= 900, account
    assert lim.check("acct-00", "ip-B") is None
    assert lim.check("acct-00", None) is None

    # con ip=None solo se aplica el límite por cuenta: no se crea clave de IP
    lim2 = LoginLimiter(now=Clock(T0))
    for i in range(25):
        assert lim2.record_failure(f"otra-{i:02d}", None) is False
    assert all(kind == "acct" for kind, _ in lim2.keys_snapshot())
    for _ in range(4):
        lim2.record_failure("sola", None)
    assert lim2.check("sola", None) is None
    assert lim2.record_failure("sola", None) is True
    assert lim2.check("sola", None) is not None


# --------------------------------------------------------------------------- CA5


def test_28_ca5_success_resets_account_only():
    """@28 CA5 record_success reinicia solo la cuenta; la IP conserva sus 3 fallos."""
    from ratelimit import LoginLimiter

    lim = LoginLimiter(now=Clock(T0))
    for _ in range(3):
        assert lim.record_failure("acct-a", "ip-A") is False
    lim.record_success("acct-a")

    # la cuenta necesita otros 5 fallos (sin tocar la IP)
    for _ in range(4):
        assert lim.record_failure("acct-a", None) is False
    assert lim.check("acct-a", None) is None
    assert lim.record_failure("acct-a", None) is True

    # la IP seguía en 3: 16 más (19) no bloquean, el 17.º (20) sí
    for i in range(16):
        assert lim.record_failure(f"x-{i:02d}", "ip-A") is False
    assert lim.check("fresca", "ip-A") is None
    assert lim.record_failure("x-16", "ip-A") is True
    assert lim.check("fresca", "ip-A") is not None


# --------------------------------------------------------------------------- CA6


def test_28_ca6_login_429_without_verify_or_repo(monkeypatch):
    """@28 CA6 bloqueado → 429 idéntico (cuenta/IP, email existe o no), sin argon2 ni UserRepo."""
    import auth as auth_module

    original = auth_module.verify_password
    verify_calls: list[int] = []

    def spy_verify(*args, **kwargs):
        verify_calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(auth_module, "verify_password", spy_verify)

    # bloqueo por cuenta: email existente (5 claves malas) y email inexistente (5 intentos)
    w = _world()
    for _ in range(5):
        assert _login(w, EMAIL, BAD_PW).status_code == 401
        assert _login(w, GHOST_EMAIL, PW).status_code == 401
    verify_calls.clear()
    w.users.calls.clear()
    r_existing = _login(w, EMAIL, PW)  # contraseña correcta, igual 429
    r_ghost = _login(w, GHOST_EMAIL, PW)
    _assert_429(r_existing)
    _assert_429(r_ghost)
    assert verify_calls == []
    assert "get_by_email" not in w.users.calls

    # bloqueo por IP: 20 cuentas distintas fallan desde la misma IP
    w2 = _world()
    for i in range(20):
        assert _login(w2, f"u{i:02d}@example.test", PW).status_code == 401
    verify_calls.clear()
    w2.users.calls.clear()
    r_ip = _login(w2, EMAIL, PW)
    _assert_429(r_ip)
    assert verify_calls == []
    assert "get_by_email" not in w2.users.calls

    # cuerpo y nombres de encabezado idénticos (solo puede variar el valor de Retry-After)
    assert r_existing.content == r_ghost.content == r_ip.content
    assert _header_names(r_existing) == _header_names(r_ghost) == _header_names(r_ip)

    # orden 503 → 403 → 422 → 429 → 401/200 con la IP bloqueada
    bad_body = _post(
        w2,
        "/v1/auth/login",
        content=b"no-json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_body.status_code == 422 and bad_body.json() == {"error": "invalid_login"}
    missing = _post(w2, "/v1/auth/login", json={"email": EMAIL})
    assert missing.status_code == 422 and missing.json() == {"error": "invalid_login"}
    foreign = _login(w2, EMAIL, PW, origin="https://otro.test")
    assert foreign.status_code == 403 and foreign.json() == {"error": "csrf_rejected"}
    assert verify_calls == []


# --------------------------------------------------------------------------- CA7


@pytest.mark.parametrize("case", ["ghost", "wrong_password", "disabled"])
def test_28_ca7_only_invalid_credentials_count(case):
    """@28 CA7 cada 401 cuenta en cuenta e IP; el 6.º intento da el mismo 429 en los tres casos."""
    from auth import account_key, hash_ip

    w = _world()
    if case == "ghost":
        email, password = GHOST_EMAIL, PW
    elif case == "wrong_password":
        email, password = EMAIL, BAD_PW
    else:
        other = w.raw_users.create(OTHER_EMAIL, w.mod.hash_password(PW), ["user"])
        w.raw_users.disable(other.id, T0)
        email, password = OTHER_EMAIL, PW

    resp = _login(w, email, password)
    assert resp.status_code == 401 and resp.json()["error"] == "invalid_credentials"
    assert w.limiter.keys_snapshot() == {
        ("acct", account_key(SECRET, email)),
        ("ip", hash_ip(SECRET, TC_IP)),
    }
    for _ in range(4):
        assert _login(w, email, password).status_code == 401
    sixth = _login(w, email, PW)
    _assert_429(sixth)
    assert sixth.json() == {"error": "too_many_attempts", "message": MSG_429}


def test_28_ca7_non_credential_errors_do_not_count():
    """@28 CA7 (b) 403, 422 y 503 por get_by_email no registran fallo."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo

    import auth as auth_mod
    from ratelimit import LoginLimiter

    w = _world()
    before = w.limiter.tracked_keys()
    assert before == 0
    assert _login(w, EMAIL, BAD_PW, origin="https://otro.test").status_code == 403
    assert _post(w, "/v1/auth/login", json={"email": EMAIL}).status_code == 422
    assert (
        _post(w, "/v1/auth/login", json={"email": "", "password": PW}).status_code
        == 422
    )
    assert w.limiter.tracked_keys() == before

    # get_by_email falla → 503 sin registrar fallo
    clock = Clock(T0)
    lim = LoginLimiter(now=clock)
    real = auth_mod.Auth(
        Failing(),
        InMemorySessionRepo(),
        InMemoryAuditRepo(),
        secret=SECRET,
        invalid_credentials_message=MSG_401,
        now=clock,
        limiter=lim,
        too_many_attempts_message=MSG_429,
    )
    main = importlib.import_module("main")
    from fastapi.testclient import TestClient

    client = TestClient(main.create_app(None, real, allowed_origins=ALLOWED))
    for _ in range(6):
        resp = client.post(
            "/v1/auth/login",
            json={"email": EMAIL, "password": PW},
            headers={"Origin": ORIGIN},
        )
        assert resp.status_code == 503 and resp.json() == {"error": "auth_unavailable"}
    assert lim.tracked_keys() == 0


def test_28_ca7_failed_audit_write_still_counts():
    """@28 CA7 (c) D8 si falla la escritura de login_failed → 503 y el fallo igual cuenta."""
    w = _world(audit=RaisingAudit())
    for _ in range(5):
        resp = _login(w, EMAIL, BAD_PW)
        assert resp.status_code == 503 and resp.json() == {"error": "auth_unavailable"}
    assert w.limiter.tracked_keys() == 2
    _assert_429(_login(w, EMAIL, PW))


# --------------------------------------------------------------------------- CA8


def test_28_ca8_ip_hash_real_client_and_throttled_once(caplog):
    """@28 CA8 ip_hash del cliente real tras proxy de confianza; una sola fila login_throttled."""
    from auth import account_key, hash_ip
    from repos import AUDIT_EVENTS

    caplog.set_level(logging.DEBUG)
    assert "login_throttled" in AUDIT_EVENTS
    expected = hash_ip(SECRET, CLIENT_IP)
    assert expected != hash_ip(SECRET, "127.0.0.1")

    w = _world(client=("127.0.0.1", 50000))

    # login_failed: ip_hash del cliente y claves del limitador sin datos crudos
    assert _login(w, EMAIL, BAD_PW, xff=CLIENT_IP).status_code == 401
    assert w.audit.read_events()[-1] == ("login_failed", None, None, expected)
    assert w.limiter.keys_snapshot() == {
        ("acct", account_key(SECRET, EMAIL)),
        ("ip", expected),
    }

    # login_ok + logout con el mismo ip_hash
    ok = _login(w, EMAIL, PW, xff=CLIENT_IP)
    assert ok.status_code == 200, ok.text
    token = _set_cookies(ok)[0][0]
    assert w.audit.read_events()[-1] == ("login_ok", w.user.id, None, expected)
    out = _post(w, "/v1/auth/logout", xff=CLIENT_IP, token=token)
    assert out.status_code == 204, out.text
    last = w.audit.read_events()[-1]
    assert last[0] == "logout" and last[3] == expected

    # un fallo que inicia el bloqueo: login_failed seguido de UNA fila login_throttled
    for _ in range(4):
        assert _login(w, OTHER_EMAIL, BAD_PW, xff=CLIENT_IP).status_code == 401
    n_before = len(w.audit.read_events())
    assert _login(w, OTHER_EMAIL, BAD_PW, xff=CLIENT_IP).status_code == 401
    events = w.audit.read_events()
    assert events[n_before:] == [
        ("login_failed", None, None, expected),
        ("login_throttled", None, None, expected),
    ]
    for _ in range(3):
        _assert_429(_login(w, OTHER_EMAIL, PW, xff=CLIENT_IP))
    assert w.audit.read_events() == events
    assert [e[0] for e in events].count("login_throttled") == 1

    # nada en claro en auditoría, logs ni claves del limitador
    raw_values = (EMAIL, OTHER_EMAIL, CLIENT_IP, "127.0.0.1", PW, BAD_PW)
    dumped = [repr(e) for e in w.audit.read_events()]
    dumped += [repr(k) for k in w.limiter.keys_snapshot()]
    for value in raw_values:
        assert all(value not in d for d in dumped), value
        assert value not in caplog.text, value


def test_28_ca8_untrusted_peer_ignores_forwarded_for():
    """@28 CA8 par no confiable: X-Forwarded-For se ignora y el ip_hash es el del par."""
    from auth import hash_ip

    w = _world(client=("203.0.113.7", 50000))
    assert _login(w, EMAIL, BAD_PW, xff=CLIENT_IP).status_code == 401
    assert w.audit.read_events()[-1][3] == hash_ip(SECRET, "203.0.113.7")


def test_28_ca8_default_testclient_peer_unchanged():
    """@28 CA8 con el par por defecto "testclient", Auth.login recibe ip == "testclient"."""
    w = _world(spy=True)
    assert _login(w, EMAIL, PW, xff=CLIENT_IP).status_code == 200
    assert _login(w, EMAIL, BAD_PW).status_code == 401
    logins = w.auth.named("login")
    assert [c.kwargs.get("ip") for c in logins] == [TC_IP, TC_IP]


# --------------------------------------------------------------------------- CA9


def test_28_ca9_limiter_memory_bounded():
    """@28 CA9 tope conjunto de claves con descarte LRU estable; vencidas primero; bloqueadas al final."""
    from ratelimit import MAX_TRACKED_KEYS, LoginLimiter

    assert MAX_TRACKED_KEYS == 10_000

    # (a) 250 claves en el mismo instante con max_keys=100 → quedan las 100 últimas
    lim = LoginLimiter(now=Clock(T0), max_keys=100)
    for i in range(250):
        lim.record_failure(f"a{i:03d}", None)
        assert lim.tracked_keys() <= 100, i
    assert lim.keys_snapshot() == {("acct", f"a{i:03d}") for i in range(150, 250)}
    snap = lim.keys_snapshot()
    assert isinstance(snap, frozenset)

    # (b) con todo vencido, una clave nueva deja una sola
    clock = Clock(T0)
    lim_b = LoginLimiter(now=clock, max_keys=100)
    for i in range(100):
        lim_b.record_failure(f"b{i:03d}", None)
    assert lim_b.tracked_keys() == 100
    clock.advance(minutes=16)
    lim_b.record_failure("nueva", None)
    assert lim_b.tracked_keys() == 1
    assert lim_b.keys_snapshot() == {("acct", "nueva")}

    # (c) una clave bloqueada (la más antigua) sobrevive a 250 claves nuevas
    lim_c = LoginLimiter(now=Clock(T0), max_keys=100)
    for _ in range(5):
        lim_c.record_failure("k", None)
    assert lim_c.check("k", None) is not None
    for i in range(250):
        lim_c.record_failure(f"c{i:03d}", None)
        assert lim_c.tracked_keys() <= 100
    assert ("acct", "k") in lim_c.keys_snapshot()
    assert lim_c.check("k", None) is not None

    # (d) todas bloqueadas: se descarta la bloqueada más antigua (LRU estable)
    lim_d = LoginLimiter(now=Clock(T0), max_keys=2, account_max=1)
    for key in ("a", "b", "c"):
        lim_d.record_failure(key, None)
    assert lim_d.tracked_keys() == 2
    assert lim_d.keys_snapshot() == {("acct", "b"), ("acct", "c")}

    # cuenta + IP: dos claves que cuentan para el mismo tope
    lim_e = LoginLimiter(now=Clock(T0), max_keys=100)
    lim_e.record_failure("x", "y")
    assert lim_e.tracked_keys() == 2
    assert lim_e.keys_snapshot() == {("acct", "x"), ("ip", "y")}

    # snapshot es una copia: mutarla por fuera es imposible (frozenset)
    with pytest.raises(AttributeError):
        snap.add(("acct", "intruso"))  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- CA10


def _env(tmp_path, extra_msgs=None, **env_extra):
    msgs = {"auth_invalid_credentials": MSG_401, "auth_too_many_attempts": MSG_429}
    if extra_msgs is not None:
        msgs = extra_msgs
    return {
        "DATABASE_URL": DB_URL_VALUE,
        "SESSION_SECRET": GOOD_SECRET,
        "KB_MESSAGES_PATH": str(_catalog(tmp_path, msgs)),
        **env_extra,
    }


def test_28_ca10_build_auth_limiter_and_codes(tmp_path, caplog):
    """@28 CA10 build_auth arma limiter, mensaje 429 y trusted_proxies sin conectar."""
    import auth as auth_mod
    import bootstrap
    from ratelimit import LoginLimiter, parse_trusted_proxies

    assert "trusted_proxies_invalid" in bootstrap.BOOTSTRAP_CODES
    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)

    for proxies in (None, "127.0.0.1, 172.16.0.0/12"):
        extra = {} if proxies is None else {"KB_TRUSTED_PROXIES": proxies}
        env = _env(tmp_path, **extra)
        result = bootstrap.build_auth(env, connect=connect)
        assert isinstance(result, auth_mod.Auth), proxies
        assert isinstance(result.limiter, LoginLimiter)
        assert result.too_many_attempts_message == MSG_429
        assert result.trusted_proxies == parse_trusted_proxies(
            env.get("KB_TRUSTED_PROXIES")
        )
    assert calls == []
    assert not any("bootstrap_failed" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("bad", ["10.0.0.1/8", "abc", "[::1]"])
def test_28_ca10_trusted_proxies_invalid(tmp_path, caplog, bad):
    """@28 CA10 KB_TRUSTED_PROXIES inválido → None y solo `trusted_proxies_invalid`, sin el valor."""
    import bootstrap

    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    env = _env(tmp_path, KB_TRUSTED_PROXIES=bad)
    assert bootstrap.build_auth(env, connect=connect) is None
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [
        "bootstrap_failed code=trusted_proxies_invalid"
    ]
    assert bad not in caplog.text


@pytest.mark.parametrize("variant", ["missing_key", "empty_value"])
def test_28_ca10_too_many_attempts_message_required(tmp_path, caplog, variant):
    """@28 CA10 sin auth_too_many_attempts o vacía → None con code=messages_invalid."""
    import bootstrap

    msgs = {"auth_invalid_credentials": MSG_401}
    if variant == "empty_value":
        msgs["auth_too_many_attempts"] = ""
    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    assert bootstrap.build_auth(_env(tmp_path, msgs), connect=connect) is None
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [
        "bootstrap_failed code=messages_invalid"
    ]


@pytest.mark.parametrize(
    ("override", "code"),
    [
        pytest.param({"DATABASE_URL": ""}, "missing_database_url", id="db-first"),
        pytest.param(
            {"SESSION_SECRET": ""}, "missing_session_secret", id="secret-second"
        ),
        pytest.param({"_drop_429": True}, "messages_invalid", id="messages-third"),
    ],
)
def test_28_ca10_check_order(tmp_path, caplog, override, code):
    """@28 CA10 orden DATABASE_URL → SESSION_SECRET → mensajes → KB_TRUSTED_PROXIES."""
    import bootstrap

    msgs = {"auth_invalid_credentials": MSG_401, "auth_too_many_attempts": MSG_429}
    if override.pop("_drop_429", False):
        msgs.pop("auth_too_many_attempts")
    env = {**_env(tmp_path, msgs, KB_TRUSTED_PROXIES="10.0.0.1/8"), **override}
    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    assert bootstrap.build_auth(env, connect=connect) is None
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [f"bootstrap_failed code={code}"]


def test_28_ca10_auth_without_limiter_never_429():
    """@28 CA10 un Auth sin limiter (como _world de test_25) responde 401 a 10 fallos, nunca 429."""
    w = _world(limiter=None)
    assert w.real.limiter is None
    for _ in range(10):
        resp = _login(w, EMAIL, BAD_PW)
        assert resp.status_code == 401, resp.text
    assert _login(w, EMAIL, PW).status_code == 200


# --------------------------------------------------------------------------- CA11


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _risk_row(text: str, risk_id: str) -> list[str]:
    for line in text.splitlines():
        cells = _cells(line)
        if cells and cells[0] == risk_id:
            return cells
    raise AssertionError(f"fila {risk_id} no encontrada en docs/RISKS.md")


def test_28_ca11_message_key_docs_and_risks():
    """@28 CA11 clave auth_too_many_attempts, manual de la API, .env.example y RISKS."""
    text = MESSAGES_YAML.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    assert data.get("auth_too_many_attempts") == TOO_MANY_TEXT
    lines = text.splitlines()
    idx = [i for i, ln in enumerate(lines) if ln.startswith("auth_too_many_attempts:")]
    assert len(idx) == 1, idx
    assert idx[0] > 0 and lines[idx[0] - 1] == "# @28 CA6", lines[idx[0] - 1]
    assert _YAML_SUBSET_LINE.match(lines[idx[0]]), lines[idx[0]]

    env_lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert env_lines.count("KB_TRUSTED_PROXIES=") == 1
    i = env_lines.index("KB_TRUSTED_PROXIES=")
    assert (
        i > 0 and env_lines[i - 1].startswith("#") and "# @28 CA10" in env_lines[i - 1]
    )

    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")
    assert "server/ratelimit.py" in section(manual, "1. Componentes (`server/`)")
    s2 = section(manual, "2. Variables de entorno")
    assert "KB_TRUSTED_PROXIES" in s2
    for ln in manual.splitlines():
        assert not re.search(r"KB_TRUSTED_PROXIES=\S", ln), ln
    s6 = section(manual, "6. Diagnóstico de fallas")
    for needle in (
        "429",
        "too_many_attempts",
        "Retry-After",
        "trusted_proxies_invalid",
    ):
        assert needle in s6, needle
    s8 = section(manual, "8. Rate y tokens")
    assert "intentos" in s8.lower() and "login" in s8.lower(), s8
    assert any("chat" in ln.lower() and "IP" in ln for ln in s8.splitlines()), s8

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    spec_col = _cells(rows[0]).index("Spec")
    rows_28 = [r for r in rows if "@28" in _cells(r)[spec_col]]
    assert rows_28, rows
    assert all("/v1/auth/login" not in r for r in rows_28), rows_28

    require_local_doc(RISKS)  # @21 CA10
    risks = RISKS.read_text(encoding="utf-8")
    memory = _risk_row(risks, "R-login-limiter-memory")
    assert memory[-1] == "abierto", memory
    proxies = _risk_row(risks, "R-login-trusted-proxies")
    assert proxies[-1] == "abierto", proxies
    row = " | ".join(proxies)
    assert "spec de despliegue" in row and "mal formado" in row, row
    ratelimit = _risk_row(risks, "R-login-ratelimit")
    assert re.fullmatch(r"cerrado \(@28, \d{4}-\d{2}-\d{2}\)", ratelimit[-1]), ratelimit
    row = " | ".join(ratelimit)
    assert "se cierra con @28" in row, row
    assert "no se despliega fuera de local sin @28" in row, row


# --------------------------------------------------------------------------- CA12

HEADINGS = (
    "## 1. Qué hace y qué no hace",
    "## 2. Configuración",
    "## 3. Proxies e IP real",
    "## 4. Controles que no se deben desactivar",
    "## 5. Casos borde",
    "## 6. Prueba manual paso a paso",
    "## 7. Diagnóstico de problemas frecuentes",
)
REQUIRED_STRINGS = (
    "KB_TRUSTED_PROXIES",
    "127.0.0.1,::1",
    "Retry-After",
    "trusted_proxies_invalid",
    "R-login-trusted-proxies",
    "--no-proxy-headers",
)
IPV4_RE = re.compile(r"(?<!\d)(?<!\d\.)\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?(?!\.?\d)")
IPV6_RE = re.compile(
    r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f.]*(?:%[\w]+)?(?:/\d{1,3})?(?![\w:])"
)
URL_HOST_RE = re.compile(r"https?://(\[[^\]\s]*\]|[^\s/:?#)>`'\"<\]]+)")
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
IPV4_DOC_NETS = tuple(
    ipaddress.ip_network(n)
    for n in ("127.0.0.0/8", "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
)
IPV4_EXACT_OK = {"0.0.0.0", "10.0.0.0/8", "172.16.0.0/12"}
IPV6_DOC_NET = ipaddress.ip_network("2001:db8::/32")
URL_HOSTS_OK = {
    "localhost",
    "127.0.0.1",
    "[::1]",
    "example.com",
    "example.org",
    "example.net",
}
EMAIL_DOMAINS_OK = {"example.com", "example.org", "example.net"}


def _ipv4_ok(token: str) -> bool:
    """@28 CA12 (d) IPv4 permitida (falla con excepción si no es interpretable)."""
    if token in IPV4_EXACT_OK:
        return True
    net = ipaddress.ip_network(token, strict=False)
    return any(net.subnet_of(doc) for doc in IPV4_DOC_NETS)


def _ipv6_ok(token: str) -> bool | None:
    """@28 CA12 (f) True/False si es IPv6 interpretable; None si se descarta."""
    if token == "::":
        return None
    base = token.split("%", 1)[0] if "%" in token else token
    if "%" in token:
        zone_and_prefix = token.split("%", 1)[1]
        if "/" in zone_and_prefix:
            base += "/" + zone_and_prefix.split("/", 1)[1]
    try:
        net = ipaddress.ip_network(base, strict=False)
    except ValueError:
        return None
    if net.version != 6:
        return None
    if "%" in token:
        return token == "fe80::1%eth0"
    if net == ipaddress.ip_network("::1/128"):
        return True
    if net.subnet_of(IPV6_DOC_NET):
        return True
    mapped = net.network_address.ipv4_mapped
    if mapped is not None and net.prefixlen == 128:
        return _ipv4_ok(str(mapped))
    return False


def _manual_violations(text: str) -> list[str]:
    """@28 CA12 (d)(e)(f) lista de IP, URL o emails no permitidos en el manual."""
    bad: list[str] = []
    for m in IPV4_RE.finditer(text):
        token = m.group(0)
        try:
            if not _ipv4_ok(token):
                bad.append(f"ipv4:{token}")
        except ValueError:
            bad.append(f"ipv4-invalida:{token}")
    for m in IPV6_RE.finditer(text):
        token = m.group(0)
        verdict = _ipv6_ok(token)
        if verdict is False:
            bad.append(f"ipv6:{token}")
    for m in URL_HOST_RE.finditer(text):
        host = m.group(1).lower()
        if host not in URL_HOSTS_OK and not host.endswith(".example"):
            bad.append(f"url:{host}")
    for m in EMAIL_RE.finditer(text):
        if m.group(1).lower() not in EMAIL_DOMAINS_OK:
            bad.append(f"email:{m.group(0)}")
    return bad


def test_28_ca12_checker_self_test():
    """@28 CA12 el revisor de IP/URL/emails acepta y rechaza los ejemplos del plan."""
    ok = (
        "KB_TRUSTED_PROXIES=127.0.0.1,::1,172.16.0.0/12\n"
        "Par 127.0.0.1. Cliente 198.51.100.1:80 y 203.0.113.7, red 10.0.0.0/8.\n"
        "IPv6 2001:db8::1, [2001:db8::1]:443, fe80::1%eth0, ::ffff:198.51.100.1.\n"
        "Escucha en 0.0.0.0; hora 12:30:00; http://localhost:3000/login, "
        "https://app.example/x, http://[::1]:8000, ana@example.com.\n"
    )
    assert _manual_violations(ok) == []
    for sample in (
        "red 172.18.0.0/16",
        "host 10.0.0.5",
        "router 192.168.1.1",
        "todo 0.0.0.0/0",
        "pública 8.8.8.8",
        "ula fd00::/8",
        "zona fe80::42%eth1",
        "pública 2606:4700::1111",
        "https://mi-vps.cl/login",
        "persona@dominio-real.cl",
    ):
        assert _manual_violations(sample), sample


def test_28_ca12_limiter_manual():
    """@28 CA12 manual local del limitador: encabezados, cadenas e IP/URL/emails permitidos."""
    require_local_doc(LIMITER_MANUAL)  # manuales locales desde 2026-12-15
    text = LIMITER_MANUAL.read_text(encoding="utf-8")
    lines = text.splitlines()

    # (a)
    assert lines and lines[0].startswith("# "), lines[:1]
    assert "<!-- @28 CA12 -->" in lines

    # (b) encabezados exactos y en orden
    positions = []
    for heading in HEADINGS:
        assert lines.count(heading) == 1, heading
        positions.append(lines.index(heading))
    assert positions == sorted(positions), positions

    # (c)
    for needle in REQUIRED_STRINGS:
        assert needle in text, needle

    # (d) (e) (f)
    assert _manual_violations(text) == []
