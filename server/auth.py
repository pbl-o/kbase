"""Sesiones y contraseñas: lógica de login sin HTTP (@24 CA5-CA13).

Las rutas HTTP, la cookie y `Origin` son de @25. Aquí no hay red ni base de
datos: `Auth` recibe los repositorios (Postgres en producción, dobles en tests).
Nunca se guardan ni registran el token, la contraseña, el email, la IP en claro
ni `SESSION_SECRET`; los logs llevan solo `auth_failed op=<op>`.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast

from argon2 import PasswordHasher

from ratelimit import IPNetwork, LoginLimiter, parse_trusted_proxies
from repos import (
    AuditRepo,
    Session,
    SessionRepo,
    UserRepo,
    normalize_email,
    validate_audit_event,
)

LOGGER = logging.getLogger("auth")

SESSION_COOKIE = "kb_session"  # @25 nombre de la cookie de sesión
SESSION_IDLE_TTL = timedelta(hours=8)  # @24 CA7 CA11 D1
SESSION_ABSOLUTE_TTL = timedelta(hours=24)  # @24 CA7 CA11 D1
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)  # @24 CA11
MAX_ACTIVE_SESSIONS = 20  # @24 CA10 D4
MAX_EMAIL_CHARS = 254  # @24 CA8
MAX_PASSWORD_CHARS = 1024  # @24 CA8
MIN_SESSION_SECRET_CHARS = 32  # @24 CA14
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")  # @24 CA6 CA11

_HASHER = PasswordHasher()  # argon2id con los parámetros por defecto de argon2-cffi


@dataclass(frozen=True)
class CurrentUser:
    """@24 CA7 usuario de la sesión; los roles salen solo de UserRepo."""

    user_id: uuid.UUID
    access_id: str
    roles: frozenset[str]


@dataclass(frozen=True)
class AuditEntry:
    """@34 CA4 CA10 evento de auditoría fuera de Auth: con access_id, nunca el UUID."""

    at: datetime
    event: str
    access_id: str | None
    target: str | None


class InvalidLogin(Exception):
    """@24 CA8 email o contraseña con tipo, vacío o largo inválido (422 en @25)."""


class AuthUnavailable(Exception):
    """@24 CA13 falló un repositorio; el mensaje es solo el código."""


class LoginThrottled(Exception):
    """@28 CA6 cuenta o IP bloqueadas; `retry_after` en segundos (≥ 1)."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("too_many_attempts")
        self.retry_after = retry_after


# --------------------------------------------------------------------------- CA5


def hash_password(password: str) -> str:
    """@24 CA5 hash argon2id con sal aleatoria."""
    return _HASHER.hash(password)


def verify_password(stored_hash: str, password: str) -> tuple[bool, str | None]:
    """@24 CA5 (ok, nuevo_hash); nuevo_hash solo si el guardado usa otros parámetros."""
    try:
        _HASHER.verify(stored_hash, password)
    except Exception:  # noqa: BLE001 - no calza, corrupto o vacío: nunca excepción (CA5)
        return False, None
    if _HASHER.check_needs_rehash(stored_hash):
        return True, _HASHER.hash(password)
    return True, None


# --------------------------------------------------------------------------- CA6


def new_session_token() -> str:
    """@24 CA6 token aleatorio de 256 bits, URL-safe (43 caracteres)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """@24 CA6 sha256 hex del token: es lo único que se guarda."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hmac32(secret: str, message: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:32]


def derive_access_id(secret: str, user_id: uuid.UUID) -> str:
    """@24 CA6 id de acceso anónimo y estable (32 hex) para trazas y vacíos."""
    return _hmac32(secret, "access:" + str(user_id))


def hash_ip(secret: str, ip: str | None) -> str | None:
    """@24 CA6 IP con HMAC (32 hex); None si no hay IP."""
    if not ip:
        return None
    return _hmac32(secret, "ip:" + ip)


def account_key(secret: str, email: str) -> str:
    """@28 CA8 D6 clave del limitador por cuenta: HMAC del email normalizado (32 hex)."""
    return _hmac32(secret, "acct:" + normalize_email(email))


# --------------------------------------------------------------------------- CA7-CA13


class Auth:
    """@24 CA7-CA13 login, resolve y logout sobre repositorios inyectados.

    `verify_password` y `hash_password` se buscan en el módulo al llamarlas (los
    tests las cambian con monkeypatch) y nunca corren dentro del lock (D6).
    """

    def __init__(
        self,
        users: UserRepo,
        sessions: SessionRepo,
        audit: AuditRepo,
        *,
        secret: str,
        invalid_credentials_message: str,
        now: Callable[[], datetime] | None = None,
        new_token: Callable[[], str] | None = None,
        lock: AbstractContextManager | None = None,
        limiter: LoginLimiter | None = None,  # @28 CA6 CA10
        trusted_proxies: tuple[IPNetwork, ...] | None = None,  # @28 CA8 CA10
        too_many_attempts_message: str = "",  # @28 CA6 CA10
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._audit = audit
        self._secret = secret
        self.invalid_credentials_message = invalid_credentials_message
        self._now = now or (lambda: datetime.now(UTC))
        self._new_token = new_token or new_session_token
        self._lock = lock
        self.limiter = limiter
        self.trusted_proxies = (
            trusted_proxies
            if trusted_proxies is not None
            else parse_trusted_proxies(None)
        )
        self.too_many_attempts_message = too_many_attempts_message
        # @24 CA8 señuelo: un email inexistente cuesta lo mismo que uno real
        self._decoy_hash = hash_password(secrets.token_urlsafe(32))

    def __repr__(self) -> str:
        return "Auth()"

    @property
    def audit(self) -> AuditRepo:
        """@24 CA7 D9 solo lectura; para registrar desde una ruta, usar `record_event` (@30 CA15)."""
        return self._audit

    @contextmanager
    def _repo(self, op: str) -> Iterator[None]:
        """@24 CA13 una llamada a repositorio: con el lock tomado y errores → AuthUnavailable."""
        lock = self._lock if self._lock is not None else nullcontext()
        failed = False
        try:
            with lock:
                yield
        except Exception:  # noqa: BLE001 - el texto puede llevar la URL (CA13)
            failed = True
        if failed:
            LOGGER.warning("auth_failed op=%s", op)
            raise AuthUnavailable("auth_unavailable") from None

    def _ip_hash(self, ip: str | None) -> str | None:
        return hash_ip(self._secret, ip)

    def record_event(
        self,
        event: str,
        *,
        actor_id: uuid.UUID | None,
        target: str | None,
        ip: str | None,
    ) -> None:
        """@30 CA15 una fila de auditoría, con lock e IP en HMAC; falla → AuthUnavailable."""
        validate_audit_event(event)  # fuera de _repo: conserva el ValueError
        ip_hash = self._ip_hash(ip)
        with self._repo("record_event"):
            self._audit.record(event, actor_id=actor_id, target=target, ip_hash=ip_hash)

    def recent_events(self, limit: int) -> list[AuditEntry]:
        """@34 CA4 CA10 últimos eventos, con lock; falla → AuthUnavailable."""
        with self._repo("recent_events"):
            rows = self._audit.list_recent(limit)
        return [
            AuditEntry(
                at=row.at,
                event=row.event,
                access_id=(
                    None
                    if row.actor_id is None
                    else derive_access_id(self._secret, row.actor_id)
                ),
                target=row.target,
            )
            for row in rows
        ]

    # ------------------------------------------------------------------ login

    def login(
        self,
        email: object,
        password: object,
        *,
        previous_token: str | None,
        ip: str | None,
    ) -> tuple[CurrentUser, str] | None:
        """@24 CA7-CA10 sesión nueva o None; InvalidLogin / AuthUnavailable.

        @28 CA6 CA7 CA8: con `limiter`, un intento bloqueado levanta LoginThrottled
        antes de tocar repositorios; el limitador nunca se llama dentro de `_repo`.
        """
        _validate_login_input(email, password)
        email, password = cast(str, email), cast(str, password)
        ip_hash = self._ip_hash(ip)
        limiter = self.limiter
        acct = account_key(self._secret, email) if limiter is not None else ""
        if limiter is not None:
            retry_after = limiter.check(acct, ip_hash)
            if retry_after is not None:
                raise LoginThrottled(retry_after)

        with self._repo("login"):
            user = self._users.get_by_email(email)

        stored = user.password_hash if user is not None else self._decoy_hash
        ok, new_hash = verify_password(stored, password)
        if user is None or not ok or user.disabled_at is not None:
            # @28 D8 el fallo cuenta antes de escribir: si la auditoría cae, igual cuenta
            started = (
                limiter.record_failure(acct, ip_hash) if limiter is not None else False
            )
            with self._repo("login"):
                self._audit.record(
                    "login_failed", actor_id=None, target=None, ip_hash=ip_hash
                )
                if started:  # @28 CA8 M4 una sola fila, tras login_failed
                    self._audit.record(
                        "login_throttled", actor_id=None, target=None, ip_hash=ip_hash
                    )
            return None
        if limiter is not None:
            limiter.record_success(acct)  # @28 CA5 D5 solo la cuenta

        now = self._now()
        if new_hash is not None:
            with self._repo("login"):
                self._users.update_password_hash(user.id, new_hash)
        if isinstance(previous_token, str) and TOKEN_RE.match(previous_token):
            with self._repo("login"):
                self._sessions.revoke(hash_token(previous_token), now)

        with self._repo("login"):
            active = self._sessions.list_active(user.id, now)
        excess = len(active) - (MAX_ACTIVE_SESSIONS - 1)
        for old in active[: max(excess, 0)]:
            with self._repo("login"):
                self._sessions.revoke(old.id_hash, now)
                self._audit.record(
                    "session_evicted", actor_id=user.id, target=None, ip_hash=ip_hash
                )

        token = self._new_token()
        session = Session(
            id_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            expires_at=now + SESSION_IDLE_TTL,
            absolute_expires_at=now + SESSION_ABSOLUTE_TTL,
            revoked_at=None,
            last_seen_at=now,
        )
        with self._repo("login"):
            self._sessions.create(session)
            self._audit.record(
                "login_ok", actor_id=user.id, target=None, ip_hash=ip_hash
            )
        current = CurrentUser(
            user.id, derive_access_id(self._secret, user.id), user.roles
        )
        return current, token

    # ------------------------------------------------------------------ resolve

    def resolve(self, token: str | None) -> CurrentUser | None:
        """@24 CA11 usuario de una sesión válida, o None; touch deslizante."""
        if not isinstance(token, str) or not TOKEN_RE.match(token):
            return None
        id_hash = hash_token(token)
        now = self._now()
        with self._repo("resolve"):
            session = self._sessions.get(id_hash)
        if session is None or session.revoked_at is not None:
            return None
        if now >= session.expires_at or now >= session.absolute_expires_at:
            return None
        with self._repo("resolve"):
            user = self._users.get_by_id(session.user_id)
        if user is None or user.disabled_at is not None:
            return None
        if now - session.last_seen_at > SESSION_TOUCH_INTERVAL:
            expires_at = min(now + SESSION_IDLE_TTL, session.absolute_expires_at)
            with self._repo("resolve"):
                self._sessions.touch(id_hash, now, expires_at)
        return CurrentUser(user.id, derive_access_id(self._secret, user.id), user.roles)

    # ------------------------------------------------------------------ logout

    def logout(self, token: str | None, *, ip: str | None) -> None:
        """@24 CA12 revoca la sesión no revocada del token (aunque esté vencida)."""
        if not isinstance(token, str) or not TOKEN_RE.match(token):
            return
        id_hash = hash_token(token)
        now = self._now()
        with self._repo("logout"):
            session = self._sessions.get(id_hash)
        if session is None or session.revoked_at is not None:
            return
        with self._repo("logout"):
            self._sessions.revoke(id_hash, now)
            self._audit.record(
                "logout",
                actor_id=session.user_id,
                target=None,
                ip_hash=self._ip_hash(ip),
            )


def _validate_login_input(email: object, password: object) -> None:
    """@24 CA8 D8 tipo str, no vacío y largo máximo (medido antes de strip)."""
    if not isinstance(email, str) or not isinstance(password, str):
        raise InvalidLogin("invalid_login")
    if email == "" or password == "":
        raise InvalidLogin("invalid_login")
    if len(email) > MAX_EMAIL_CHARS or len(password) > MAX_PASSWORD_CHARS:
        raise InvalidLogin("invalid_login")
