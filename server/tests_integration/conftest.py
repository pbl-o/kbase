"""Fixtures de integración contra el Postgres local (@23 CA6).

Solo los usa `make test-integration` (fuera de `make test`). Cada test trabaja en
un esquema propio `test_<hex>` con las tablas de `deploy/initdb/*.sql`, que se
borra al terminar. Nunca se muestra la URL de conexión ni su contraseña.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from messages import load_messages

# @23 CA6 todos los SQL de inicio, en orden de nombre (0001_…, 0002_…)
INITDB_DIR = Path(__file__).resolve().parents[2] / "deploy" / "initdb"
MESSAGES_YAML = Path(__file__).resolve().parents[1] / "messages" / "es-CL.yaml"
TEST_DB_ENV = "KB_TEST_DATABASE_URL"


def require_test_database_url(env: Mapping[str, str]) -> str:
    """@23 CA6 devuelve KB_TEST_DATABASE_URL o falla con el texto del catálogo (sin el valor)."""
    value = env.get(TEST_DB_ENV, "")
    if value.strip() == "":
        message = load_messages(MESSAGES_YAML).get("integration_missing_test_db_url")
        pytest.fail(message, pytrace=False)
    return value


def open_test_connection(
    url: str, *, connect: Callable[..., psycopg.Connection] = psycopg.connect
) -> psycopg.Connection:
    """@23 CA6 abre la conexión en autocommit; cualquier error sale como test_db_connect_failed."""
    try:
        return connect(url, autocommit=True)
    except Exception:  # noqa: BLE001 - any connect error may carry the URL (CA6)
        # from None: ni el mensaje ni la cadena de excepciones llevan la URL
        raise pytest.fail.Exception("test_db_connect_failed", pytrace=False) from None


@contextmanager
def temp_schema(conn: psycopg.Connection) -> Iterator[str]:
    """@23 CA6 crea test_<hex>, fija search_path, corre deploy/initdb/*.sql y lo borra al salir."""
    name = f"test_{uuid.uuid4().hex}"
    conn.execute(sql.SQL("create schema {}").format(sql.Identifier(name)))
    try:
        conn.execute(sql.SQL("set search_path to {}").format(sql.Identifier(name)))
        for path in sorted(INITDB_DIR.glob("*.sql")):
            init_sql = path.read_text(encoding="utf-8")
            conn.execute(init_sql)
        yield name
    finally:
        conn.execute(sql.SQL("drop schema {} cascade").format(sql.Identifier(name)))


@pytest.fixture
def pg_conn() -> Iterator[psycopg.Connection]:
    """@23 CA6 conexión autocommit dentro de un esquema temporal propio."""
    conn = open_test_connection(require_test_database_url(os.environ))
    try:
        with temp_schema(conn):
            yield conn
    finally:
        conn.close()
