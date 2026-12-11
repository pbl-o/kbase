"""@26 CLI de alta de usuarios: `create-user --email <email> --role admin|user`.

La contraseña se pide dos veces por terminal (sin eco); nunca por argumento,
variable de entorno, archivo ni tubería. La salida es de máquina/operador:
`user_created access_id=<id> role=<rol>` o `create_user_failed code=<código>`,
sin email, hash, contraseña, URL ni secreto.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import NoReturn, TextIO

import psycopg

from auth import (
    MAX_EMAIL_CHARS,
    MAX_PASSWORD_CHARS,
    MIN_SESSION_SECRET_CHARS,
    derive_access_id,
    hash_password,
)
from config import load_settings
from messages import MessageCatalogError, MissingMessageError, load_messages
from repos import ROLES, AuditRepo, DuplicateEmail, UserRepo, normalize_email

MIN_PASSWORD_CHARS = 12  # @26 CA3 (P1); solo largo, sin reglas de composición

# @26 CA1 CA2 CA3 CA4 CA5 CA6 CA7 códigos de error de la CLI
CLI_CODES: tuple[str, ...] = (
    "usage",
    "missing_database_url",
    "missing_session_secret",
    "session_secret_invalid",
    "messages_invalid",
    "invalid_email",
    "tty_required",
    "interrupted",
    "password_mismatch",
    "password_length",
    "email_taken",
    "database_unavailable",
    "audit_failed",
    "unexpected",
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130


class _UsageError(Exception):
    """Error de argparse; el mensaje original (que puede repetir argumentos) se descarta."""


class _CliError(Exception):
    """Falla con código de CLI_CODES y código de salida."""

    def __init__(self, code: str, exit_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.exit_code = exit_code


class _SilentParser(argparse.ArgumentParser):
    """@26 CA1 error() no escribe en sys.stderr ni llama a exit."""

    def error(self, message: str) -> NoReturn:
        raise _UsageError()


def build_parser() -> argparse.ArgumentParser:
    """@26 CA1 subcomando create-user con --email y --role; sin opciones de contraseña."""
    parser = _SilentParser(prog="admin_cli", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser(
        "create-user",
        allow_abbrev=False,
        help="crea una cuenta; la contraseña se pide por terminal",
    )
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=ROLES)
    return parser


def _check_env(env: Mapping[str, str]) -> str:
    """@26 CA7 mismo orden que bootstrap._build_auth; devuelve el secreto."""
    url = env.get("DATABASE_URL", "")
    if not isinstance(url, str) or not url.strip():
        raise _CliError("missing_database_url", EXIT_USAGE)
    secret = env.get("SESSION_SECRET", "")
    if not isinstance(secret, str) or not secret.strip():
        raise _CliError("missing_session_secret", EXIT_USAGE)
    if len(secret) < MIN_SESSION_SECRET_CHARS:
        raise _CliError("session_secret_invalid", EXIT_USAGE)
    return secret


def _load_prompts(env: Mapping[str, str]) -> tuple[str, str]:
    """@26 CA3 textos del prompt desde el catálogo; sin imprimir la ruta."""
    try:
        catalog = load_messages(load_settings(env).messages_path)
        first = catalog.get("cli_password_prompt")
        second = catalog.get("cli_password_confirm_prompt")
    except (MessageCatalogError, MissingMessageError, OSError, ValueError):
        raise _CliError("messages_invalid", EXIT_USAGE) from None
    for text in (first, second):
        if not isinstance(text, str) or not text.strip():
            raise _CliError("messages_invalid", EXIT_USAGE)
    return first, second


def _check_email(raw: str) -> str:
    """@26 CA5 normaliza y valida forma mínima y largo."""
    email = normalize_email(raw)
    if not email or "@" not in email or len(email) > MAX_EMAIL_CHARS:
        raise _CliError("invalid_email", EXIT_USAGE)
    return email


def _create_user(
    email: str,
    role: str,
    *,
    secret: str,
    prompts: tuple[str, str],
    prompt: Callable[[str], str],
    isatty: Callable[[], bool],
    users: UserRepo,
    audit: AuditRepo,
) -> str:
    """@26 CA2–CA5 CA7 alta; devuelve el access_id o lanza _CliError."""
    if not isatty():
        raise _CliError("tty_required", EXIT_USAGE)

    try:
        existing = users.get_by_email(email)
    except psycopg.Error:
        raise _CliError("database_unavailable", EXIT_FAILED) from None
    if existing is not None:
        raise _CliError("email_taken", EXIT_FAILED)

    password = prompt(prompts[0])
    confirm = prompt(prompts[1])
    if password != confirm:
        raise _CliError("password_mismatch", EXIT_FAILED)
    if not MIN_PASSWORD_CHARS <= len(password) <= MAX_PASSWORD_CHARS:
        raise _CliError("password_length", EXIT_FAILED)

    password_hash = hash_password(password)
    try:
        user = users.create(email, password_hash, [role])
    except DuplicateEmail:
        raise _CliError("email_taken", EXIT_FAILED) from None
    except psycopg.Error:
        raise _CliError("database_unavailable", EXIT_FAILED) from None

    access_id = derive_access_id(secret, user.id)
    try:
        audit.record("user_created", actor_id=None, target=access_id, ip_hash=None)
    except Exception:  # noqa: BLE001 - P3: el usuario queda creado; solo se informa
        raise _CliError("audit_failed", EXIT_FAILED) from None
    return access_id


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    prompt: Callable[[str], str] = getpass.getpass,
    isatty: Callable[[], bool] | None = None,
    users: UserRepo | None = None,
    audit: AuditRepo | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """@26 CA1–CA7 punto de entrada de la CLI; devuelve el código de salida."""
    # @26 CA6 resueltos al llamar, para que capsys vea sys.stdout/sys.stderr
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    isatty = sys.stdin.isatty if isatty is None else isatty
    env = os.environ if env is None else env

    def fail(code: str, exit_code: int) -> int:
        print(f"create_user_failed code={code}", file=err)
        return exit_code

    try:
        args = build_parser().parse_args(argv)
    except _UsageError:
        return fail("usage", EXIT_USAGE)

    try:
        secret = _check_env(env)
        prompts = _load_prompts(env)
        email = _check_email(args.email)
        if users is None or audit is None:
            from repos_pg import PostgresAuditRepo, PostgresUserRepo, SharedConnection

            shared = SharedConnection(env["DATABASE_URL"])
            users = PostgresUserRepo(shared) if users is None else users
            audit = PostgresAuditRepo(shared) if audit is None else audit
        access_id = _create_user(
            email,
            args.role,
            secret=secret,
            prompts=prompts,
            prompt=prompt,
            isatty=isatty,
            users=users,
            audit=audit,
        )
    except _CliError as error:
        return fail(error.code, error.exit_code)
    except KeyboardInterrupt:
        return fail("interrupted", EXIT_INTERRUPTED)
    except EOFError:
        return fail("interrupted", EXIT_FAILED)
    except Exception:  # noqa: BLE001 - último recurso: sin traza ni mensaje
        return fail("unexpected", EXIT_FAILED)

    print(f"user_created access_id={access_id} role={args.role}", file=out)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
