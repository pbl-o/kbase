"""Repositorios de usuarios (@23 CA1, CA2), sesiones y auditoría (@24 CA2): tipos y protocolos.

Sin psycopg: la versión Postgres vive en `repos_pg.py` y el doble en memoria en
`tests/fake_repos.py`. Los dos cumplen el mismo contrato
(`tests/repo_contract.py`).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

# @23 CA1 solo Admin y User en la Beta 2.0
ROLES: tuple[str, ...] = ("admin", "user")


class DuplicateEmail(Exception):
    """@23 CA2 ya existe una cuenta con ese email (normalizado). El mensaje no lleva el email."""


class UnknownRole(Exception):
    """@23 CA2 algún rol no está en ROLES. El mensaje no lleva datos de la cuenta."""


def normalize_email(email: str) -> str:
    """@23 CA1 strip().lower(): solo para la unicidad; no valida ni sanitiza."""
    return email.strip().lower()


@dataclass(frozen=True)
class User:
    """@23 CA1 cuenta guardada; el hash no aparece en repr ni en str."""

    id: uuid.UUID
    email: str
    password_hash: str = field(repr=False)
    created_at: datetime
    disabled_at: datetime | None
    roles: frozenset[str]


class UserRepo(Protocol):
    """@23 CA1 CA2 operaciones sobre cuentas (doble en memoria y Postgres)."""

    def create(self, email: str, password_hash: str, roles: Iterable[str]) -> User: ...

    def get_by_email(self, email: str) -> User | None: ...

    def get_by_id(self, user_id: uuid.UUID) -> User | None: ...

    def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        """Con un id inexistente no hace nada (D2)."""


def validate_roles(roles: Iterable[str]) -> frozenset[str]:
    """@23 CA2 orden común: vacío → ValueError; fuera de ROLES → UnknownRole."""
    wanted = frozenset(roles)
    if not wanted:
        raise ValueError("roles must not be empty")
    if not wanted <= frozenset(ROLES):
        raise UnknownRole("unknown role")
    return wanted


# @24 CA2 eventos de auditoría; @26, @28 y @30 agregan los suyos
AUDIT_EVENTS: tuple[str, ...] = (
    "login_ok",
    "login_failed",
    "logout",
    "session_evicted",
    "user_created",  # @26 CA4
    "login_throttled",  # @28 CA8
    "access_denied",  # @30 CA4 CA12
    "admin_view",  # @30 CA4 CA12
)


@dataclass(frozen=True)
class Session:
    """@24 CA2 sesión guardada; `id_hash` es el sha256 del token, nunca el token."""

    id_hash: str
    user_id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    absolute_expires_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime


class SessionRepo(Protocol):
    """@24 CA2 CA3 operaciones sobre sesiones (doble en memoria y Postgres)."""

    def create(self, session: Session) -> None: ...

    def get(self, id_hash: str) -> Session | None:
        """Incluye las revocadas; quien las rechaza es Auth.resolve."""

    def touch(self, id_hash: str, now: datetime, expires_at: datetime) -> None:
        """Fija last_seen_at y expires_at; inexistente: no hace nada."""

    def revoke(self, id_hash: str, now: datetime) -> None:
        """Idempotente (conserva el primer revoked_at); inexistente: no hace nada."""

    def list_active(self, user_id: uuid.UUID, now: datetime) -> list[Session]:
        """No revocadas ni vencidas, por last_seen_at y luego id_hash ascendente."""


@dataclass(frozen=True)
class AuditEvent:
    """@34 CA9 evento leído; sin `ip_hash`, que no se lee de la base."""

    at: datetime
    event: str
    actor_id: uuid.UUID | None
    target: str | None


class AuditRepo(Protocol):
    """@24 CA2 CA3 registro de eventos; `event` debe estar en AUDIT_EVENTS."""

    def record(
        self,
        event: str,
        *,
        actor_id: uuid.UUID | None,
        target: str | None,
        ip_hash: str | None,
    ) -> None: ...

    def list_recent(self, limit: int) -> list[AuditEvent]:
        """@34 CA9 a lo más `limit` eventos, del último insertado al primero."""


def validate_audit_event(event: str) -> str:
    """@24 CA3 evento fuera de AUDIT_EVENTS → ValueError sin el valor recibido."""
    if event not in AUDIT_EVENTS:
        raise ValueError("unknown audit event")
    return event


def is_active(session: Session, now: datetime) -> bool:
    """@24 CA3 no revocada y antes de los dos vencimientos."""
    return (
        session.revoked_at is None
        and session.expires_at > now
        and session.absolute_expires_at > now
    )
