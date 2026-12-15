"""Tests de integración de @34 contra el Postgres local (`make test-integration`).

Plan: docs/plans/specs/beta-2-0/34-lectura-auditoria-admin.md (CA9).
Fuera de `make test`: necesitan `KB_TEST_DATABASE_URL` y `make db-up`. Cada test
trabaja solo en su esquema `test_<hex>` (fixture `pg_conn` de @23); los datos son
sintéticos.
"""

from __future__ import annotations

from repos_pg import PostgresAuditRepo, PostgresUserRepo
from tests.repo_contract import check_audit_recent_contract


def _env(conn):
    """Auditoría vacía y un usuario que ya existe (por la llave foránea)."""
    users = PostgresUserRepo(connect=lambda: conn)
    ana = users.create("ana@example.test", "hash-sintetico-a", ["user"])
    return PostgresAuditRepo(connect=lambda: conn), ana.id


def test_34_ca9_postgres_recent_contract(pg_conn):
    """@34 CA9 PostgresAuditRepo.list_recent cumple el contrato del doble; la conexión sigue abierta."""

    def make_env():
        repo, actor = _env(pg_conn)
        # now() es la hora de inicio de la transacción: misma hora dentro de una sola
        return repo, actor, pg_conn.transaction

    check_audit_recent_contract(make_env)
    assert pg_conn.closed is False


def test_34_ca9_deleted_user_row_is_kept(pg_conn):
    """@34 CA9 borrar el usuario deja actor_id en None y la fila se sigue listando."""
    repo, actor = _env(pg_conn)
    target = "/v1/admin/traces"
    repo.record("admin_view", actor_id=actor, target=target, ip_hash=None)
    (before,) = repo.list_recent(5)
    assert before.actor_id == actor

    pg_conn.execute("delete from users where id = %s", (actor,))

    (after,) = repo.list_recent(5)
    assert after.actor_id is None
    assert (after.at, after.event, after.target) == (before.at, "admin_view", target)
