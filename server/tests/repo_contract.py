"""Contrato compartido de `UserRepo` (@23 CA2, CA3), `SessionRepo` y `AuditRepo` (@24 CA3, CA4).

No se colecta (sin prefijo `test_`). Lo usan `test_23_user_repo.py` con el doble
en memoria y `tests_integration/test_23_pg_user_repo.py` con Postgres. Solo
importa `repos` y la biblioteca estándar. Emails y hashes son sintéticos.
"""

from __future__ import annotations

import dataclasses
import hashlib
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta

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


# --------------------------------------------------------------------------- @24

# Fechas fijas con zona horaria y segundos enteros (Postgres guarda microsegundos).
T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
IP_HASH_1 = "0123456789abcdef0123456789abcdef"
TARGET_1 = "objetivo-sintetico"


def _hid(label: str) -> str:
    """id_hash sintético (sha256 hex de una etiqueta, nunca un token real)."""
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _session(label: str, user_id: uuid.UUID, **overrides: object):
    from repos import Session

    fields: dict[str, object] = {
        "id_hash": _hid(label),
        "user_id": user_id,
        "created_at": T0 - timedelta(hours=1),
        "expires_at": T0 + timedelta(hours=7),
        "absolute_expires_at": T0 + timedelta(hours=23),
        "revoked_at": None,
        "last_seen_at": T0 - timedelta(minutes=30),
    }
    fields.update(overrides)
    return Session(**fields)


def check_session_repo_contract(
    make_env: Callable[[], tuple[object, uuid.UUID, uuid.UUID]],
) -> None:
    """@24 CA3 CA4 reglas comunes de SessionRepo (doble y Postgres).

    `make_env()` devuelve `(repo, user_a, user_b)`: un repositorio de sesiones
    vacío y los ids de dos usuarios que ya existen (en Postgres, por la FK).
    """
    repo, user_a, user_b = make_env()
    ghost_hash = _hid("no-existe")

    # --- create / get; inexistente → None
    s1 = _session("s1", user_a)
    repo.create(s1)
    assert repo.get(s1.id_hash) == s1
    assert repo.get(ghost_hash) is None

    # --- touch: solo last_seen_at y expires_at
    now = T0
    new_exp = T0 + timedelta(hours=8)
    assert repo.touch(s1.id_hash, now, new_exp) is None
    touched = repo.get(s1.id_hash)
    assert touched == dataclasses.replace(s1, last_seen_at=now, expires_at=new_exp)
    assert touched.created_at == s1.created_at
    assert touched.absolute_expires_at == s1.absolute_expires_at
    assert touched.revoked_at is None

    # --- touch de inexistente: None, sin excepción y sin crear
    assert repo.touch(ghost_hash, now, new_exp) is None
    assert repo.get(ghost_hash) is None

    # --- revoke: fija revoked_at; idempotente; get devuelve la revocada
    first = T0 + timedelta(minutes=1)
    assert repo.revoke(s1.id_hash, first) is None
    revoked = repo.get(s1.id_hash)
    assert revoked is not None, "get debe devolver también las revocadas"
    assert revoked.revoked_at == first
    assert revoked == dataclasses.replace(touched, revoked_at=first)
    assert repo.revoke(s1.id_hash, first + timedelta(minutes=5)) is None
    assert repo.get(s1.id_hash).revoked_at == first

    # --- revoke de inexistente: None, sin excepción y sin crear
    assert repo.revoke(ghost_hash, first) is None
    assert repo.get(ghost_hash) is None

    # --- una sesión creada ya revocada se devuelve tal cual
    s_pre = _session("s-pre-revocada", user_a, revoked_at=T0 - timedelta(minutes=2))
    repo.create(s_pre)
    assert repo.get(s_pre.id_hash) == s_pre

    # --- list_active: filtros y orden (last_seen_at asc, id_hash asc)
    now = T0
    old = _session("a-old", user_a, last_seen_at=T0 - timedelta(minutes=50))
    mid = _session("a-mid", user_a, last_seen_at=T0 - timedelta(minutes=20))
    tie_labels = sorted(["a-tie-x", "a-tie-y"], key=_hid)
    tie_hi = _session(tie_labels[1], user_a, last_seen_at=T0 - timedelta(minutes=10))
    tie_lo = _session(tie_labels[0], user_a, last_seen_at=T0 - timedelta(minutes=10))
    new = _session("a-new", user_a, last_seen_at=T0 - timedelta(minutes=1))
    idle_gone = _session("a-idle", user_a, expires_at=now)  # expires_at == now
    idle_past = _session("a-idle-past", user_a, expires_at=now - timedelta(seconds=1))
    abs_gone = _session(
        "a-abs",
        user_a,
        expires_at=now + timedelta(hours=1),
        absolute_expires_at=now,
    )
    other = _session("b-1", user_b, last_seen_at=T0 - timedelta(minutes=40))
    # se insertan desordenadas para que el orden lo ponga el repositorio
    for s in (new, tie_hi, idle_gone, other, mid, abs_gone, tie_lo, old, idle_past):
        repo.create(s)

    active = repo.list_active(user_a, now)
    assert isinstance(active, list), type(active)
    assert active == [old, mid, tie_lo, tie_hi, new], [s.id_hash for s in active]
    assert repo.list_active(user_b, now) == [other]
    assert repo.list_active(uuid.uuid4(), now) == []


def check_audit_repo_contract(
    make_env: Callable[
        [], tuple[object, Callable[[], list[tuple[object, ...]]], uuid.UUID]
    ],
) -> None:
    """@24 CA3 CA4 reglas comunes de AuditRepo (doble y Postgres).

    `make_env()` devuelve `(repo, read_events, actor_id)`: un repositorio de
    auditoría vacío, una función que lee las filas en orden de inserción como
    `(event, actor_id, target, ip_hash)` y el id de un usuario que ya existe.
    """
    from repos import AUDIT_EVENTS

    repo, read_events, actor = make_env()
    assert read_events() == []

    expected: list[tuple[object, ...]] = []
    for event in AUDIT_EVENTS:
        repo.record(event, actor_id=None, target=None, ip_hash=None)
        expected.append((event, None, None, None))
    repo.record(AUDIT_EVENTS[0], actor_id=actor, target=TARGET_1, ip_hash=IP_HASH_1)
    expected.append((AUDIT_EVENTS[0], actor, TARGET_1, IP_HASH_1))
    repo.record(AUDIT_EVENTS[-1], actor_id=actor, target=None, ip_hash=IP_HASH_1)
    expected.append((AUDIT_EVENTS[-1], actor, None, IP_HASH_1))

    rows = [tuple(r) for r in read_events()]
    assert rows == expected, rows

    # --- evento fuera de AUDIT_EVENTS → ValueError sin el valor y sin fila
    bad = "evento_centinela_desconocido"
    assert bad not in AUDIT_EVENTS
    exc = _raises(
        ValueError,
        lambda: repo.record(bad, actor_id=actor, target=None, ip_hash=None),
    )
    _assert_exception_hides(exc, bad)
    assert [tuple(r) for r in read_events()] == expected


# --------------------------------------------------------------------------- @34


def check_audit_recent_contract(
    make_env: Callable[
        [], tuple[object, uuid.UUID, Callable[[], AbstractContextManager[object]]]
    ],
) -> None:
    """@34 CA9 reglas comunes de AuditRepo.list_recent (doble y Postgres).

    `make_env()` devuelve `(repo, actor_id, same_time)`: un repositorio de
    auditoría vacío, el id de un usuario que ya existe y un administrador de
    contexto dentro del cual todos los eventos quedan con la misma hora.
    """
    from repos import AuditEvent

    fields = [f.name for f in dataclasses.fields(AuditEvent)]
    assert fields == ["at", "event", "actor_id", "target"], fields
    assert AuditEvent.__dataclass_params__.frozen is True

    repo, actor, same_time = make_env()
    assert repo.list_recent(5) == []

    def rows(limit: int) -> list[tuple[object, ...]]:
        found = repo.list_recent(limit)
        assert isinstance(found, list), type(found)
        for item in found:
            assert isinstance(item, AuditEvent), type(item)
            assert isinstance(item.at, datetime), type(item.at)
            assert item.at.utcoffset() is not None, "at sin zona horaria"
            assert IP_HASH_1 not in repr(item)
        return [(i.event, i.actor_id, i.target) for i in found]

    # --- dos eventos con la misma hora conservan el orden de inserción
    with same_time():
        repo.record("login_ok", actor_id=actor, target=None, ip_hash=IP_HASH_1)
        repo.record("access_denied", actor_id=actor, target=TARGET_1, ip_hash=None)
    tied = repo.list_recent(5)
    assert len(tied) == 2, tied
    assert tied[0].at == tied[1].at, "same_time() no dio la misma hora"
    oldest_first: list[tuple[object, ...]] = [
        ("login_ok", actor, None),
        ("access_denied", actor, TARGET_1),
    ]
    assert rows(5) == oldest_first[::-1]

    # --- actor nulo y más filas: del último insertado al primero, hasta `limit`
    repo.record("login_failed", actor_id=None, target=None, ip_hash=IP_HASH_1)
    repo.record("admin_view", actor_id=actor, target=TARGET_1, ip_hash=IP_HASH_1)
    oldest_first += [("login_failed", None, None), ("admin_view", actor, TARGET_1)]
    newest_first = oldest_first[::-1]
    for limit in (1, 2, 3, 4, 200):
        assert rows(limit) == newest_first[:limit], limit
