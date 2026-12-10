"""Tests de integración de @24 contra el Postgres local (`make test-integration`).

Plan: docs/plans/specs/beta-2-0/24-login-sesiones.md.
Fuera de `make test`: necesitan `KB_TEST_DATABASE_URL` y `make db-up`. Cada test
trabaja solo en su esquema `test_<hex>` (fixture `pg_conn` de @23, cuyo
`temp_schema` ya ejecuta todo `deploy/initdb/`); emails, hashes e ids de sesión
son sintéticos.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from repos_pg import PostgresUserRepo
from tests.repo_contract import (
    check_audit_repo_contract,
    check_session_repo_contract,
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _reset(conn) -> None:
    conn.execute("delete from audit_events")
    conn.execute("delete from sessions")
    conn.execute("delete from user_roles")
    conn.execute("delete from users")


def _two_users(conn):
    users = PostgresUserRepo(connect=lambda: conn)
    a = users.create("ana@example.test", "hash-sintetico-a", ["user"])
    b = users.create("beto@example.test", "hash-sintetico-b", ["user"])
    return users, a, b


def _read_events(conn):
    return [
        tuple(row)
        for row in conn.execute(
            "select event, actor_id, target, ip_hash from audit_events order by id"
        ).fetchall()
    ]


# --------------------------------------------------------------------------- CA4


def test_24_ca4_postgres_session_audit_contracts(pg_conn):
    """@24 CA4 PostgresSessionRepo y PostgresAuditRepo pasan los contratos de CA3; tablas presentes; conexión abierta."""
    from repos_pg import PostgresAuditRepo, PostgresSessionRepo

    schema = pg_conn.execute("select current_schema()").fetchone()[0]
    tables = {
        row[0]
        for row in pg_conn.execute(
            "select table_name from information_schema.tables where table_schema = %s",
            (schema,),
        ).fetchall()
    }
    assert {"sessions", "audit_events"} <= tables, tables

    def make_session_env():
        _reset(pg_conn)
        _, a, b = _two_users(pg_conn)
        return PostgresSessionRepo(connect=lambda: pg_conn), a.id, b.id

    def make_audit_env():
        _reset(pg_conn)
        _, a, _ = _two_users(pg_conn)
        repo = PostgresAuditRepo(connect=lambda: pg_conn)
        return repo, lambda: _read_events(pg_conn), a.id

    check_session_repo_contract(make_session_env)
    assert pg_conn.closed is False
    check_audit_repo_contract(make_audit_env)
    assert pg_conn.closed is False


def test_24_ca4_cascade_and_set_null(pg_conn):
    """@24 CA4 borrar un usuario borra sus sesiones (cascade) y deja actor_id nulo en su auditoría (set null)."""
    from repos import AUDIT_EVENTS, Session
    from repos_pg import PostgresAuditRepo, PostgresSessionRepo

    _reset(pg_conn)
    _, a, b = _two_users(pg_conn)
    sessions = PostgresSessionRepo(connect=lambda: pg_conn)
    audit = PostgresAuditRepo(connect=lambda: pg_conn)

    def make(label, user_id):
        return Session(
            id_hash=hashlib.sha256(label.encode("utf-8")).hexdigest(),
            user_id=user_id,
            created_at=T0,
            expires_at=T0 + timedelta(hours=8),
            absolute_expires_at=T0 + timedelta(hours=24),
            revoked_at=None,
            last_seen_at=T0,
        )

    sa = make("sesion-a", a.id)
    sb = make("sesion-b", b.id)
    sessions.create(sa)
    sessions.create(sb)
    audit.record(AUDIT_EVENTS[0], actor_id=a.id, target=None, ip_hash=None)
    audit.record(AUDIT_EVENTS[0], actor_id=b.id, target=None, ip_hash=None)

    pg_conn.execute("delete from users where id = %s", (a.id,))

    assert sessions.get(sa.id_hash) is None
    assert sessions.get(sb.id_hash) == sb
    count = pg_conn.execute(
        "select count(*) from sessions where user_id = %s", (a.id,)
    ).fetchone()[0]
    assert count == 0
    assert _read_events(pg_conn) == [
        (AUDIT_EVENTS[0], None, None, None),
        (AUDIT_EVENTS[0], b.id, None, None),
    ]
    assert pg_conn.closed is False
