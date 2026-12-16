"""Tests de @24: esquema de sesiones y auditoría, repositorios y lógica de login sin HTTP.

Plan: docs/plans/specs/beta-2-0/24-login-sesiones.md.
Sin red, sin Docker y sin Postgres: `Auth` se arma con los dobles en memoria
(`fake_repos.py`), reloj y generador de token inyectados. Emails, contraseñas,
secretos y tokens son sintéticos. Los módulos de la app se importan dentro de
cada test para que la colección no falle antes de que exista la implementación.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import inspect
import itertools
import logging
import re
import tomllib
import typing
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import require_local_doc
from test_21_secrets_stage1 import section
from test_22_postgres_local import normalized_sql

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
TESTS_DIR = SERVER / "tests"
INITDB_DIR = ROOT / "deploy" / "initdb"
INITDB_0002 = INITDB_DIR / "0002_sessions_audit.sql"
REPOS_PY = SERVER / "repos.py"
REPOS_PG_PY = SERVER / "repos_pg.py"
PYPROJECT = SERVER / "pyproject.toml"
UV_LOCK = SERVER / "uv.lock"
MESSAGES_YAML = SERVER / "messages" / "es-CL.yaml"
ENV_EXAMPLE = ROOT / ".env.example"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"
RISKS = ROOT / "docs" / "RISKS.md"

SECRET = "secreto-sintetico-de-prueba-0123456789abcdef"
OTHER_SECRET = "otro-secreto-sintetico-de-prueba-9876543210"
PW = "Contrasena-sintetica-1"
EMAIL = "ana@example.test"
IP = "198.51.100.1"
T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
MSG = "texto-sintetico-credenciales"
SENTINEL = "SENTINEL postgresql://u:p@h/db"
D5_TEXT = "El correo o la contraseña no son correctos."  # @32 CA11


# --------------------------------------------------------------------------- dobles


class Clock:
    """Reloj inyectable: devuelve `t`, que el test mueve a mano."""

    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


class TokenGen:
    """Generador de tokens determinista (calzan TOKEN_RE) que recuerda lo emitido."""

    def __init__(self, prefix: str = "tok") -> None:
        self._n = itertools.count(1)
        self._prefix = prefix
        self.issued: list[str] = []

    def __call__(self) -> str:
        token = f"{self._prefix}{next(self._n):04d}" + "A" * 40
        self.issued.append(token)
        return token


class SpyLock:
    """Lock doble: registra si está tomado; no es reentrante (como threading.Lock)."""

    def __init__(self) -> None:
        self.held = False
        self.enters = 0

    def __enter__(self):
        assert not self.held, "lock tomado dos veces"
        self.held = True
        self.enters += 1
        return self

    def __exit__(self, *exc):
        self.held = False
        return False


@dataclasses.dataclass
class Call:
    name: str
    args: dict
    lock_held: bool | None


class Spy:
    """Envuelve un repositorio y registra cada llamada (nombre, argumentos, lock)."""

    def __init__(self, inner, lock: SpyLock | None = None) -> None:
        self._inner = inner
        self._lock = lock
        self.calls: list[Call] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name.startswith("_") or not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            bound = inspect.signature(attr).bind(*args, **kwargs).arguments
            held = None if self._lock is None else self._lock.held
            self.calls.append(Call(name, dict(bound), held))
            return attr(*args, **kwargs)

        return wrapped

    def names(self) -> list[str]:
        return [c.name for c in self.calls]


class Failing:
    """Repositorio caído: cualquier método levanta un error con texto centinela."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def boom(*args, **kwargs):
            raise RuntimeError(SENTINEL)

        return boom


def _env(*, lock=None, users=None, sessions=None, audit=None, clock=None):
    """Arma Auth con dobles en memoria envueltos en espías."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo

    import auth as auth_mod

    raw_users = users if users is not None else InMemoryUserRepo(now=lambda: T0)
    raw_sessions = sessions if sessions is not None else InMemorySessionRepo()
    raw_audit = audit if audit is not None else InMemoryAuditRepo()
    ns = SimpleNamespace(
        mod=auth_mod,
        raw_users=raw_users,
        raw_sessions=raw_sessions,
        raw_audit=raw_audit,
        users=Spy(raw_users, lock),
        sessions=Spy(raw_sessions, lock),
        audit=Spy(raw_audit, lock),
        clock=clock or Clock(T0),
        tokens=TokenGen(),
        lock=lock,
    )
    ns.auth = auth_mod.Auth(
        ns.users,
        ns.sessions,
        ns.audit,
        secret=SECRET,
        invalid_credentials_message=MSG,
        now=ns.clock,
        new_token=ns.tokens,
        lock=lock,
    )
    return ns


def _events(ns) -> list[tuple]:
    return [tuple(e) for e in ns.raw_audit.read_events()]


def _count_verify(monkeypatch, auth_mod, lock: SpyLock | None = None) -> list[int]:
    """Espía sobre auth.verify_password: cuenta llamadas y comprueba que el lock esté libre."""
    real = auth_mod.verify_password
    counter: list[int] = []

    def spy(stored_hash, password):
        if lock is not None:
            assert not lock.held, "verify_password dentro del lock"
        counter.append(1)
        return real(stored_hash, password)

    monkeypatch.setattr(auth_mod, "verify_password", spy)
    return counter


def _session(token: str, user_id: uuid.UUID, **overrides):
    from auth import SESSION_ABSOLUTE_TTL, SESSION_IDLE_TTL, hash_token
    from repos import Session

    last_seen = overrides.pop("last_seen_at", T0 - timedelta(minutes=30))
    created = overrides.pop("created_at", T0 - timedelta(hours=1))
    fields = {
        "id_hash": hash_token(token),
        "user_id": user_id,
        "created_at": created,
        "expires_at": last_seen + SESSION_IDLE_TTL,
        "absolute_expires_at": created + SESSION_ABSOLUTE_TTL,
        "revoked_at": None,
        "last_seen_at": last_seen,
    }
    fields.update(overrides)
    return Session(**fields)


def _seed_token(i: int, prefix: str = "seed") -> str:
    return f"{prefix}{i:04d}" + "B" * 40


def _new_user(ns, email: str = EMAIL, roles=("user",), password_hash=None):
    if password_hash is None:
        password_hash = ns.mod.hash_password(PW)
    return ns.raw_users.create(email, password_hash, list(roles))


# --------------------------------------------------------------------------- CA1

SQL_SESSIONS = """
create table sessions (
  id_hash text primary key,
  user_id uuid not null references users(id) on delete cascade,
  created_at timestamptz not null,
  expires_at timestamptz not null,
  absolute_expires_at timestamptz not null,
  revoked_at timestamptz null,
  last_seen_at timestamptz not null
);
"""
SQL_SESSIONS_IDX = "create index sessions_user_id_idx on sessions (user_id);"
SQL_AUDIT = """
create table audit_events (
  id bigserial primary key,
  at timestamptz not null default now(),
  actor_id uuid null references users(id) on delete set null,
  event text not null,
  target text null,
  ip_hash text null
);
"""
FORBIDDEN_COLUMNS = {"password", "token", "cookie", "question", "email", "ip"}


def _split_top_level(body: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


def _table_bodies(sql: str) -> list[str]:
    bodies: list[str] = []
    for match in re.finditer(r"create table \w+ \(", sql):
        depth = 1
        i = match.end()
        start = i
        while depth:
            if sql[i] == "(":
                depth += 1
            elif sql[i] == ")":
                depth -= 1
            i += 1
        bodies.append(sql[start : i - 1])
    return bodies


def test_24_ca1_initdb_0002_schema():
    """@24 CA1 0002_sessions_audit.sql: sentencias exactas, 2 tablas, sin inserts ni versiones, columnas sin datos sensibles."""
    assert INITDB_0002.is_file(), "falta deploy/initdb/0002_sessions_audit.sql"
    raw = INITDB_0002.read_text(encoding="utf-8")
    first = raw.splitlines()[0]
    assert first.lstrip().startswith("--") and "@24 CA1" in first, first

    sql = normalized_sql(raw)
    for stmt in (SQL_SESSIONS, SQL_SESSIONS_IDX, SQL_AUDIT):
        assert normalized_sql(stmt) in sql, normalized_sql(stmt)
    assert sql.count("create table") == 2, sql
    assert sql.count("insert into") == 0, sql
    assert sql.count("schema_migrations") == 0, sql

    bodies = _table_bodies(sql)
    assert len(bodies) == 2, bodies
    columns = [elem.split()[0] for body in bodies for elem in _split_top_level(body)]
    assert "id_hash" in columns and "ip_hash" in columns, columns
    for name in columns:
        assert name not in FORBIDDEN_COLUMNS, name

    assert sorted(p.name for p in INITDB_DIR.iterdir()) == [
        "0001_users_roles.sql",
        "0002_sessions_audit.sql",
    ]
    assert not (SERVER / "migrations").exists()


# --------------------------------------------------------------------------- CA2


def _protocol_methods(cls) -> set[str]:
    return {
        name
        for name, value in vars(cls).items()
        if not name.startswith("_") and inspect.isfunction(value)
    }


def test_24_ca2_repos_session_audit_types():
    """@24 CA2 Session frozen con campos en orden, SessionRepo/AuditRepo Protocol exactos, AUDIT_EVENTS, UserRepo intacto, sin psycopg."""
    import repos

    assert dataclasses.is_dataclass(repos.Session)
    assert repos.Session.__dataclass_params__.frozen is True
    names = [f.name for f in dataclasses.fields(repos.Session)]
    assert names == [
        "id_hash",
        "user_id",
        "created_at",
        "expires_at",
        "absolute_expires_at",
        "revoked_at",
        "last_seen_at",
    ], names
    s = repos.Session(
        id_hash="h" * 64,
        user_id=uuid.uuid4(),
        created_at=T0,
        expires_at=T0,
        absolute_expires_at=T0,
        revoked_at=None,
        last_seen_at=T0,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.revoked_at = T0

    for proto, expected in (
        (repos.SessionRepo, {"create", "get", "touch", "revoke", "list_active"}),
        (repos.AuditRepo, {"record", "list_recent"}),  # @34 CA9
        (
            repos.UserRepo,
            {"create", "get_by_email", "get_by_id", "update_password_hash"},
        ),
    ):
        assert getattr(proto, "_is_protocol", False) is True, proto
        assert typing.Protocol in proto.__mro__, proto
        assert _protocol_methods(proto) == expected, (proto, _protocol_methods(proto))

    assert isinstance(repos.AUDIT_EVENTS, tuple)
    assert len(set(repos.AUDIT_EVENTS)) == len(repos.AUDIT_EVENTS)
    assert {"login_ok", "login_failed", "logout", "session_evicted"} <= set(
        repos.AUDIT_EVENTS
    )

    tree = ast.parse(REPOS_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "psycopg", alias.name
        elif isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] != "psycopg", node.module


# --------------------------------------------------------------------------- CA3


def test_24_ca3_in_memory_session_audit_contracts():
    """@24 CA3 InMemorySessionRepo e InMemoryAuditRepo cumplen los contratos compartidos."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo
    from repo_contract import check_audit_repo_contract, check_session_repo_contract

    check_session_repo_contract(
        lambda: (InMemorySessionRepo(), uuid.uuid4(), uuid.uuid4())
    )

    def make_audit_env():
        repo = InMemoryAuditRepo()
        return repo, repo.read_events, uuid.uuid4()

    check_audit_repo_contract(make_audit_env)


# --------------------------------------------------------------------------- CA4


def test_24_ca4_repos_pg_sql_parameterized():
    """@24 CA4 repos_pg.py con el SQL nuevo sigue pasando check_parameterized_sql y expone los repos Postgres."""
    from sql_guard import check_parameterized_sql

    import repos_pg

    assert check_parameterized_sql(REPOS_PG_PY) == []
    for name in ("PostgresSessionRepo", "PostgresAuditRepo"):
        cls = getattr(repos_pg, name)
        params = list(inspect.signature(cls).parameters)
        assert params == ["connect"], (name, params)


# --------------------------------------------------------------------------- CA5


def test_24_ca5_argon2id_hash_verify_rehash():
    """@24 CA5 hash argon2id con sal; verify correcto/incorrecto/corrupto; rehash si cambian los parámetros."""
    import argon2

    from auth import hash_password, verify_password

    h1 = hash_password(PW)
    h2 = hash_password(PW)
    for h in (h1, h2):
        assert isinstance(h, str)
        assert h.startswith("$argon2id$"), h
        assert PW not in h
    assert h1 != h2

    assert verify_password(h1, PW) == (True, None)
    assert verify_password(h1, PW + "x") == (False, None)
    for corrupt in ("", "no-es-un-hash", "$argon2id$v=19$m=65536,t=3,p=4$roto"):
        assert verify_password(corrupt, PW) == (False, None), corrupt

    old = argon2.PasswordHasher(time_cost=1).hash(PW)
    ok, new_hash = verify_password(old, PW)
    assert ok is True
    assert isinstance(new_hash, str) and new_hash.startswith("$argon2id$")
    assert new_hash != old
    assert verify_password(new_hash, PW) == (True, None)
    assert verify_password(old, "incorrecta") == (False, None)


# --------------------------------------------------------------------------- CA6


def test_24_ca6_token_access_id_ip_hash():
    """@24 CA6 token URL-safe, hash_token sha256, access_id 32 hex estable y opaco, hash_ip distinto y None sin IP."""
    from auth import derive_access_id, hash_ip, hash_token, new_session_token
    from gaplog import ACCESS_ID_RE

    t1, t2 = new_session_token(), new_session_token()
    for t in (t1, t2):
        assert re.fullmatch(r"[A-Za-z0-9_-]{43,128}", t), t
    assert t1 != t2

    assert hash_token(t1) == hashlib.sha256(t1.encode("utf-8")).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", hash_token(t1))

    u1, u2 = uuid.uuid4(), uuid.uuid4()
    a1 = derive_access_id(SECRET, u1)
    assert re.fullmatch(r"[0-9a-f]{32}", a1), a1
    assert ACCESS_ID_RE.match(a1)
    assert derive_access_id(SECRET, u1) == a1
    assert derive_access_id(SECRET, u2) != a1
    assert derive_access_id(OTHER_SECRET, u1) != a1
    assert str(u1) not in a1 and u1.hex not in a1
    assert EMAIL not in a1

    ip_h = hash_ip(SECRET, IP)
    assert re.fullmatch(r"[0-9a-f]{32}", ip_h), ip_h
    assert hash_ip(SECRET, IP) == ip_h
    assert IP not in ip_h
    assert hash_ip(SECRET, str(u1)) != derive_access_id(SECRET, u1)
    assert hash_ip(OTHER_SECRET, IP) != ip_h
    assert hash_ip(SECRET, None) is None
    assert hash_ip(SECRET, "") is None


# --------------------------------------------------------------------------- CA7


@pytest.mark.parametrize("rehash", [False, True], ids=["current", "old_params"])
def test_24_ca7_login_ok_session_stored_hashed(monkeypatch, rehash):
    """@24 CA7 login correcto: CurrentUser, sesión con hash y TTL, rehash solo si se pide, login_ok, repos dentro del lock y argon2 fuera."""
    import argon2

    lock = SpyLock()
    ns = _env(lock=lock)
    mod = ns.mod
    stored = (
        argon2.PasswordHasher(time_cost=1).hash(PW) if rehash else mod.hash_password(PW)
    )
    user = _new_user(ns, password_hash=stored)

    verify_calls = _count_verify(monkeypatch, mod, lock)
    real_hash = mod.hash_password

    def hash_spy(password):
        assert not lock.held, "hash_password dentro del lock"
        return real_hash(password)

    monkeypatch.setattr(mod, "hash_password", hash_spy)

    result = ns.auth.login("  Ana@Example.TEST ", PW, previous_token=None, ip=IP)
    assert result is not None
    current, token = result
    assert token == ns.tokens.issued[-1]
    assert current == mod.CurrentUser(
        user_id=user.id,
        access_id=mod.derive_access_id(SECRET, user.id),
        roles=frozenset({"user"}),
    )
    assert len(verify_calls) == 1

    stored_session = ns.raw_sessions.get(mod.hash_token(token))
    assert stored_session == _session(
        token,
        user.id,
        created_at=T0,
        last_seen_at=T0,
        expires_at=T0 + mod.SESSION_IDLE_TTL,
        absolute_expires_at=T0 + mod.SESSION_ABSOLUTE_TTL,
    )
    assert stored_session.revoked_at is None
    for f in dataclasses.fields(stored_session):
        assert token not in str(getattr(stored_session, f.name)), f.name
    assert token not in repr(stored_session)
    assert ns.raw_sessions.list_active(user.id, T0) == [stored_session]

    updates = [c for c in ns.users.calls if c.name == "update_password_hash"]
    if rehash:
        assert len(updates) == 1, updates
        new_hash = updates[0].args["password_hash"]
        assert updates[0].args["user_id"] == user.id
        assert new_hash.startswith("$argon2id$") and new_hash != stored
        assert ns.raw_users.get_by_id(user.id).password_hash == new_hash
    else:
        assert updates == []
        assert ns.raw_users.get_by_id(user.id).password_hash == stored

    assert _events(ns) == [("login_ok", user.id, None, mod.hash_ip(SECRET, IP))]

    all_calls = ns.users.calls + ns.sessions.calls + ns.audit.calls
    assert all_calls, "Auth no llamó a ningún repositorio"
    assert all(c.lock_held is True for c in all_calls), [
        (c.name, c.lock_held) for c in all_calls
    ]
    assert lock.held is False


def test_24_ca7_login_without_lock_works():
    """@24 CA7 lock es opcional: sin lock el login correcto funciona igual."""
    ns = _env()
    user = _new_user(ns)
    current, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=None)
    assert current.user_id == user.id
    assert ns.raw_sessions.get(ns.mod.hash_token(token)) is not None
    assert _events(ns) == [("login_ok", user.id, None, None)]


def test_24_ca7_audit_property_read_only():
    """@24 CA7 auth.audit es el AuditRepo recibido y no se puede reasignar (D9)."""
    from fake_repos import InMemoryAuditRepo

    ns = _env()
    assert ns.auth.audit is ns.audit
    with pytest.raises(AttributeError):
        ns.auth.audit = InMemoryAuditRepo()
    assert ns.auth.audit is ns.audit
    assert ns.auth.invalid_credentials_message == MSG


# --------------------------------------------------------------------------- CA8


@pytest.mark.parametrize("case", ["unknown_email", "wrong_password", "disabled"])
def test_24_ca8_login_failures_identical_and_decoy(monkeypatch, case):
    """@24 CA8 email inexistente, contraseña incorrecta o cuenta deshabilitada: None, sin sesión, login_failed anónimo, 1 verify."""
    import argon2

    ns = _env()
    mod = ns.mod
    # hash con parámetros viejos: ni el deshabilitado con clave correcta debe re-hashear
    user = _new_user(ns, password_hash=argon2.PasswordHasher(time_cost=1).hash(PW))
    other = _new_user(ns, email="otra@example.test")
    if case == "disabled":
        ns.raw_users.disable(user.id, T0 - timedelta(days=1))
    email, password = {
        "unknown_email": ("nadie@example.test", PW),
        "wrong_password": (EMAIL, "Contrasena-incorrecta-9"),
        "disabled": (EMAIL, PW),
    }[case]

    prev = _seed_token(1)
    ns.raw_sessions.create(_session(prev, other.id))
    verify_calls = _count_verify(monkeypatch, mod)

    result = ns.auth.login(email, password, previous_token=prev, ip=IP)

    assert result is None
    assert len(verify_calls) == 1, case
    names = ns.sessions.names()
    assert "create" not in names and "revoke" not in names and "touch" not in names
    assert ns.raw_sessions.list_active(user.id, T0) == []
    assert ns.raw_sessions.get(mod.hash_token(prev)).revoked_at is None
    assert "update_password_hash" not in ns.users.names()

    events = _events(ns)
    assert events == [("login_failed", None, None, mod.hash_ip(SECRET, IP))], events
    for value in (email, password, email.lower(), PW):
        assert value not in repr(events)


INVALID_INPUTS = [
    ("email_none", None, PW),
    ("email_int", 123, PW),
    ("email_bytes", b"ana@example.test", PW),
    ("email_empty", "", PW),
    ("email_255", "a" * 242 + "@example.test", PW),
    ("email_255_spaces", " " * 239 + EMAIL, PW),
    ("password_none", EMAIL, None),
    ("password_int", EMAIL, 42),
    ("password_empty", EMAIL, ""),
    ("password_1025", EMAIL, "p" * 1025),
]


@pytest.mark.parametrize(
    ("email", "password"),
    [pytest.param(e, p, id=i) for i, e, p in INVALID_INPUTS],
)
def test_24_ca8_invalid_input_raises_before_repos(monkeypatch, email, password):
    """@24 CA8 email/password no str, vacíos o sobre el máximo (medido antes de strip) → InvalidLogin sin repos ni verify."""
    ns = _env()
    mod = ns.mod
    if isinstance(email, str) and len(email) > len(EMAIL):
        assert len(email) == mod.MAX_EMAIL_CHARS + 1, len(email)
    if isinstance(password, str) and len(password) > len(PW):
        assert len(password) == mod.MAX_PASSWORD_CHARS + 1
    verify_calls = _count_verify(monkeypatch, mod)

    with pytest.raises(mod.InvalidLogin):
        ns.auth.login(email, password, previous_token=None, ip=IP)

    assert ns.users.calls == [] and ns.sessions.calls == [] and ns.audit.calls == []
    assert verify_calls == []


def test_24_ca8_limits_are_inclusive(monkeypatch):
    """@24 CA8 email de 254 y contraseña de 1024 caracteres no son InvalidLogin (login normal fallido)."""
    ns = _env()
    mod = ns.mod
    assert mod.MAX_EMAIL_CHARS == 254
    assert mod.MAX_PASSWORD_CHARS == 1024
    verify_calls = _count_verify(monkeypatch, mod)
    email = "a" * 241 + "@example.test"
    assert len(email) == 254
    assert ns.auth.login(email, "p" * 1024, previous_token=None, ip=IP) is None
    assert len(verify_calls) == 1


def test_24_ca8_fake_user_repo_disable():
    """@24 CA8 InMemoryUserRepo.disable fija disabled_at sin tocar lo demás; id inexistente no hace nada."""
    from fake_repos import InMemoryUserRepo

    repo = InMemoryUserRepo(now=lambda: T0)
    ana = repo.create(EMAIL, "hash-sintetico", ["user"])
    beto = repo.create("beto@example.test", "hash-sintetico-2", ["admin", "user"])
    at = T0 + timedelta(hours=1)

    assert repo.disable(ana.id, at) is None
    assert repo.get_by_id(ana.id) == dataclasses.replace(ana, disabled_at=at)
    assert repo.get_by_email(EMAIL) == dataclasses.replace(ana, disabled_at=at)
    assert repo.get_by_id(beto.id) == beto

    ghost = uuid.uuid4()
    assert repo.disable(ghost, at) is None
    assert repo.get_by_id(ghost) is None
    assert repo.get_by_id(beto.id) == beto

    import repos

    assert "disable" not in _protocol_methods(repos.UserRepo)


# --------------------------------------------------------------------------- CA9


def test_24_ca9_login_rotates_previous_session():
    """@24 CA9 login correcto con previous_token válido (mismo u otro usuario) lo revoca; inventado/None/mal formado no revoca nada."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns)
    other = _new_user(ns, email="otra@example.test")

    _, tok1 = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)
    ns.clock.t = T0 + timedelta(minutes=10)
    _, tok2 = ns.auth.login(EMAIL, PW, previous_token=tok1, ip=IP)
    assert tok2 != tok1
    assert ns.raw_sessions.get(mod.hash_token(tok1)).revoked_at == ns.clock.t
    assert ns.raw_sessions.get(mod.hash_token(tok2)).revoked_at is None

    # sesión válida de otro usuario
    other_tok = _seed_token(7)
    ns.raw_sessions.create(_session(other_tok, other.id))
    ns.clock.t = T0 + timedelta(minutes=20)
    _, tok3 = ns.auth.login(EMAIL, PW, previous_token=other_tok, ip=IP)
    assert tok3 != other_tok
    assert ns.raw_sessions.get(mod.hash_token(other_tok)).revoked_at == ns.clock.t

    # inventado, None o fuera de TOKEN_RE: login normal, nada se revoca
    keep = [tok2, tok3]
    for prev in (_seed_token(999, "inventado"), None, "no es un token!", "x" * 129):
        ns.clock.t += timedelta(minutes=1)
        result = ns.auth.login(EMAIL, PW, previous_token=prev, ip=IP)
        assert result is not None, prev
        keep.append(result[1])
        for t in keep:
            assert ns.raw_sessions.get(mod.hash_token(t)).revoked_at is None, prev

    # login fallido nunca revoca la sesión previa
    ns.clock.t += timedelta(minutes=1)
    assert ns.auth.login(EMAIL, "incorrecta", previous_token=tok3, ip=IP) is None
    assert ns.raw_sessions.get(mod.hash_token(tok3)).revoked_at is None
    assert user.id == ns.raw_users.get_by_email(EMAIL).id


# --------------------------------------------------------------------------- CA10


def _seed_active(ns, user_id, n, prefix="seed"):
    """n sesiones activas a T0 con last_seen_at distintos (la 0 es la más antigua)."""
    tokens = []
    for i in range(n):
        tok = _seed_token(i, prefix)
        ns.raw_sessions.create(
            _session(tok, user_id, last_seen_at=T0 - timedelta(minutes=60 - i))
        )
        tokens.append(tok)
    return tokens


def _evicted(ns) -> list[tuple]:
    return [e for e in _events(ns) if e[0] == "session_evicted"]


def test_24_ca10_session_cap_evicts_oldest(monkeypatch):
    """@24 CA10 con 20 activas el login revoca solo la más antigua y registra session_evicted; quedan 20."""
    ns = _env()
    mod = ns.mod
    assert mod.MAX_ACTIVE_SESSIONS == 20
    user = _new_user(ns)
    other = _new_user(ns, email="otra@example.test")
    seeded = _seed_active(ns, user.id, 20)
    other_tok = _seed_token(0, "otro")
    ns.raw_sessions.create(
        _session(other_tok, other.id, last_seen_at=T0 - timedelta(hours=2))
    )
    other_before = ns.raw_sessions.get(mod.hash_token(other_tok))

    _, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)

    assert ns.raw_sessions.get(mod.hash_token(seeded[0])).revoked_at == T0
    for tok in seeded[1:]:
        assert ns.raw_sessions.get(mod.hash_token(tok)).revoked_at is None
    ip_h = mod.hash_ip(SECRET, IP)
    assert _evicted(ns) == [("session_evicted", user.id, None, ip_h)]
    assert ("login_ok", user.id, None, ip_h) in _events(ns)
    active = ns.raw_sessions.list_active(user.id, T0)
    assert len(active) == 20
    assert mod.hash_token(token) in {s.id_hash for s in active}
    assert ns.raw_sessions.get(mod.hash_token(other_tok)) == other_before


def test_24_ca10_below_cap_and_inactive_do_not_count():
    """@24 CA10 con 19 activas (más revocadas y vencidas) no se revoca nada ni se registra session_evicted."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns)
    seeded = _seed_active(ns, user.id, 19)
    ns.raw_sessions.create(
        _session(_seed_token(1, "rev"), user.id, revoked_at=T0 - timedelta(minutes=1))
    )
    ns.raw_sessions.create(
        _session(
            _seed_token(2, "idle"),
            user.id,
            last_seen_at=T0 - timedelta(hours=9),
        )
    )
    ns.raw_sessions.create(
        _session(
            _seed_token(3, "abs"),
            user.id,
            created_at=T0 - timedelta(hours=25),
            last_seen_at=T0 - timedelta(minutes=5),
        )
    )

    _, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)

    for tok in seeded:
        assert ns.raw_sessions.get(mod.hash_token(tok)).revoked_at is None
    assert _evicted(ns) == []
    active = ns.raw_sessions.list_active(user.id, T0)
    assert len(active) == 20
    assert mod.hash_token(token) in {s.id_hash for s in active}


def test_24_ca10_rotation_frees_a_slot():
    """@24 CA10 si previous_token es una activa del mismo usuario se revoca por rotación y no hay desalojo."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns)
    seeded = _seed_active(ns, user.id, 20)

    _, token = ns.auth.login(EMAIL, PW, previous_token=seeded[10], ip=IP)

    assert ns.raw_sessions.get(mod.hash_token(seeded[10])).revoked_at == T0
    assert ns.raw_sessions.get(mod.hash_token(seeded[0])).revoked_at is None
    assert _evicted(ns) == []
    active = ns.raw_sessions.list_active(user.id, T0)
    assert len(active) == 20
    assert mod.hash_token(token) in {s.id_hash for s in active}


def test_24_ca10_over_cap_evicts_down_to_max_minus_one(monkeypatch):
    """@24 CA10 con más activas que el tope (constante bajada) revoca las más antiguas hasta MAX-1, un evento por cada una."""
    ns = _env()
    mod = ns.mod
    monkeypatch.setattr(mod, "MAX_ACTIVE_SESSIONS", 3)
    user = _new_user(ns)
    seeded = _seed_active(ns, user.id, 5)

    _, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)

    for tok in seeded[:3]:
        assert ns.raw_sessions.get(mod.hash_token(tok)).revoked_at == T0
    for tok in seeded[3:]:
        assert ns.raw_sessions.get(mod.hash_token(tok)).revoked_at is None
    assert len(_evicted(ns)) == 3
    active = ns.raw_sessions.list_active(user.id, T0)
    assert len(active) == 3
    assert mod.hash_token(token) in {s.id_hash for s in active}


# --------------------------------------------------------------------------- CA11


def _touches(ns) -> list[Call]:
    return [c for c in ns.sessions.calls if c.name == "touch"]


@pytest.mark.parametrize(
    "bad", [None, "", "no es un token!", "a" * 42, "a" * 129, "tok+/=" + "A" * 40]
)
def test_24_ca11_resolve_bad_format_skips_repo(bad):
    """@24 CA11 token None, vacío o fuera de TOKEN_RE → None sin consultar el repositorio."""
    ns = _env()
    assert ns.auth.resolve(bad) is None
    assert "get" not in ns.sessions.names()
    assert ns.users.calls == [] and ns.audit.calls == []


def test_24_ca11_resolve_rejects_and_sliding_touch():
    """@24 CA11 inexistente, alterado, revocado, vencido o usuario deshabilitado → None; válido → CurrentUser y touch deslizante."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns, roles=("admin", "user"))
    expected = mod.CurrentUser(
        user_id=user.id,
        access_id=mod.derive_access_id(SECRET, user.id),
        roles=frozenset({"admin", "user"}),
    )
    tok = _seed_token(1)
    sess = _session(tok, user.id, last_seen_at=T0, created_at=T0)
    ns.raw_sessions.create(sess)

    # válido dentro del intervalo: sin touch
    ns.clock.t = T0 + timedelta(minutes=1)
    assert ns.auth.resolve(tok) == expected
    assert _touches(ns) == []

    # justo en el intervalo: sin touch (estrictamente mayor)
    ns.clock.t = T0 + mod.SESSION_TOUCH_INTERVAL
    assert ns.auth.resolve(tok) == expected
    assert _touches(ns) == []

    # reloj que retrocede: válido y sin touch
    ns.clock.t = T0 - timedelta(minutes=30)
    assert ns.auth.resolve(tok) == expected
    assert _touches(ns) == []

    # pasado el intervalo: un touch con min(now + IDLE, absolute)
    now = T0 + mod.SESSION_TOUCH_INTERVAL + timedelta(seconds=1)
    ns.clock.t = now
    assert ns.auth.resolve(tok) == expected
    touches = _touches(ns)
    assert len(touches) == 1
    assert touches[0].args == {
        "id_hash": mod.hash_token(tok),
        "now": now,
        "expires_at": min(now + mod.SESSION_IDLE_TTL, sess.absolute_expires_at),
    }

    # inexistente y con un carácter alterado
    assert ns.auth.resolve(_seed_token(2)) is None
    altered = tok[:-1] + ("C" if tok[-1] != "C" else "D")
    assert ns.auth.resolve(altered) is None

    # inactividad: now >= expires_at
    idle_tok = _seed_token(3)
    ns.raw_sessions.create(_session(idle_tok, user.id, last_seen_at=T0, created_at=T0))
    ns.clock.t = T0 + mod.SESSION_IDLE_TTL
    assert ns.auth.resolve(idle_tok) is None

    # tope absoluto: now >= absolute_expires_at aunque expires_at sea posterior
    abs_tok = _seed_token(4)
    ns.raw_sessions.create(
        _session(
            abs_tok,
            user.id,
            created_at=T0,
            last_seen_at=T0,
            expires_at=T0 + timedelta(hours=8),
            absolute_expires_at=T0 + timedelta(hours=1),
        )
    )
    ns.clock.t = T0 + timedelta(hours=1)
    assert ns.auth.resolve(abs_tok) is None

    # revocada
    rev_tok = _seed_token(5)
    ns.raw_sessions.create(
        _session(rev_tok, user.id, created_at=T0, last_seen_at=T0, revoked_at=T0)
    )
    ns.clock.t = T0 + timedelta(minutes=1)
    assert ns.auth.resolve(rev_tok) is None

    # usuario deshabilitado: None y la sesión no se revoca
    ns.raw_users.disable(user.id, T0)
    assert ns.auth.resolve(tok) is None
    assert ns.raw_sessions.get(mod.hash_token(tok)).revoked_at is None


def test_24_ca11_touch_capped_by_absolute():
    """@24 CA11 el touch nunca deja expires_at después de absolute_expires_at."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns)
    tok = _seed_token(1)
    absolute = T0 + timedelta(hours=2)
    ns.raw_sessions.create(
        _session(
            tok,
            user.id,
            created_at=T0 - timedelta(hours=22),
            last_seen_at=T0,
            absolute_expires_at=absolute,
            expires_at=absolute,
        )
    )
    now = T0 + timedelta(hours=1)
    ns.clock.t = now
    assert ns.auth.resolve(tok) is not None
    touches = _touches(ns)
    assert len(touches) == 1
    assert touches[0].args["expires_at"] == absolute
    assert ns.raw_sessions.get(mod.hash_token(tok)).expires_at == absolute


def test_24_ca11_resolve_after_login_and_deleted_user():
    """@24 CA11 el token de un login resuelve; tras borrar el usuario (delete) resolve da None."""
    ns = _env()
    user = _new_user(ns)
    current, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)
    assert ns.auth.resolve(token) == current
    ns.raw_users.delete(user.id)
    assert ns.auth.resolve(token) is None


def test_24_ca11_fake_user_repo_delete():
    """@24 CA11 InMemoryUserRepo.delete quita el usuario; id inexistente no hace nada; fuera del Protocol."""
    from fake_repos import InMemoryUserRepo

    repo = InMemoryUserRepo(now=lambda: T0)
    ana = repo.create(EMAIL, "hash-sintetico", ["user"])
    beto = repo.create("beto@example.test", "hash-sintetico-2", ["user"])

    assert repo.delete(ana.id) is None
    assert repo.get_by_id(ana.id) is None
    assert repo.get_by_email(EMAIL) is None
    assert repo.get_by_id(beto.id) == beto

    assert repo.delete(uuid.uuid4()) is None
    assert repo.delete(ana.id) is None
    assert repo.get_by_id(beto.id) == beto

    import repos

    assert "delete" not in _protocol_methods(repos.UserRepo)


# --------------------------------------------------------------------------- CA12


def test_24_ca12_logout_revokes_once():
    """@24 CA12 logout revoca la sesión (aunque esté vencida) y registra logout; inválidos o ya revocados no hacen nada."""
    ns = _env()
    mod = ns.mod
    user = _new_user(ns)
    _, token = ns.auth.login(EMAIL, PW, previous_token=None, ip=IP)
    assert ns.auth.resolve(token) is not None
    base_events = _events(ns)

    # vencida por inactividad: igual se revoca
    now = T0 + mod.SESSION_IDLE_TTL + timedelta(minutes=1)
    ns.clock.t = now
    assert ns.auth.logout(token, ip=IP) is None
    assert ns.raw_sessions.get(mod.hash_token(token)).revoked_at == now
    assert _events(ns) == [
        *base_events,
        ("logout", user.id, None, mod.hash_ip(SECRET, IP)),
    ]
    ns.clock.t = T0 + timedelta(minutes=1)
    assert ns.auth.resolve(token) is None

    # ya revocada, None, inventado o mal formado: nada cambia
    after = _events(ns)
    ns.clock.t = now + timedelta(hours=1)
    for tok in (token, None, "", _seed_token(5, "inventado"), "no es un token!"):
        assert ns.auth.logout(tok, ip=IP) is None, tok
    assert ns.raw_sessions.get(mod.hash_token(token)).revoked_at == now
    assert _events(ns) == after


# --------------------------------------------------------------------------- CA13


def _auth_records(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "auth"]


CA13_CASES = [
    ("login", "users"),
    ("login", "sessions"),
    ("login", "audit"),
    ("resolve", "sessions"),
    ("resolve", "users"),
    ("logout", "sessions"),
    ("logout", "audit"),
]


@pytest.mark.parametrize(
    ("op", "broken"), CA13_CASES, ids=[f"{o}-{b}" for o, b in CA13_CASES]
)
def test_24_ca13_repo_error_auth_unavailable_no_details(caplog, op, broken):
    """@24 CA13 un repositorio caído → AuthUnavailable("auth_unavailable") from None y un solo log auth_failed op=… sin el centinela."""
    from fake_repos import InMemoryAuditRepo, InMemorySessionRepo, InMemoryUserRepo

    import auth as auth_mod

    users = InMemoryUserRepo(now=lambda: T0)
    sessions = InMemorySessionRepo()
    user = users.create(EMAIL, auth_mod.hash_password(PW), ["user"])
    tok = _seed_token(1)
    sessions.create(_session(tok, user.id, created_at=T0, last_seen_at=T0))

    repos_by_name = {
        "users": users,
        "sessions": sessions,
        "audit": InMemoryAuditRepo(),
    }
    repos_by_name[broken] = Failing()
    auth = auth_mod.Auth(
        repos_by_name["users"],
        repos_by_name["sessions"],
        repos_by_name["audit"],
        secret=SECRET,
        invalid_credentials_message=MSG,
        now=Clock(T0 + timedelta(minutes=1)),
        new_token=TokenGen(),
    )

    calls = {
        "login": lambda: auth.login(EMAIL, PW, previous_token=None, ip=IP),
        "resolve": lambda: auth.resolve(tok),
        "logout": lambda: auth.logout(tok, ip=IP),
    }
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    with pytest.raises(auth_mod.AuthUnavailable) as info:
        calls[op]()

    exc = info.value
    assert str(exc) == "auth_unavailable"
    assert exc.__cause__ is None
    assert exc.__suppress_context__ is True
    assert "SENTINEL" not in repr(exc)

    records = _auth_records(caplog)
    assert [r.getMessage() for r in records] == [f"auth_failed op={op}"], [
        r.getMessage() for r in records
    ]
    assert "SENTINEL" not in caplog.text
    assert "postgresql://" not in caplog.text


def test_24_ca13_invalid_login_not_wrapped(caplog):
    """@24 CA13 InvalidLogin no se transforma en AuthUnavailable aunque los repositorios estén caídos."""
    import auth as auth_mod

    auth = auth_mod.Auth(
        Failing(),
        Failing(),
        Failing(),
        secret=SECRET,
        invalid_credentials_message=MSG,
        now=Clock(T0),
        new_token=TokenGen(),
    )
    caplog.set_level(logging.DEBUG)
    with pytest.raises(auth_mod.InvalidLogin):
        auth.login("", PW, previous_token=None, ip=IP)
    assert not isinstance(auth_mod.InvalidLogin(), auth_mod.AuthUnavailable)
    assert _auth_records(caplog) == []


# --------------------------------------------------------------------------- CA14

DB_URL_VALUE = "postgresql://kb:Centinela-PW-ca14@127.0.0.1:5433/kb"
GOOD_SECRET = "k" * 32


def _catalog(tmp_path: Path, extra: dict[str, str] | None = None) -> Path:
    """Catálogo sintético con las claves obligatorias y `extra`."""
    from messages import REQUIRED_KEYS

    lines = [f'{key}: "texto sintetico {key}"' for key in REQUIRED_KEYS]
    for key, value in (extra or {}).items():
        lines.append(f'{key}: "{value}"')
    path = tmp_path / "catalogo.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _spy_connect():
    calls: list[tuple[tuple, dict]] = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("build_auth no debe abrir conexiones")

    return connect, calls


@pytest.mark.parametrize(
    ("env", "code"),
    [
        pytest.param({}, "missing_database_url", id="nothing"),
        pytest.param(
            {"SESSION_SECRET": GOOD_SECRET}, "missing_database_url", id="no_url"
        ),
        pytest.param(
            {"DATABASE_URL": "", "SESSION_SECRET": GOOD_SECRET},
            "missing_database_url",
            id="empty_url",
        ),
        pytest.param(
            {"DATABASE_URL": "  \t", "SESSION_SECRET": ""},
            "missing_database_url",
            id="blank_url_and_secret",
        ),
        pytest.param(
            {"DATABASE_URL": DB_URL_VALUE}, "missing_session_secret", id="no_secret"
        ),
        pytest.param(
            {"DATABASE_URL": DB_URL_VALUE, "SESSION_SECRET": ""},
            "missing_session_secret",
            id="empty_secret",
        ),
        pytest.param(
            {"DATABASE_URL": DB_URL_VALUE, "SESSION_SECRET": " " * 40},
            "missing_session_secret",
            id="blank_secret",
        ),
        pytest.param(
            {"DATABASE_URL": DB_URL_VALUE, "SESSION_SECRET": "s" * 31},
            "session_secret_invalid",
            id="short_secret",
        ),
    ],
)
def test_24_ca14_build_auth_check_order_and_codes(caplog, env, code):
    """@24 CA14 build_auth informa solo el primer código que falla, devuelve None y no muestra valores."""
    import bootstrap

    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    assert bootstrap.build_auth(env, connect=connect) is None
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [f"bootstrap_failed code={code}"]
    for value in env.values():
        if value.strip():
            assert value not in caplog.text


@pytest.mark.parametrize("variant", ["missing_key", "empty_value"])
def test_24_ca14_build_auth_messages_invalid(tmp_path, caplog, variant):
    """@24 CA14 catálogo de KB_MESSAGES_PATH sin auth_invalid_credentials o vacía → messages_invalid."""
    import bootstrap

    extra = {} if variant == "missing_key" else {"auth_invalid_credentials": ""}
    env = {
        "DATABASE_URL": DB_URL_VALUE,
        "SESSION_SECRET": GOOD_SECRET,
        "KB_MESSAGES_PATH": str(_catalog(tmp_path, extra)),
    }
    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    assert bootstrap.build_auth(env, connect=connect) is None
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [
        "bootstrap_failed code=messages_invalid"
    ]
    assert GOOD_SECRET not in caplog.text and DB_URL_VALUE not in caplog.text


def test_24_ca14_build_auth_ok_without_connecting(tmp_path, caplog):
    """@24 CA14 con todo presente devuelve Auth con el texto del catálogo, sin abrir conexiones; códigos nuevos en BOOTSTRAP_CODES.

    @28 CA10 el catálogo sintético trae también `auth_too_many_attempts` (obligatoria desde @28).
    """
    import auth as auth_mod
    import bootstrap

    assert {
        "missing_database_url",
        "missing_session_secret",
        "session_secret_invalid",
    } <= set(bootstrap.BOOTSTRAP_CODES)

    text = "texto sintetico de credenciales invalidas"
    env = {
        "DATABASE_URL": DB_URL_VALUE,
        "SESSION_SECRET": GOOD_SECRET,
        "KB_MESSAGES_PATH": str(
            _catalog(
                tmp_path,
                {
                    "auth_invalid_credentials": text,
                    "auth_too_many_attempts": "texto sintetico 429",  # @28 CA10
                },
            )
        ),
    }
    connect, calls = _spy_connect()
    caplog.set_level(logging.DEBUG)
    result = bootstrap.build_auth(env, connect=connect)
    assert isinstance(result, auth_mod.Auth)
    assert result.invalid_credentials_message == text
    assert calls == []
    assert not any("bootstrap_failed" in r.getMessage() for r in caplog.records)

    # el largo mínimo se mide sin recortar: 30 caracteres + 2 espacios = 32
    padded = {**env, "SESSION_SECRET": " " + "s" * 30 + " "}
    assert isinstance(bootstrap.build_auth(padded, connect=connect), auth_mod.Auth)
    assert calls == []


def test_24_ca14_build_auth_real_catalog(caplog):
    """@24 CA14 sin KB_MESSAGES_PATH usa el catálogo real: invalid_credentials_message es el texto de D5."""
    import auth as auth_mod
    import bootstrap

    connect, calls = _spy_connect()
    env = {"DATABASE_URL": DB_URL_VALUE, "SESSION_SECRET": GOOD_SECRET}
    result = bootstrap.build_auth(env, connect=connect)
    assert isinstance(result, auth_mod.Auth)
    assert result.invalid_credentials_message == D5_TEXT
    assert calls == []


class _FakeConn:
    def __init__(self) -> None:
        self.closed = False
        self.broken = False


def test_24_ca14_shared_connection():
    """@24 CA14 SharedConnection es perezosa, reutiliza la conexión y reabre con autocommit si está closed o broken."""
    from repos_pg import SharedConnection

    url = "postgresql://sintetica@127.0.0.1:1/x"
    calls: list[tuple[tuple, dict]] = []
    made: list[_FakeConn] = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        conn = _FakeConn()
        made.append(conn)
        return conn

    shared = SharedConnection(url, connect=connect)
    assert calls == []

    c1 = shared()
    assert c1 is made[0]
    assert calls == [((url,), {"autocommit": True})]
    assert shared() is c1
    assert len(calls) == 1

    c1.closed = True
    c2 = shared()
    assert c2 is made[1] and c2 is not c1
    assert len(calls) == 2
    assert shared() is c2

    c2.broken = True
    c3 = shared()
    assert c3 is made[2]
    assert calls == [((url,), {"autocommit": True})] * 3
    assert shared() is c3


def test_24_ca14_message_and_env_example():
    """@24 CA14 clave auth_invalid_credentials con `# @24 CA14` encima y en el subconjunto YAML; .env.example con SESSION_SECRET=."""
    from test_17_chat_screen import _YAML_SUBSET_LINE

    from messages import load_messages

    line = f'auth_invalid_credentials: "{D5_TEXT}"'
    lines = MESSAGES_YAML.read_text(encoding="utf-8").splitlines()
    assert lines.count(line) == 1, "falta la clave exacta en es-CL.yaml"
    idx = lines.index(line)
    above = lines[idx - 1]  # @32 CA11 la etiqueta de @24 puede ir con otras
    assert above.lstrip().startswith("#") and "# @24 CA14" in above, above
    assert _YAML_SUBSET_LINE.match(line)
    assert load_messages(MESSAGES_YAML).get("auth_invalid_credentials") == D5_TEXT

    example = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    idxs = [i for i, ln in enumerate(example) if ln == "SESSION_SECRET="]
    assert len(idxs) == 1, example
    i = idxs[0]
    assert i > 0
    prev = example[i - 1]
    assert prev.lstrip().startswith("#") and "# @24 CA14" in prev, prev
    for ln in example:
        assert not re.match(r"\s*SESSION_SECRET=\S", ln), "SESSION_SECRET con valor"


# --------------------------------------------------------------------------- CA15

DEPS_SET = '{"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}'
DEPS_PREFIX = f"assert deps == {DEPS_SET}"


def test_24_ca15_dependency_and_previous_tests():
    """@24 CA15 argon2-cffi en dependencies con su etiqueta, [tool.uv] intacto, uv.lock y tests previos ajustados."""
    with PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    deps = data["project"]["dependencies"]
    assert deps == ["fastapi", "pyyaml", "httpx", "psycopg[binary]", "argon2-cffi"]

    uv = data["tool"]["uv"]
    assert uv["no-build"] is True
    assert uv["no-build-package"] == []
    assert uv["exclude-newer-package"] == {}
    assert uv["exclude-newer"] == "3 days"

    text = PYPROJECT.read_text(encoding="utf-8").splitlines()
    idx = next(i for i, ln in enumerate(text) if ln.startswith("dependencies"))
    assert text[idx].rstrip().endswith("# @14 CA21 · @23 CA5 · @24 CA15"), text[idx]
    assert text[idx - 1].strip() == "# @04 CA13"

    assert 'name = "argon2-cffi"' in UV_LOCK.read_text(encoding="utf-8").splitlines()

    test_01 = (TESTS_DIR / "test_01_api_base.py").read_text(encoding="utf-8")
    assert any(ln.strip().startswith(DEPS_PREFIX) for ln in test_01.splitlines())
    test_04 = (TESTS_DIR / "test_04_config_messages_fakes.py").read_text(
        encoding="utf-8"
    )
    assert DEPS_SET in test_04 and DEPS_PREFIX in test_04
    test_23 = (TESTS_DIR / "test_23_user_repo.py").read_text(encoding="utf-8")
    assert DEPS_SET in test_23 and DEPS_PREFIX in test_23
    assert '"argon2-cffi",' in test_23

    import test_19_repo_layout as t19

    assert t19.PYPROJECT_SHA256 == hashlib.sha256(PYPROJECT.read_bytes()).hexdigest()


def _risk_row(text: str, risk_id: str) -> list[str]:
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == risk_id:
            return cells
    raise AssertionError(f"fila {risk_id} no encontrada en docs/RISKS.md")


def test_24_ca15_manual_rotation_notice_and_risks():
    """@24 CA15 manual §1 auth.py, §2 SESSION_SECRET sin valor y aviso de rotar, §9 fila @24; RISKS con R-login-ratelimit.

    @28 CA11 R-login-ratelimit puede estar `abierto` o `cerrado (@28, AAAA-MM-DD)`;
    el estado cerrado lo verifica test_28_ca11_message_key_docs_and_risks.
    """
    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")

    s1 = section(manual, "1. Componentes (`server/`)")
    assert "server/auth.py" in s1

    s2 = section(manual, "2. Variables de entorno")
    assert "SESSION_SECRET" in s2
    assert any(
        "SESSION_SECRET" in ln and "access_id" in ln and "rotar" in ln.lower()
        for ln in s2.splitlines()
    ), "falta el aviso de rotación de SESSION_SECRET en §2"
    for ln in manual.splitlines():
        assert not re.search(r"SESSION_SECRET=\S", ln), ln

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    header = [c.strip() for c in rows[0].strip("|").split("|")]
    spec_col = header.index("Spec")
    rows_24 = [
        r
        for r in rows
        if "server/auth.py" in r
        and "@24" in [c.strip() for c in r.strip("|").split("|")][spec_col]
    ]
    assert len(rows_24) == 1, rows

    require_local_doc(RISKS)  # @21 CA10
    cells = _risk_row(RISKS.read_text(encoding="utf-8"), "R-login-ratelimit")
    row = " | ".join(cells)
    assert cells[-1] == "abierto" or re.fullmatch(  # @28 CA11
        r"cerrado \(@28, \d{4}-\d{2}-\d{2}\)", cells[-1]
    ), cells
    assert "se cierra con @28" in row, row
    assert "no se despliega fuera de local sin @28" in row, row
