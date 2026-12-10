"""Repositorio de usuarios sobre Postgres (@23 CA3, CA4).

Usa la conexión que entrega `connect()` y nunca la cierra (D4): cada método
trabaja dentro de `with conn.transaction()`. El SQL va en constantes con `%s`
(lo revisa `tests/sql_guard.py`). Cómo se abre y comparte la conexión en
producción lo decide @24.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable

import psycopg
from psycopg import errors

from repos import DuplicateEmail, User, normalize_email, validate_roles

INSERT_USER = (
    "insert into users (id, email, password_hash) values (%s, %s, %s) "
    "returning created_at"
)
INSERT_ROLE = "insert into user_roles (user_id, role) values (%s, %s)"
SELECT_BY_EMAIL = (
    "select u.id, u.email, u.password_hash, u.created_at, u.disabled_at, "
    "array_remove(array_agg(r.role), null) "
    "from users u left join user_roles r on r.user_id = u.id "
    "where u.email = %s group by u.id"
)
SELECT_BY_ID = (
    "select u.id, u.email, u.password_hash, u.created_at, u.disabled_at, "
    "array_remove(array_agg(r.role), null) "
    "from users u left join user_roles r on r.user_id = u.id "
    "where u.id = %s group by u.id"
)
UPDATE_PASSWORD_HASH = "update users set password_hash = %s where id = %s"


class PostgresUserRepo:
    """@23 CA3 implementa UserRepo sobre las tablas users y user_roles."""

    def __init__(self, connect: Callable[[], psycopg.Connection]) -> None:
        self._connect = connect

    def create(self, email: str, password_hash: str, roles: Iterable[str]) -> User:
        wanted = validate_roles(roles)
        normalized = normalize_email(email)
        user_id = uuid.uuid4()
        conn = self._connect()
        try:
            with conn.transaction():
                row = conn.execute(
                    INSERT_USER, (user_id, normalized, password_hash)
                ).fetchone()
                for role in sorted(wanted):
                    conn.execute(INSERT_ROLE, (user_id, role))
        except errors.UniqueViolation:
            # from None: el error de Postgres repite el email en su detalle
            raise DuplicateEmail("email already registered") from None
        return User(
            id=user_id,
            email=normalized,
            password_hash=password_hash,
            created_at=row[0],
            disabled_at=None,
            roles=wanted,
        )

    def get_by_email(self, email: str) -> User | None:
        conn = self._connect()
        with conn.transaction():
            row = conn.execute(SELECT_BY_EMAIL, (normalize_email(email),)).fetchone()
        return _to_user(row)

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        conn = self._connect()
        with conn.transaction():
            row = conn.execute(SELECT_BY_ID, (user_id,)).fetchone()
        return _to_user(row)

    def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        conn = self._connect()
        with conn.transaction():
            conn.execute(UPDATE_PASSWORD_HASH, (password_hash, user_id))


def _to_user(row: tuple | None) -> User | None:
    if row is None:
        return None
    user_id, email, password_hash, created_at, disabled_at, roles = row
    return User(
        id=user_id,
        email=email,
        password_hash=password_hash,
        created_at=created_at,
        disabled_at=disabled_at,
        roles=frozenset(roles or ()),
    )
