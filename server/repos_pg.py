"""Repositorios sobre Postgres: usuarios (@23 CA3, CA4), sesiones y auditoría (@24 CA4).

Usa la conexión que entrega `connect()` y nunca la cierra (D4): cada método
trabaja dentro de `with conn.transaction()`. El SQL va en constantes con `%s`
(lo revisa `tests/sql_guard.py`). En producción las tres implementaciones
comparten una `SharedConnection` (@24 CA14) y `Auth` serializa su uso con un lock.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from datetime import datetime

import psycopg
from psycopg import errors

from repos import (
    AuditEvent,
    DuplicateEmail,
    Session,
    User,
    normalize_email,
    validate_audit_event,
    validate_roles,
)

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

# @24 CA4 sesiones y auditoría
INSERT_SESSION = (
    "insert into sessions (id_hash, user_id, created_at, expires_at, "
    "absolute_expires_at, revoked_at, last_seen_at) "
    "values (%s, %s, %s, %s, %s, %s, %s)"
)
SELECT_SESSION = (
    "select id_hash, user_id, created_at, expires_at, absolute_expires_at, "
    "revoked_at, last_seen_at from sessions where id_hash = %s"
)
TOUCH_SESSION = (
    "update sessions set last_seen_at = %s, expires_at = %s where id_hash = %s"
)
REVOKE_SESSION = (
    "update sessions set revoked_at = %s where id_hash = %s and revoked_at is null"
)
SELECT_ACTIVE_SESSIONS = (
    "select id_hash, user_id, created_at, expires_at, absolute_expires_at, "
    "revoked_at, last_seen_at from sessions "
    "where user_id = %s and revoked_at is null "
    "and expires_at > %s and absolute_expires_at > %s "
    "order by last_seen_at asc, id_hash asc"
)
INSERT_AUDIT_EVENT = (
    "insert into audit_events (actor_id, event, target, ip_hash) "
    "values (%s, %s, %s, %s)"
)
# @34 CA9 por id (llave primaria), no por hora; ip_hash no se lee
SELECT_RECENT_AUDIT_EVENTS = (
    "select at, event, actor_id, target from audit_events order by id desc limit %s"
)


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


class PostgresSessionRepo:
    """@24 CA4 implementa SessionRepo sobre la tabla sessions."""

    def __init__(self, connect: Callable[[], psycopg.Connection]) -> None:
        self._connect = connect

    def create(self, session: Session) -> None:
        conn = self._connect()
        with conn.transaction():
            conn.execute(
                INSERT_SESSION,
                (
                    session.id_hash,
                    session.user_id,
                    session.created_at,
                    session.expires_at,
                    session.absolute_expires_at,
                    session.revoked_at,
                    session.last_seen_at,
                ),
            )

    def get(self, id_hash: str) -> Session | None:
        conn = self._connect()
        with conn.transaction():
            row = conn.execute(SELECT_SESSION, (id_hash,)).fetchone()
        return None if row is None else Session(*row)

    def touch(self, id_hash: str, now: datetime, expires_at: datetime) -> None:
        conn = self._connect()
        with conn.transaction():
            conn.execute(TOUCH_SESSION, (now, expires_at, id_hash))

    def revoke(self, id_hash: str, now: datetime) -> None:
        conn = self._connect()
        with conn.transaction():
            conn.execute(REVOKE_SESSION, (now, id_hash))

    def list_active(self, user_id: uuid.UUID, now: datetime) -> list[Session]:
        conn = self._connect()
        with conn.transaction():
            rows = conn.execute(SELECT_ACTIVE_SESSIONS, (user_id, now, now)).fetchall()
        return [Session(*row) for row in rows]


class PostgresAuditRepo:
    """@24 CA4 implementa AuditRepo sobre la tabla audit_events."""

    def __init__(self, connect: Callable[[], psycopg.Connection]) -> None:
        self._connect = connect

    def record(
        self,
        event: str,
        *,
        actor_id: uuid.UUID | None = None,
        target: str | None = None,
        ip_hash: str | None = None,
    ) -> None:
        validate_audit_event(event)
        conn = self._connect()
        with conn.transaction():
            conn.execute(INSERT_AUDIT_EVENT, (actor_id, event, target, ip_hash))

    def list_recent(self, limit: int) -> list[AuditEvent]:
        """@34 CA9 del último insertado al primero."""
        conn = self._connect()
        with conn.transaction():
            rows = conn.execute(SELECT_RECENT_AUDIT_EVENTS, (limit,)).fetchall()
        return [AuditEvent(*row) for row in rows]


class SharedConnection:
    """@24 CA14 una conexión perezosa en autocommit; se reabre si está cerrada o rota (D6).

    No es segura entre hilos por sí sola: `Auth` serializa su uso con un lock.
    """

    def __init__(
        self, url: str, *, connect: Callable[..., psycopg.Connection] = psycopg.connect
    ) -> None:
        self._url = url
        self._connect = connect
        self._conn: psycopg.Connection | None = None

    def __repr__(self) -> str:
        return "SharedConnection()"

    def __call__(self) -> psycopg.Connection:
        conn = self._conn
        if conn is None or conn.closed or conn.broken:
            conn = self._connect(self._url, autocommit=True)
            self._conn = conn
        return conn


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
