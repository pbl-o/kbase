"""Tests de integración de @23 contra el Postgres local (`make test-integration`).

Plan: docs/plans/specs/beta-2-0/23-repositorio-usuarios.md.
Fuera de `make test`: necesitan `KB_TEST_DATABASE_URL` y `make db-up`. Cada test trabaja solo en su esquema
`test_<hex>` (fixture `pg_conn`); emails y hashes son sintéticos.
"""

from __future__ import annotations

import os
import re

import pytest
from conftest import open_test_connection, require_test_database_url, temp_schema

from repos import UnknownRole
from repos_pg import PostgresUserRepo
from tests.repo_contract import check_user_repo_contract

SCHEMA_RE = re.compile(r"^test_[0-9a-f]{32}$")


def _reset(conn) -> None:
    conn.execute("delete from user_roles")
    conn.execute("delete from users")


# --------------------------------------------------------------------------- CA3


def test_23_ca3_postgres_user_repo_contract(pg_conn):
    """@23 CA3 PostgresUserRepo pasa el mismo contrato que el doble en memoria."""

    def make_repo():
        _reset(pg_conn)
        return PostgresUserRepo(connect=lambda: pg_conn)

    check_user_repo_contract(make_repo)
    assert pg_conn.closed is False


def test_23_ca3_create_is_atomic_and_keeps_connection_open(pg_conn):
    """@23 CA3 UnknownRole no deja fila, email normalizado en la tabla y la conexión sigue abierta."""
    _reset(pg_conn)
    repo = PostgresUserRepo(connect=lambda: pg_conn)

    with pytest.raises(UnknownRole):
        repo.create("Owner@Example.test", "hash-sintetico", ["user", "owner"])
    assert pg_conn.closed is False
    count = pg_conn.execute(
        "select count(*) from users where email = %s", ("owner@example.test",)
    ).fetchone()[0]
    assert count == 0
    assert pg_conn.execute("select count(*) from user_roles").fetchone()[0] == 0

    user = repo.create("  Ana@Example.TEST ", "hash-sintetico", ["user"])
    assert pg_conn.closed is False
    stored = pg_conn.execute(
        "select email from users where id = %s", (user.id,)
    ).fetchone()[0]
    assert stored == "ana@example.test"

    assert repo.get_by_email("ANA@example.test") == user
    assert pg_conn.closed is False
    assert repo.get_by_id(user.id) == user
    assert pg_conn.closed is False
    assert repo.update_password_hash(user.id, "hash-sintetico-2") is None
    assert pg_conn.closed is False


# --------------------------------------------------------------------------- CA6


def test_23_ca6_pg_conn_isolated_schema(pg_conn):
    """@23 CA6 pg_conn: autocommit, esquema test_<hex> con roles/users/user_roles, roles admin y user, users vacía."""
    assert pg_conn.autocommit is True
    schema = pg_conn.execute("select current_schema()").fetchone()[0]
    assert SCHEMA_RE.match(schema or ""), schema

    tables = {
        row[0]
        for row in pg_conn.execute(
            "select table_name from information_schema.tables where table_schema = %s",
            (schema,),
        ).fetchall()
    }
    assert {"roles", "users", "user_roles"} <= tables, tables

    names = [
        row[0]
        for row in pg_conn.execute("select name from roles order by name").fetchall()
    ]
    assert names == ["admin", "user"], names
    assert pg_conn.execute("select count(*) from users").fetchone()[0] == 0


def test_23_ca6_temp_schema_dropped_on_exit():
    """@23 CA6 al salir de temp_schema el esquema ya no aparece en information_schema.schemata."""
    conn = open_test_connection(require_test_database_url(os.environ))
    try:
        query = (
            "select count(*) from information_schema.schemata where schema_name = %s"
        )
        with temp_schema(conn) as name:
            assert SCHEMA_RE.match(name), name
            assert conn.execute(query, (name,)).fetchone()[0] == 1
        assert conn.execute(query, (name,)).fetchone()[0] == 0
    finally:
        conn.close()
