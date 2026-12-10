"""Contrato compartido de `UserRepo` (@23 CA2, CA3).

No se colecta (sin prefijo `test_`). Lo usan `test_23_user_repo.py` con el doble
en memoria y `tests_integration/test_23_pg_user_repo.py` con Postgres. Solo
importa `repos` y la biblioteca estándar. Emails y hashes son sintéticos.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable
from datetime import datetime

from repos import ROLES, DuplicateEmail, UnknownRole, User, UserRepo

HASH_1 = "hash-sintetico-1$c0ntrato"
HASH_2 = "hash-sintetico-2$c0ntrato"
HASH_NEW = "hash-sintetico-nuevo$c0ntrato"


def _assert_exception_hides(exc: BaseException, *secrets: str) -> None:
    """@23 CA2 ningún mensaje de excepción contiene el email ni el hash."""
    texts = (str(exc), repr(exc), *(str(a) for a in exc.args))
    for secret in secrets:
        for text in texts:
            assert secret not in text, type(exc).__name__
            assert secret.strip().lower() not in text.lower(), type(exc).__name__


def _raises(exc_type: type[BaseException], fn: Callable[[], object]) -> BaseException:
    try:
        fn()
    except exc_type as exc:
        return exc
    raise AssertionError(f"se esperaba {exc_type.__name__}")


def _check_user_shape(user: User, email: str, password_hash: str) -> None:
    assert isinstance(user, User), type(user)
    assert isinstance(user.id, uuid.UUID), type(user.id)
    assert user.id.version == 4, user.id.version
    assert user.email == email, user.email
    assert user.password_hash == password_hash
    assert isinstance(user.created_at, datetime), type(user.created_at)
    assert user.created_at.tzinfo is not None
    assert user.created_at.utcoffset() is not None
    assert user.disabled_at is None
    assert isinstance(user.roles, frozenset), type(user.roles)
    assert password_hash not in repr(user)
    assert password_hash not in str(user)


def check_user_repo_contract(make_repo: Callable[[], UserRepo]) -> None:
    """@23 CA2 CA3 reglas comunes del repositorio de usuarios (doble y Postgres)."""
    # --- create: tipos, email normalizado, roles repetidos una sola vez
    repo = make_repo()
    ana = repo.create("  Ana@Example.TEST ", HASH_1, ["user", "user"])
    _check_user_shape(ana, "ana@example.test", HASH_1)
    assert ana.roles == frozenset({"user"}), ana.roles

    # --- búsquedas con otra combinación de mayúsculas y espacios
    assert repo.get_by_email("ANA@example.test  ") == ana
    assert repo.get_by_email("ana@example.test") == ana
    assert repo.get_by_id(ana.id) == ana

    # --- inexistentes → None
    assert repo.get_by_email("nadie@example.test") is None
    assert repo.get_by_id(uuid.uuid4()) is None

    # --- todos los roles de ROLES se aceptan; ids distintos
    boss = repo.create("Boss@Example.test", HASH_2, list(ROLES))
    _check_user_shape(boss, "boss@example.test", HASH_2)
    assert boss.roles == frozenset(ROLES), boss.roles
    assert boss.id != ana.id

    # --- email repetido (otras mayúsculas y espacios) → DuplicateEmail
    exc = _raises(
        DuplicateEmail, lambda: repo.create(" ANA@example.test ", HASH_2, ["admin"])
    )
    _assert_exception_hides(exc, "ana@example.test", HASH_2)
    assert repo.get_by_email("ana@example.test") == ana

    # --- rol fuera de ROLES → UnknownRole y nada guardado
    exc = _raises(UnknownRole, lambda: repo.create("b@example.test", HASH_1, ["owner"]))
    _assert_exception_hides(exc, "b@example.test", HASH_1)
    assert repo.get_by_email("b@example.test") is None

    exc = _raises(
        UnknownRole, lambda: repo.create("mix@example.test", HASH_1, ["user", "owner"])
    )
    _assert_exception_hides(exc, "mix@example.test", HASH_1)
    assert repo.get_by_email("mix@example.test") is None

    # --- roles vacío → ValueError sin crear
    exc = _raises(ValueError, lambda: repo.create("c@example.test", HASH_1, []))
    _assert_exception_hides(exc, "c@example.test", HASH_1)
    assert repo.get_by_email("c@example.test") is None

    # --- update_password_hash: mismo User salvo el hash
    assert repo.update_password_hash(ana.id, HASH_NEW) is None
    updated = repo.get_by_id(ana.id)
    assert updated == dataclasses.replace(ana, password_hash=HASH_NEW)
    assert repo.get_by_email("ana@example.test") == updated
    assert repo.get_by_id(boss.id) == boss

    # --- update_password_hash con id inexistente: None, sin crear ni cambiar
    ghost = uuid.uuid4()
    assert repo.update_password_hash(ghost, "h") is None
    assert repo.get_by_id(ghost) is None
    assert repo.get_by_id(ana.id) == updated
    assert repo.get_by_id(boss.id) == boss

    # --- make_repo entrega un repositorio vacío nuevo en cada llamada
    fresh = make_repo()
    assert fresh.get_by_email("ana@example.test") is None
    assert fresh.get_by_email("boss@example.test") is None
    again = fresh.create("ana@example.test", HASH_1, ["user"])
    _check_user_shape(again, "ana@example.test", HASH_1)
