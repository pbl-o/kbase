"""Dobles en memoria de los repositorios (@23 CA2).

Archivo aparte de `fakes.py` (D5): `test_04_ca12` limita solo los imports de
`fakes.py`. @24 CA3 CA8 CA11 agrega los dobles de sesiones y auditoría, y
los helpers `disable`/`delete` (solo tests, fuera de `UserRepo`, D9). @34 CA9
agrega la hora y `list_recent` al doble de auditoría.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from repos import (
    AuditEvent,
    DuplicateEmail,
    Session,
    User,
    is_active,
    normalize_email,
    validate_audit_event,
    validate_roles,
)


class InMemoryUserRepo:
    """@23 CA2 implementa UserRepo sin base de datos; reloj inyectable."""

    def __init__(self, *, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._by_id: dict[uuid.UUID, User] = {}

    def create(self, email: str, password_hash: str, roles: Iterable[str]) -> User:
        wanted = validate_roles(roles)
        normalized = normalize_email(email)
        if self.get_by_email(normalized) is not None:
            raise DuplicateEmail("email already registered")
        user = User(
            id=uuid.uuid4(),
            email=normalized,
            password_hash=password_hash,
            created_at=self._now(),
            disabled_at=None,
            roles=wanted,
        )
        self._by_id[user.id] = user
        return user

    def get_by_email(self, email: str) -> User | None:
        normalized = normalize_email(email)
        return next((u for u in self._by_id.values() if u.email == normalized), None)

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._by_id.get(user_id)

    def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        user = self._by_id.get(user_id)
        if user is not None:
            self._by_id[user_id] = dataclasses.replace(
                user, password_hash=password_hash
            )

    def disable(self, user_id: uuid.UUID, at: datetime) -> None:
        """@24 CA8 solo tests (fuera de UserRepo, D9): fija disabled_at; inexistente: no-op."""
        user = self._by_id.get(user_id)
        if user is not None:
            self._by_id[user_id] = dataclasses.replace(user, disabled_at=at)

    def delete(self, user_id: uuid.UUID) -> None:
        """@24 CA11 solo tests (fuera de UserRepo, D9): quita el usuario; inexistente: no-op."""
        self._by_id.pop(user_id, None)


class InMemorySessionRepo:
    """@24 CA3 implementa SessionRepo sin base de datos."""

    def __init__(self) -> None:
        self._by_hash: dict[str, Session] = {}

    def create(self, session: Session) -> None:
        if session.id_hash in self._by_hash:
            raise ValueError("duplicate session")
        self._by_hash[session.id_hash] = session

    def get(self, id_hash: str) -> Session | None:
        return self._by_hash.get(id_hash)

    def touch(self, id_hash: str, now: datetime, expires_at: datetime) -> None:
        session = self._by_hash.get(id_hash)
        if session is not None:
            self._by_hash[id_hash] = dataclasses.replace(
                session, last_seen_at=now, expires_at=expires_at
            )

    def revoke(self, id_hash: str, now: datetime) -> None:
        session = self._by_hash.get(id_hash)
        if session is not None and session.revoked_at is None:
            self._by_hash[id_hash] = dataclasses.replace(session, revoked_at=now)

    def list_active(self, user_id: uuid.UUID, now: datetime) -> list[Session]:
        active = [
            s
            for s in self._by_hash.values()
            if s.user_id == user_id and is_active(s, now)
        ]
        return sorted(active, key=lambda s: (s.last_seen_at, s.id_hash))


class InMemoryAuditRepo:
    """@24 CA3 implementa AuditRepo; read_events() devuelve (event, actor_id, target, ip_hash).

    @34 CA9 guarda también la hora de cada evento (reloj inyectable) para `list_recent`.
    """

    def __init__(self, *, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._events: list[tuple[str, uuid.UUID | None, str | None, str | None]] = []
        self._times: list[datetime] = []  # una hora por evento, en el mismo orden

    def record(
        self,
        event: str,
        *,
        actor_id: uuid.UUID | None = None,
        target: str | None = None,
        ip_hash: str | None = None,
    ) -> None:
        validate_audit_event(event)
        self._events.append((event, actor_id, target, ip_hash))
        self._times.append(self._now())

    def list_recent(self, limit: int) -> list[AuditEvent]:
        """@34 CA9 del último insertado al primero (no por hora), sin ip_hash."""
        rows = list(zip(self._times, self._events, strict=True))[::-1][:limit]
        return [
            AuditEvent(at=at, event=event, actor_id=actor_id, target=target)
            for at, (event, actor_id, target, _ip_hash) in rows
        ]

    def read_events(self) -> list[tuple[str, uuid.UUID | None, str | None, str | None]]:
        return list(self._events)
