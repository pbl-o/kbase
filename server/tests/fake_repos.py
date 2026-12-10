"""Dobles en memoria de los repositorios (@23 CA2).

Archivo aparte de `fakes.py` (D5): `test_04_ca12` limita solo los imports de
`fakes.py`. @24 agrega aquí sus dobles y helpers solo para tests.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from repos import DuplicateEmail, User, normalize_email, validate_roles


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
