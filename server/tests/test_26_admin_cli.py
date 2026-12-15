"""Tests de @26: CLI de alta de usuarios (`create-user --role admin|user`).

Plan: docs/plans/specs/beta-2-0/26-cli-alta-usuarios.md.
Sin red, sin Docker y sin Postgres: `main` recibe los dobles de
`fake_repos.py` (envueltos en espías que registran llamadas y pueden lanzar),
un `prompt` y un `isatty` falsos y flujos `StringIO`. Emails, contraseñas,
secretos y URL son sintéticos y llevan marcas únicas para buscarlas en la
salida. El módulo de la app se importa dentro de cada test para que la
colección no falle antes de que exista la implementación.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import io
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from conftest import require_local_doc
from fake_repos import InMemoryAuditRepo, InMemoryUserRepo
from test_17_chat_screen import _YAML_SUBSET_LINE
from test_21_secrets_stage1 import API_DEV_RECIPE, ENV_TARGETS, make_lines, make_targets
from test_22_postgres_local import normalized_sql

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
TESTS_DIR = SERVER / "tests"
ADMIN_CLI_PY = SERVER / "admin_cli.py"
MESSAGES_YAML = SERVER / "messages" / "es-CL.yaml"
MAKEFILE = ROOT / "Makefile"
COMPOSE = ROOT / "deploy" / "compose.yaml"
INITDB_DIR = ROOT / "deploy" / "initdb"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"

PROMPT_KEYS = ("cli_password_prompt", "cli_password_confirm_prompt")

# Valores sintéticos con marcas únicas (CA6).
EMAIL_MARK = "emailmk7q"
EMAIL = f"{EMAIL_MARK}@example.test"
PASSWORD = "pwmark-Zq81xK-unique"  # > 12 caracteres
DB_MARK = "dbmark-Hv27"
DATABASE_URL = f"postgresql://u{DB_MARK}:pw{DB_MARK}@db.invalid:5999/{DB_MARK}"
SECRET_MARK = "secretmark-Lp4"
SESSION_SECRET = SECRET_MARK + "x" * 40
CATALOG_MARK = "catalogmark-Rt9"
ERROR_MARK = "excmark-Wb55"

SYNTH_PROMPT_1 = "PROMPT-UNO-sintetico: "
SYNTH_PROMPT_2 = "PROMPT-DOS-sintetico: "


def cli():
    return importlib.import_module("admin_cli")


# --------------------------------------------------------------------------- dobles


class SpyUserRepo(InMemoryUserRepo):
    """InMemoryUserRepo que registra llamadas y lanza la excepción configurada por método."""

    def __init__(self, fail: dict[str, BaseException] | None = None) -> None:
        super().__init__()
        self.calls: list[tuple] = []
        self.fail = dict(fail or {})

    def get_by_email(self, email):
        self.calls.append(("get_by_email", email))
        if "get_by_email" in self.fail:
            raise self.fail["get_by_email"]
        return super().get_by_email(email)

    def create(self, email, password_hash, roles):
        roles = list(roles)
        self.calls.append(("create", email, password_hash, roles))
        if "create" in self.fail:
            raise self.fail["create"]
        return super().create(email, password_hash, roles)

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


class SpyAuditRepo(InMemoryAuditRepo):
    """InMemoryAuditRepo que registra llamadas y puede lanzar en `record`."""

    def __init__(self, fail: BaseException | None = None) -> None:
        super().__init__()
        self.calls: list[tuple] = []
        self.fail = fail

    def record(self, event, *, actor_id=None, target=None, ip_hash=None):
        self.calls.append((event, actor_id, target, ip_hash))
        if self.fail is not None:
            raise self.fail
        super().record(event, actor_id=actor_id, target=target, ip_hash=ip_hash)


class FakePrompt:
    """Devuelve las respuestas en orden; una excepción en la lista se lanza."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[str] = []
        self.overflow = False

    def __call__(self, text: str) -> str:
        self.calls.append(text)
        if not self.answers:
            self.overflow = True
            return ""
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException) or (
            isinstance(answer, type) and issubclass(answer, BaseException)
        ):
            raise answer
        return answer


class FakeTty:
    def __init__(self, value: bool = True) -> None:
        self.value = value
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1
        return self.value


@dataclass
class Result:
    code: int
    out: str
    err: str
    prompt: FakePrompt
    tty: FakeTty
    users: SpyUserRepo
    audit: SpyAuditRepo


def write_catalog(directory: Path, body: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "es-CL.yaml"
    if body is None:
        body = (
            'no_answer: "sin respuesta sintética"\n'
            f'cli_password_prompt: "{SYNTH_PROMPT_1}"\n'
            f'cli_password_confirm_prompt: "{SYNTH_PROMPT_2}"\n'
        )
    path.write_text(body, encoding="utf-8")
    return path


def make_env(tmp_path: Path, **overrides: str | None) -> dict[str, str]:
    catalog = write_catalog(tmp_path / CATALOG_MARK)
    env = {
        "DATABASE_URL": DATABASE_URL,
        "SESSION_SECRET": SESSION_SECRET,
        "KB_MESSAGES_PATH": str(catalog),
    }
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def create_argv(email: str = EMAIL, role: str = "admin") -> list[str]:
    return ["create-user", "--email", email, "--role", role]


def run(
    argv,
    *,
    env,
    prompt: FakePrompt | None = None,
    tty: FakeTty | None = None,
    users: SpyUserRepo | None = None,
    audit: SpyAuditRepo | None = None,
) -> Result:
    mod = cli()
    prompt = prompt if prompt is not None else FakePrompt(PASSWORD, PASSWORD)
    tty = tty if tty is not None else FakeTty(True)
    users = users if users is not None else SpyUserRepo()
    audit = audit if audit is not None else SpyAuditRepo()
    out, err = io.StringIO(), io.StringIO()
    try:
        code = mod.main(
            list(argv),
            env=env,
            prompt=prompt,
            isatty=tty,
            users=users,
            audit=audit,
            out=out,
            err=err,
        )
    except SystemExit as exc:  # pragma: no cover - solo si la implementación falla
        pytest.fail(f"main lanzó SystemExit({exc.code!r}) en vez de devolver")
    return Result(code, out.getvalue(), err.getvalue(), prompt, tty, users, audit)


def failed(code: str) -> str:
    return f"create_user_failed code={code}\n"


def assert_quiet_std(capsys) -> None:
    """Nada fuera de los flujos inyectados (ni avisos de argparse ni trazas)."""
    captured = capsys.readouterr()
    assert captured.out == "", "salida inesperada en sys.stdout"
    assert captured.err == "", "salida inesperada en sys.stderr"


# --------------------------------------------------------------------------- CA1


def _subparsers_action(parser: argparse.ArgumentParser) -> argparse._SubParsersAction:
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    assert len(actions) == 1, "se espera un único grupo de subcomandos"
    return actions[0]


def test_26_ca1_parser_and_usage_errors_are_silent(tmp_path, capsys):
    """@26 CA1 parser sin abreviaturas, opciones obligatorias, errores de uso silenciosos y punto de entrada."""
    mod = cli()
    from repos import ROLES

    parser = mod.build_parser()
    assert isinstance(parser, argparse.ArgumentParser)
    assert parser.allow_abbrev is False
    sub_action = _subparsers_action(parser)
    assert sub_action.dest == "command"
    assert sub_action.required is True
    assert "create-user" in sub_action.choices
    create = sub_action.choices["create-user"]
    assert create.allow_abbrev is False

    by_option = {s: a for a in create._actions for s in a.option_strings}
    assert "--email" in by_option and by_option["--email"].required is True
    assert "--role" in by_option and by_option["--role"].required is True
    assert tuple(by_option["--role"].choices) == tuple(ROLES)

    names: list[str] = list(sub_action.choices)
    for p in (parser, *sub_action.choices.values()):
        for action in p._actions:
            names.extend(action.option_strings)
            if action.dest:
                names.append(action.dest)
    for name in names:
        low = name.lower()
        for bad in ("pass", "pwd", "secret"):
            assert bad not in low, (name, bad)

    env = make_env(tmp_path)
    usage_cases = [
        [*create_argv(), "--password", PASSWORD],
        [*create_argv(), "--unknown-opt", PASSWORD],
        ["create-user", "--em", EMAIL, "--role", "admin"],
        ["create-user", "--email", EMAIL, "--ro", "admin"],
        ["create-user", "--role", "admin"],
        ["create-user", "--email", EMAIL],
        ["create-user", "--email", EMAIL, "--role", "superadmin"],
        ["delete-user", "--email", EMAIL],
        [],
    ]
    for argv in usage_cases:
        capsys.readouterr()
        res = run(argv, env=env)
        assert res.code == 2, argv
        assert res.err == failed("usage"), argv
        assert res.out == "", argv
        assert res.prompt.calls == [], argv
        assert res.tty.calls == 0, argv
        assert res.users.calls == [] and res.audit.calls == [], argv
        assert_quiet_std(capsys)

    lines = [
        ln for ln in ADMIN_CLI_PY.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    assert lines[-2:] == ['if __name__ == "__main__":', "    raise SystemExit(main())"]


# --------------------------------------------------------------------------- CA2


def test_26_ca2_requires_tty_and_handles_interrupt(tmp_path, capsys, monkeypatch):
    """@26 CA2 sin TTY corta antes del prompt; Ctrl+C → 130 y Ctrl+D → 1 con code=interrupted, sin traza."""
    mod = cli()
    env = make_env(tmp_path)

    # Sin TTY.
    res = run(create_argv(), env=env, tty=FakeTty(False))
    assert res.code == 2
    assert res.err == failed("tty_required")
    assert res.out == ""
    assert res.prompt.calls == []
    assert res.users.calls == [] and res.audit.calls == []
    assert_quiet_std(capsys)

    # Ctrl+C / Ctrl+D en la primera o en la segunda llamada al prompt.
    prompt_cases = [
        (FakePrompt(KeyboardInterrupt()), 130),
        (FakePrompt(PASSWORD, KeyboardInterrupt()), 130),
        (FakePrompt(EOFError()), 1),
        (FakePrompt(PASSWORD, EOFError()), 1),
    ]
    for prompt, expected in prompt_cases:
        res = run(create_argv(), env=env, prompt=prompt)
        assert res.code == expected
        assert res.err == failed("interrupted")
        assert "Traceback" not in res.err
        assert res.out == ""
        assert "create" not in res.users.names()
        assert res.audit.calls == []
        assert_quiet_std(capsys)

    # Ctrl+C en get_by_email (antes del prompt).
    users = SpyUserRepo(fail={"get_by_email": KeyboardInterrupt()})
    res = run(create_argv(), env=env, users=users)
    assert res.code == 130
    assert res.err == failed("interrupted")
    assert res.out == ""
    assert res.prompt.calls == []
    assert "create" not in users.names()
    assert res.audit.calls == []
    assert_quiet_std(capsys)

    # Ctrl+C en hash_password, create y record (prompts válidos).
    def interrupt(*_a, **_k):
        raise KeyboardInterrupt

    later_cases = ["hash_password", "create", "record"]
    for where in later_cases:
        with monkeypatch.context() as m:
            users = SpyUserRepo()
            audit = SpyAuditRepo()
            if where == "hash_password":
                m.setattr(mod, "hash_password", interrupt)
            elif where == "create":
                users = SpyUserRepo(fail={"create": KeyboardInterrupt()})
            else:
                audit = SpyAuditRepo(fail=KeyboardInterrupt())
            res = run(create_argv(), env=env, users=users, audit=audit)
        assert res.code == 130, where
        assert res.err == failed("interrupted"), where
        assert "user_created" not in res.out, where
        assert res.out == "", where
        assert_quiet_std(capsys)


# --------------------------------------------------------------------------- CA3


def test_26_ca3_prompt_twice_length_and_catalog(tmp_path, capsys, monkeypatch):
    """@26 CA3 dos prompts con textos del catálogo, coincidencia, largo 12..1024, sin leer env y catálogo inválido."""
    mod = cli()
    import auth
    from config import load_settings
    from messages import load_messages

    assert mod.MIN_PASSWORD_CHARS == 12  # P1
    min_len = mod.MIN_PASSWORD_CHARS
    max_len = auth.MAX_PASSWORD_CHARS

    # Textos reales del catálogo (sin KB_MESSAGES_PATH → server/messages/es-CL.yaml).
    real_env = make_env(tmp_path, KB_MESSAGES_PATH=None)
    catalog = load_messages(load_settings(real_env).messages_path)
    expected_prompts = [catalog.get(k) for k in PROMPT_KEYS]
    res = run(create_argv(), env=real_env)
    assert res.code == 0
    assert res.prompt.calls == expected_prompts
    assert not res.prompt.overflow

    # KB_MESSAGES_PATH se respeta.
    env = make_env(tmp_path)
    res = run(create_argv(), env=env)
    assert res.prompt.calls == [SYNTH_PROMPT_1, SYNTH_PROMPT_2]

    # No coinciden.
    res = run(create_argv(), env=env, prompt=FakePrompt(PASSWORD, PASSWORD + "x"))
    assert res.code == 1
    assert res.err == failed("password_mismatch")
    assert "create" not in res.users.names()

    # Largo: 11 falla, 12 pasa, 1024 pasa, 1025 falla; sin recortar espacios.
    length_cases = [
        ("a" * (min_len - 1), 1),
        ("a" * min_len, 0),
        ("b" * max_len, 0),
        ("c" * (max_len + 1), 1),
        ("  " + "d" * (min_len - 3), 1),  # min-1 contando espacios
        ("  " + "e" * (min_len - 2), 0),  # min contando espacios
    ]
    for i, (pw, expected) in enumerate(length_cases):
        users = SpyUserRepo()
        res = run(
            create_argv(email=f"len{i}@example.test"),
            env=env,
            prompt=FakePrompt(pw, pw),
            users=users,
        )
        assert res.code == expected, (len(pw), expected)
        if expected == 1:
            assert res.err == failed("password_length"), len(pw)
            assert "create" not in users.names()
        else:
            assert res.err == ""
            user = users.get_by_email(f"len{i}@example.test")
            assert user is not None
            ok, _ = auth.verify_password(user.password_hash, pw)
            assert ok, "la contraseña se guarda tal cual, sin recortar"
    capsys.readouterr()

    # Variables de entorno con contraseña no se leen.
    env_pw = "envpw-NoDebeUsarse-123"
    env_with_pw = dict(
        env, KB_ADMIN_PASSWORD=env_pw, PASSWORD=env_pw, ADMIN_PASSWORD=env_pw
    )
    users = SpyUserRepo()
    res = run(create_argv(), env=env_with_pw, users=users)
    assert res.code == 0
    assert len(res.prompt.calls) == 2
    stored = users.get_by_email(EMAIL)
    assert auth.verify_password(stored.password_hash, PASSWORD)[0]
    assert not auth.verify_password(stored.password_hash, env_pw)[0]

    # Catálogo inválido → messages_invalid antes de isatty y del prompt, sin ruta ni detalle.
    bad_dir = tmp_path / "bad" / CATALOG_MARK
    good_lines = 'no_answer: "x"\n'
    bad_catalogs = {
        "missing": bad_dir / "no-existe.yaml",
        "invalid_yaml": write_catalog(bad_dir / "yaml", "no_answer: [sin cerrar\n"),
        "missing_key": write_catalog(
            bad_dir / "key", good_lines + 'cli_password_prompt: "Uno: "\n'
        ),
        "empty_key": write_catalog(
            bad_dir / "empty",
            good_lines
            + 'cli_password_prompt: ""\ncli_password_confirm_prompt: "Dos: "\n',
        ),
        "empty_key_2": write_catalog(
            bad_dir / "empty2",
            good_lines + 'cli_password_prompt: "Uno: "\ncli_password_confirm_prompt:\n',
        ),
    }
    for label, path in bad_catalogs.items():
        res = run(create_argv(), env=dict(env, KB_MESSAGES_PATH=str(path)))
        assert res.code == 2, label
        assert res.err == failed("messages_invalid"), label
        assert res.tty.calls == 0, label
        assert res.prompt.calls == [], label
        assert res.users.calls == [], label
        assert CATALOG_MARK not in res.err and str(path) not in res.err, label
        assert_quiet_std(capsys)

    # es-CL.yaml: dos claves con `# @26 CA3`, formato de test_17 y textos de P8.
    p8 = {
        "cli_password_prompt": (
            "Escribe tu contraseña (mínimo 12 caracteres; no se mostrará en pantalla): "
        ),
        "cli_password_confirm_prompt": "Repite tu contraseña: ",
    }
    yaml_lines = MESSAGES_YAML.read_text(encoding="utf-8").splitlines()
    for key in PROMPT_KEYS:
        idx = [i for i, ln in enumerate(yaml_lines) if ln.startswith(f"{key}:")]
        assert len(idx) == 1, key
        line = yaml_lines[idx[0]]
        assert _YAML_SUBSET_LINE.match(line), line
        assert line == f'{key}: "{p8[key]}"', key
        assert idx[0] > 0 and yaml_lines[idx[0] - 1].startswith("# @26 CA3"), key
    real_catalog = load_messages(MESSAGES_YAML)
    for key in PROMPT_KEYS:
        assert real_catalog.get(key) == p8[key]
        assert real_catalog.get(key).endswith(" ")
    assert str(mod.MIN_PASSWORD_CHARS) in real_catalog.get("cli_password_prompt")


# --------------------------------------------------------------------------- CA4


def test_26_ca4_creates_user_and_audit_event(tmp_path, capsys):
    """@26 CA4 alta con email normalizado, hash argon2id, un rol y evento user_created con access_id."""
    from auth import derive_access_id
    from repos import AUDIT_EVENTS, normalize_email

    assert "user_created" in AUDIT_EVENTS
    env = make_env(tmp_path)

    for role, raw_email in (
        ("admin", "  Admin.Uno@Example.TEST "),
        ("user", "User.Dos@EXAMPLE.test"),
    ):
        users = SpyUserRepo()
        audit = SpyAuditRepo()
        res = run(
            create_argv(email=raw_email, role=role), env=env, users=users, audit=audit
        )
        assert res.code == 0, role
        assert res.err == ""

        creates = [c for c in users.calls if c[0] == "create"]
        assert len(creates) == 1
        _, email_arg, hash_arg, roles_arg = creates[0]
        assert email_arg == normalize_email(raw_email)
        assert hash_arg.startswith("$argon2id$")
        assert set(roles_arg) == {role} and len(roles_arg) == 1

        user = users.get_by_email(raw_email)
        assert user is not None and user.roles == frozenset({role})
        access_id = derive_access_id(SESSION_SECRET, user.id)
        assert re.fullmatch(r"[0-9a-f]{32}", access_id)
        assert audit.read_events() == [("user_created", None, access_id, None)]
        assert res.out == f"user_created access_id={access_id} role={role}\n"
        assert_quiet_std(capsys)


# --------------------------------------------------------------------------- CA5


def test_26_ca5_duplicate_and_invalid_email(tmp_path, capsys):
    """@26 CA5 email repetido → email_taken (get_by_email o DuplicateEmail); email inválido → invalid_email."""
    from auth import MAX_EMAIL_CHARS, hash_password
    from repos import DuplicateEmail

    env = make_env(tmp_path)

    # Detectado por get_by_email, sin distinguir mayúsculas: antes del prompt.
    users = SpyUserRepo()
    InMemoryUserRepo.create(
        users, "dup@example.test", hash_password(PASSWORD), ["user"]
    )
    res = run(create_argv(email="DUP@Example.TEST"), env=env, users=users)
    assert res.code == 1
    assert res.err == failed("email_taken")
    assert res.prompt.calls == []
    assert res.audit.calls == []

    # Detectado por create (DuplicateEmail, carrera).
    users = SpyUserRepo(fail={"create": DuplicateEmail("email already registered")})
    res = run(create_argv(), env=env, users=users)
    assert res.code == 1
    assert res.err == failed("email_taken")
    assert res.audit.calls == []
    assert res.out == ""

    # Inválidos: vacío, sin @, demasiado largo (tras normalizar).
    domain = "@example.test"
    too_long = "a" * (MAX_EMAIL_CHARS - len(domain) + 1) + domain
    for bad in ("", "   ", "sin-arroba.example.test", too_long):
        res = run(create_argv(email=bad), env=env)
        assert res.code == 2, len(bad)
        assert res.err == failed("invalid_email"), len(bad)
        assert res.tty.calls == 0
        assert res.prompt.calls == []
        assert res.users.calls == [] and res.audit.calls == []

    # Límite exacto pasa, también con espacios que normalize_email quita.
    exact = "b" * (MAX_EMAIL_CHARS - len(domain)) + domain
    assert len(exact) == MAX_EMAIL_CHARS
    for ok_email in (exact, "  " + exact.upper() + "  "):
        res = run(create_argv(email=ok_email), env=env)
        assert res.code == 0, len(ok_email)
    capsys.readouterr()


# --------------------------------------------------------------------------- CA6


def test_26_ca6_no_secrets_in_output(tmp_path, capsys, caplog, monkeypatch):
    """@26 CA6 ningún camino imprime contraseña, hash, email, URL, secreto, ruta del catálogo ni traza."""
    mod = cli()
    caplog.set_level(logging.DEBUG)
    env = make_env(tmp_path)
    catalog_path = env["KB_MESSAGES_PATH"]

    def leak_error(cls=RuntimeError):
        return cls(f"{ERROR_MARK} {EMAIL} {DATABASE_URL} {PASSWORD}")

    def raise_unexpected(*_a, **_k):
        raise leak_error()

    taken = SpyUserRepo()
    InMemoryUserRepo.create(taken, EMAIL, "$argon2id$sintetico", ["user"])

    short_secret = SECRET_MARK + "y" * (35 - len(SECRET_MARK))
    short_secret = short_secret[:31]

    scenarios: list[tuple[str | None, list[str], dict]] = [
        (None, create_argv(), {}),
        ("usage", [*create_argv(), "--password", PASSWORD], {}),
        ("usage", [*create_argv(), "--opcion-rara", PASSWORD], {}),
        ("missing_database_url", create_argv(), {"env": dict(env, DATABASE_URL="")}),
        (
            "missing_session_secret",
            create_argv(),
            {"env": dict(env, SESSION_SECRET="  ")},
        ),
        (
            "session_secret_invalid",
            create_argv(),
            {"env": dict(env, SESSION_SECRET=short_secret)},
        ),
        (
            "messages_invalid",
            create_argv(),
            {
                "env": dict(
                    env, KB_MESSAGES_PATH=str(tmp_path / CATALOG_MARK / "nada.yaml")
                )
            },
        ),
        ("invalid_email", create_argv(email=f"{EMAIL_MARK}-sin-arroba"), {}),
        ("tty_required", create_argv(), {"tty": FakeTty(False)}),
        (
            "interrupted",
            create_argv(),
            {"prompt": FakePrompt(PASSWORD, KeyboardInterrupt())},
        ),
        (
            "password_mismatch",
            create_argv(),
            {"prompt": FakePrompt(PASSWORD, PASSWORD + "z")},
        ),
        (
            "password_length",
            create_argv(),
            {"prompt": FakePrompt("pwmark-s", "pwmark-s")},
        ),
        ("email_taken", create_argv(), {"users": taken}),
        (
            "database_unavailable",
            create_argv(),
            {
                "users": SpyUserRepo(
                    fail={"get_by_email": leak_error(psycopg.OperationalError)}
                )
            },
        ),
        (
            "audit_failed",
            create_argv(),
            {"audit": SpyAuditRepo(fail=leak_error(psycopg.Error))},
        ),
        ("unexpected", create_argv(), {"hash": raise_unexpected}),
    ]

    covered: set[str] = set()
    for code, argv, opts in scenarios:
        caplog.clear()
        with monkeypatch.context() as m:
            if "hash" in opts:
                m.setattr(mod, "hash_password", opts["hash"])
            users = opts.get("users", SpyUserRepo())
            res = run(
                argv,
                env=opts.get("env", env),
                prompt=opts.get("prompt"),
                tty=opts.get("tty"),
                users=users,
                audit=opts.get("audit"),
            )
        captured = capsys.readouterr()
        if code is None:
            assert res.code == 0
            assert res.out.startswith("user_created ")
        else:
            covered.add(code)
            assert res.err == failed(code), code
        stored = users.get_by_email(EMAIL) if code is None else None
        haystack = (
            f"{res.out}\n{res.err}\n{captured.out}\n{captured.err}\n{caplog.text}"
        )
        forbidden = [
            PASSWORD,
            "pwmark",
            EMAIL_MARK,
            DB_MARK,
            SECRET_MARK,
            CATALOG_MARK,
            catalog_path,
            ERROR_MARK,
            "Traceback",
        ]
        if stored is not None:
            forbidden.append(stored.password_hash)
        for needle in forbidden:
            assert needle not in haystack, (code, needle[:8])

    assert covered == set(mod.CLI_CODES), sorted(set(mod.CLI_CODES) ^ covered)

    # Sin inyectar out/err: se resuelven al llamar y capsys los ve.
    capsys.readouterr()
    code = mod.main(
        create_argv(),
        env=env,
        prompt=FakePrompt(PASSWORD, PASSWORD),
        isatty=FakeTty(True),
        users=SpyUserRepo(),
        audit=SpyAuditRepo(),
    )
    captured = capsys.readouterr()
    assert code == 0
    assert re.fullmatch(
        r"user_created access_id=[0-9a-f]{32} role=admin\n", captured.out
    )
    assert captured.err == ""

    code = mod.main(
        create_argv(),
        env=env,
        prompt=FakePrompt(PASSWORD, PASSWORD),
        isatty=FakeTty(False),
        users=SpyUserRepo(),
        audit=SpyAuditRepo(),
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err == failed("tty_required")
    assert captured.out == ""


# --------------------------------------------------------------------------- CA7


def test_26_ca7_env_db_down_audit_failed_and_unexpected(tmp_path, capsys, monkeypatch):
    """@26 CA7 entorno (URL, secreto ausente o corto), base caída, audit_failed y último recurso unexpected."""
    mod = cli()
    import auth

    # La CLI importa la constante de auth; no define un número propio.
    tree = ast.parse(ADMIN_CLI_PY.read_text(encoding="utf-8"))
    imported_from_auth = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "auth"
        for alias in node.names
    }
    assert "MIN_SESSION_SECRET_CHARS" in imported_from_auth
    assert mod.MIN_SESSION_SECRET_CHARS is auth.MIN_SESSION_SECRET_CHARS
    min_secret = auth.MIN_SESSION_SECRET_CHARS

    env = make_env(tmp_path)
    broken_catalog = str(tmp_path / "no-existe" / "es-CL.yaml")
    env_cases = [
        ("missing_database_url", {"DATABASE_URL": None}),
        ("missing_database_url", {"DATABASE_URL": "   "}),
        ("missing_database_url", {"DATABASE_URL": None, "SESSION_SECRET": None}),
        ("missing_session_secret", {"SESSION_SECRET": None}),
        ("missing_session_secret", {"SESSION_SECRET": " \t "}),
        ("session_secret_invalid", {"SESSION_SECRET": "k" * (min_secret - 1)}),
    ]
    for code, overrides in env_cases:
        # el entorno se revisa antes del catálogo
        case_env = dict(env, KB_MESSAGES_PATH=broken_catalog)
        for key, value in overrides.items():
            if value is None:
                case_env.pop(key, None)
            else:
                case_env[key] = value
        res = run(create_argv(), env=case_env)
        assert res.code == 2, code
        assert res.err == failed(code), code
        assert res.tty.calls == 0 and res.prompt.calls == [], code
        assert res.users.calls == [] and res.audit.calls == [], code

    # 32 caracteres pasa.
    res = run(create_argv(), env=dict(env, SESSION_SECRET="k" * min_secret))
    assert res.code == 0
    assert res.err == ""

    # Base caída: psycopg.Error en get_by_email o en create.
    for where in ("get_by_email", "create"):
        users = SpyUserRepo(fail={where: psycopg.OperationalError("caída sintética")})
        res = run(create_argv(), env=env, users=users)
        assert res.code == 1, where
        assert res.err == failed("database_unavailable"), where
        assert res.audit.calls == [], where
        assert res.out == ""

    # Auditoría falla: psycopg.Error o RuntimeError → audit_failed; el usuario queda creado.
    for exc in (psycopg.Error("audit caída"), RuntimeError("audit rota")):
        users = SpyUserRepo()
        res = run(create_argv(), env=env, users=users, audit=SpyAuditRepo(fail=exc))
        assert res.code == 1, type(exc).__name__
        assert res.err == failed("audit_failed"), type(exc).__name__
        assert "user_created" not in res.out
        assert InMemoryUserRepo.get_by_email(users, EMAIL) is not None

    # Último recurso: RuntimeError no mapeado en get_by_email, hash_password o create.
    def boom(*_a, **_k):
        raise RuntimeError(ERROR_MARK)

    for where in ("get_by_email", "hash_password", "create"):
        with monkeypatch.context() as m:
            users = SpyUserRepo()
            if where == "hash_password":
                m.setattr(mod, "hash_password", boom)
            else:
                users = SpyUserRepo(fail={where: RuntimeError(ERROR_MARK)})
            res = run(create_argv(), env=env, users=users)
        captured = capsys.readouterr()
        assert res.code == 1, where
        assert res.err == failed("unexpected"), where
        assert res.out == ""
        for text in (res.err, captured.out, captured.err):
            assert ERROR_MARK not in text
            assert "RuntimeError" not in text
            assert "Traceback" not in text
    capsys.readouterr()


# --------------------------------------------------------------------------- CA8


CREATE_USER_RECIPE = (
    API_DEV_RECIPE[0],
    API_DEV_RECIPE[1],
    (
        '\t@[ -n "$(EMAIL)" ] && [ -n "$(ROLE)" ] || '
        '(echo "uso: make create-user EMAIL=<email> ROLE=admin|user" && exit 2)'
    ),
    (
        "\t@cd server && exec uv run --env-file ../.env python -m admin_cli create-user "
        '--email "$(EMAIL)" --role "$(ROLE)"'
    ),
)


def test_26_ca8_make_create_user_target():
    """@26 CA8 objetivo create-user: cabecera etiquetada, receta exacta de 4 líneas, .PHONY y ENV_TARGETS."""
    targets = make_targets()
    assert "create-user" in targets, sorted(targets)
    header, recipe = targets["create-user"]
    assert header.startswith("create-user:")
    assert "# @26 CA8" in header
    assert tuple(recipe) == CREATE_USER_RECIPE

    body = "\n".join([header, *recipe])
    assert "PASSWORD" not in body.upper()
    assert not re.search(r"\btest\b[^\n]*\s-a\s", body)
    assert "set -a" not in body
    assert not re.search(r"(^|[\s;&|(])source\s", body)
    assert ". ./.env" not in body

    phony = [ln for ln in make_lines() if ln.startswith(".PHONY:")]
    assert len(phony) == 1
    assert "create-user" in phony[0].split(":", 1)[1].split()

    assert "create-user" in ENV_TARGETS


# --------------------------------------------------------------------------- CA9


FORBIDDEN_CREDENTIAL_NAMES = (
    "ADMIN_EMAIL",
    "ADMIN_PASSWORD",
    "KB_ADMIN_PASSWORD",
    "DEFAULT_PASSWORD",
    "APP_PASSWORD",
    "USER_PASSWORD",
    "INITIAL_PASSWORD",
    "--password",
)  # lista viva (@26 CA9 b)


def test_26_ca9_no_default_credentials():
    """@26 CA9 sin usuarios por defecto en initdb, sin nombres de credenciales de app en compose/Makefile, tests sin Postgres."""
    # (a) initdb: sin altas de usuarios ni de sus roles.
    sql_files = sorted(INITDB_DIR.glob("*.sql"))
    assert sql_files, "faltan los SQL de inicio"
    for path in sql_files:
        sql = normalized_sql(path.read_text(encoding="utf-8"))
        assert "insert into users" not in sql, path.name
        assert "insert into user_roles" not in sql, path.name

    # (b) compose y Makefile: sin nombres de credenciales de la app.
    for path in (COMPOSE, MAKEFILE):
        text = path.read_text(encoding="utf-8")
        for name in FORBIDDEN_CREDENTIAL_NAMES:
            rx = re.compile(
                r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])",
                re.IGNORECASE,
            )
            assert not rx.search(text), (path.name, name)

    # (c) ningún test crea usuarios contra Postgres (patrón armado por partes).
    pattern = "PostgresUserRepo" + "("
    offenders = [
        str(p.relative_to(ROOT))
        for p in sorted(TESTS_DIR.rglob("*.py"))
        if pattern in p.read_text(encoding="utf-8")
    ]
    assert offenders == []


# --------------------------------------------------------------------------- CA10


def manual_section(number: int) -> str:
    """Cuerpo de `## <number>. …` hasta el siguiente `## `."""
    out: list[str] = []
    inside = False
    for line in API_MANUAL.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line.startswith(f"## {number}.")
            continue
        if inside:
            out.append(line)
    assert out, f"falta la sección {number} del manual"
    return "\n".join(out)


def test_26_ca10_manual_documents_cli():
    """@26 CA10 el manual de la API documenta make create-user (§3, §4) y marca la fila de §9 como hecha."""
    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    mod = cli()
    s3 = manual_section(3)
    for needle in (
        "make create-user",
        "make db-up",
        "DATABASE_URL",
        "SESSION_SECRET",
        "audit_failed",
        str(mod.MIN_PASSWORD_CHARS),
    ):
        assert needle in s3, needle
    assert re.search(r"terminal", s3, re.IGNORECASE)
    assert re.search(r"\badmin\b", s3, re.IGNORECASE)

    s4 = manual_section(4)
    assert "make create-user" in s4

    s9 = manual_section(9)
    rows = [
        ln
        for ln in s9.splitlines()
        if ln.startswith(
            "| CLI de alta de usuarios (`create-user --role admin\\|user`)"
        )
    ]
    assert len(rows) == 1
    assert rows[0].rstrip().endswith("| @26 | hecho |")
