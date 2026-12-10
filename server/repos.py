"""Repositorio de usuarios: tipos y protocolo (@23 CA1, CA2).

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
