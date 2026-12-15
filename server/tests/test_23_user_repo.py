"""Tests de @23: repositorio de usuarios y acceso a Postgres desde Python.

Plan: docs/plans/specs/beta-2-0/23-repositorio-usuarios.md.
Sin red, sin Docker y sin Postgres: el repositorio se prueba con el doble en memoria; el verificador SQL con fragmentos
sintéticos en `tmp_path`; el conftest de integración se carga por ruta y su
conexión se reemplaza por un doble que no abre sockets.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import importlib.util
import inspect
import re
import tomllib
import typing
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import require_local_doc
from test_21_secrets_stage1 import (
    API_DEV_RECIPE,
    ENV_TARGETS,
    FROZEN_TARGETS,
    make_lines,
    make_targets,
    section,
)

from messages import load_messages

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
TESTS_DIR = SERVER / "tests"
REPOS_PY = SERVER / "repos.py"
REPOS_PG_PY = SERVER / "repos_pg.py"
INTEGRATION_CONFTEST = SERVER / "tests_integration" / "conftest.py"
PYPROJECT = SERVER / "pyproject.toml"
UV_LOCK = SERVER / "uv.lock"
MESSAGES_YAML = SERVER / "messages" / "es-CL.yaml"
ENV_EXAMPLE = ROOT / ".env.example"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"

ENTRY_RE = re.compile(r"^[^:]+:\d+$")


def _load_integration_conftest():
    """Carga server/tests_integration/conftest.py por ruta (no lo colecta make test)."""
    assert INTEGRATION_CONFTEST.is_file(), "falta server/tests_integration/conftest.py"
    spec = importlib.util.spec_from_file_location(
        "kb_tests_integration_conftest", INTEGRATION_CONFTEST
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- CA1


def test_23_ca1_repos_module_types_and_no_psycopg():
    """@23 CA1 ROLES, normalize_email, excepciones, User frozen sin hash en repr, UserRepo Protocol, sin psycopg."""
    import repos

    assert repos.ROLES == ("admin", "user")
    assert repos.normalize_email("  Ana@Example.TEST ") == "ana@example.test"
    assert repos.normalize_email("sin-arroba") == "sin-arroba"
    assert issubclass(repos.DuplicateEmail, Exception)
    assert issubclass(repos.UnknownRole, Exception)

    assert dataclasses.is_dataclass(repos.User)
    names = [f.name for f in dataclasses.fields(repos.User)]
    assert names == [
        "id",
        "email",
        "password_hash",
        "created_at",
        "disabled_at",
        "roles",
    ], names

    secret = "hash-centinela-ca1$no-mostrar"
    user = repos.User(
        id=uuid.uuid4(),
        email="ana@example.test",
        password_hash=secret,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        disabled_at=None,
        roles=frozenset({"user"}),
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        user.email = "otra@example.test"
    with pytest.raises(dataclasses.FrozenInstanceError):
        user.password_hash = "x"
    assert secret not in repr(user)
    assert secret not in str(user)

    assert getattr(repos.UserRepo, "_is_protocol", False) is True
    assert typing.Protocol in repos.UserRepo.__mro__
    methods = {
        name
        for name, value in vars(repos.UserRepo).items()
        if not name.startswith("_") and inspect.isfunction(value)
    }
    assert methods == {
        "create",
        "get_by_email",
        "get_by_id",
        "update_password_hash",
    }, methods

    tree = ast.parse(REPOS_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "psycopg", alias.name
        elif isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] != "psycopg", node.module


# --------------------------------------------------------------------------- CA2


def test_23_ca2_in_memory_user_repo_contract():
    """@23 CA2 InMemoryUserRepo cumple check_user_repo_contract y usa el reloj inyectado."""
    from fake_repos import InMemoryUserRepo
    from repo_contract import check_user_repo_contract

    check_user_repo_contract(InMemoryUserRepo)

    fixed = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    repo = InMemoryUserRepo(now=lambda: fixed)
    user = repo.create("reloj@example.test", "hash-sintetico", ["user"])
    assert user.created_at == fixed


# --------------------------------------------------------------------------- CA4

# Fragmentos sintéticos: cada línea marcada `# BAD` debe aparecer una vez.
GUARD_PRELUDE = """\
from psycopg import sql

QUERY = "select id from users where email = %s"
TABLE_Q = "select 1 from {}"
TWICE = "select 1"
TWICE = "select 2"


def build_query(value):
    return value
"""

GUARD_OK = """\
def ok(conn, cur, email, name):
    conn.execute("select 1")
    conn.execute("select id from users where email = %s", (email,))
    conn.execute(QUERY, (email,))
    cur.executemany(QUERY, [(email,)])
    cur.executemany("insert into t values (%s)", [(email,)])
    conn.execute(query="select 1")
    conn.execute(query=QUERY, params=(email,))
    conn.execute(sql.SQL("select 1"))
    conn.execute(sql.SQL(QUERY), (email,))
    conn.execute(sql.SQL("create schema {}").format(sql.Identifier(name)))
    conn.execute(sql.SQL(TABLE_Q).format(sql.Identifier(name)))
    conn.execute(sql.Composed([sql.SQL("select "), sql.Identifier(name), sql.SQL(" where x = "), sql.Placeholder(), sql.SQL(" and y = "), sql.Literal(1)]))
    conn.execute(query=sql.SQL("drop schema {} cascade").format(sql.Identifier(name)))
"""

GUARD_BAD = """\
def bad(conn, cur, email, name):
    conn.execute(f"select * from users where email = '{email}'")  # BAD
    conn.execute("select * from users where email = '%s'" % email)  # BAD
    conn.execute("select * from users where email = '" + email + "'")  # BAD
    conn.execute("select * from {}".format(name))  # BAD
    conn.execute(TABLE_Q.format(name))  # BAD
    conn.execute(sql.SQL(f"select * from {name}"))  # BAD
    conn.execute(sql.SQL(name))  # BAD
    conn.execute(sql.SQL(f"select {name}").format())  # BAD
    conn.execute(sql.Composed([sql.SQL(name)]))  # BAD
    local_q = "select 1"
    conn.execute(local_q)  # BAD
    conn.execute()  # BAD
    conn.execute(build_query(email))  # BAD
    cur.executemany(f"insert into t values ('{email}')", [])  # BAD
    conn.execute(query=f"select '{email}'")  # BAD
    conn.execute(TWICE)  # BAD
    conn.execute(email)  # BAD
"""

GUARD_DYNAMIC = """\
def run(conn, path):
    init_sql = path.read_text(encoding="utf-8")
    conn.execute(init_sql)  # DYN
"""


def _write(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(GUARD_PRELUDE + "\n\n" + body, encoding="utf-8")
    ast.parse(path.read_text(encoding="utf-8"))  # el fragmento es Python válido
    return path


def _marked(path: Path, marker: str) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [f"{path.name}:{i}" for i, ln in enumerate(lines, 1) if ln.endswith(marker)]


def _by_line(entries: list[str]) -> list[str]:
    return sorted(entries, key=lambda e: int(e.rsplit(":", 1)[1]))


def test_23_ca4_sql_guard_synthetic_fragments(tmp_path):
    """@23 CA4 check_parameterized_sql acepta SQL parametrizado y marca cada llamada prohibida sin texto SQL."""
    from sql_guard import check_parameterized_sql

    ok_path = _write(tmp_path, "frag_ok.py", GUARD_OK)
    assert check_parameterized_sql(ok_path) == []
    assert check_parameterized_sql(ok_path, allowed_dynamic=frozenset()) == []

    bad_path = _write(tmp_path, "frag_bad.py", GUARD_BAD)
    expected = _marked(bad_path, "# BAD")
    assert len(expected) == GUARD_BAD.count("# BAD")
    got = check_parameterized_sql(bad_path)
    assert isinstance(got, list)
    assert _by_line(got) == _by_line(expected), got
    for entry in got:
        assert ENTRY_RE.match(entry), entry
        assert entry.startswith("frag_bad.py:"), entry
        lowered = entry.lower()
        for word in ("select", "insert", "where", "from", "{", "'", '"'):
            assert word not in lowered, entry

    dyn_path = _write(tmp_path, "frag_dyn.py", GUARD_DYNAMIC)
    assert (
        check_parameterized_sql(dyn_path, allowed_dynamic=frozenset({"init_sql"})) == []
    )
    assert check_parameterized_sql(dyn_path) == _marked(dyn_path, "# DYN")
    assert check_parameterized_sql(dyn_path, allowed_dynamic=frozenset({"otro"})) == (
        _marked(dyn_path, "# DYN")
    )


def test_23_ca4_real_files_are_parameterized():
    """@23 CA4 repos_pg.py y tests_integration/conftest.py (con init_sql) pasan el verificador."""
    from sql_guard import check_parameterized_sql

    assert REPOS_PG_PY.is_file(), "falta server/repos_pg.py"
    assert INTEGRATION_CONFTEST.is_file(), "falta server/tests_integration/conftest.py"
    assert check_parameterized_sql(REPOS_PG_PY) == []
    assert (
        check_parameterized_sql(
            INTEGRATION_CONFTEST, allowed_dynamic=frozenset({"init_sql"})
        )
        == []
    )


# --------------------------------------------------------------------------- CA5


def test_23_ca5_psycopg_dependency():
    """@23 CA5 psycopg[binary] en dependencies, [tool.uv] intacto, uv.lock, test_01/test_04 y sha de test_19."""
    with PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    deps = data["project"]["dependencies"]
    # @24 CA15 suma argon2-cffi
    assert deps == [
        "fastapi",
        "pyyaml",
        "httpx",
        "psycopg[binary]",
        "argon2-cffi",
    ], deps
    names = {re.split(r"[\[<>=!~;\s]", d.strip(), maxsplit=1)[0].lower() for d in deps}
    assert names == {"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}, names

    uv = data["tool"]["uv"]
    assert uv["no-build"] is True
    assert uv["no-build-package"] == []
    assert uv["exclude-newer-package"] == {}
    assert uv["exclude-newer"] == "3 days"

    text = PYPROJECT.read_text(encoding="utf-8").splitlines()
    idx = next(i for i, ln in enumerate(text) if ln.startswith("dependencies"))
    assert text[idx - 1].strip() == "# @04 CA13"
    assert "@23 CA5" in text[idx], text[idx]

    lock_lines = UV_LOCK.read_text(encoding="utf-8").splitlines()
    assert 'name = "psycopg"' in lock_lines
    assert 'name = "psycopg-binary"' in lock_lines

    prefix = 'assert deps == {"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}'
    test_01 = (TESTS_DIR / "test_01_api_base.py").read_text(encoding="utf-8")
    assert any(ln.strip().startswith(prefix) for ln in test_01.splitlines())
    test_04 = (TESTS_DIR / "test_04_config_messages_fakes.py").read_text(
        encoding="utf-8"
    )
    assert '{"fastapi", "pyyaml", "httpx", "psycopg", "argon2-cffi"}' in test_04
    assert prefix in test_04

    import test_19_repo_layout as t19

    digest = hashlib.sha256(PYPROJECT.read_bytes()).hexdigest()
    assert t19.PYPROJECT_SHA256 == digest


# --------------------------------------------------------------------------- CA6

URL_ENV = "KB_TEST_DATABASE_URL"


@pytest.mark.parametrize(
    "env",
    [{}, {URL_ENV: ""}, {URL_ENV: "   "}, {URL_ENV: " \t\n"}],
    ids=["missing", "empty", "spaces", "whitespace"],
)
def test_23_ca6_require_test_database_url_and_message(env):
    """@23 CA6 sin KB_TEST_DATABASE_URL falla con el texto del catálogo; con valor lo devuelve tal cual."""
    conftest = _load_integration_conftest()
    expected = load_messages(MESSAGES_YAML).get("integration_missing_test_db_url")

    with pytest.raises(pytest.fail.Exception) as info:
        conftest.require_test_database_url(env)
    assert str(info.value) == expected
    assert info.value.msg == expected

    assert conftest.require_test_database_url({URL_ENV: "postgresql://x"}) == (
        "postgresql://x"
    )
    assert conftest.require_test_database_url({URL_ENV: " postgresql://x"}) == (
        " postgresql://x"
    )


def test_23_ca6_catalog_key_and_initdb_dir():
    """@23 CA6 clave integration_missing_test_db_url con `# @23 CA6` encima y en el subconjunto YAML; INITDB_DIR."""
    from test_17_chat_screen import _YAML_SUBSET_LINE

    line = (
        'integration_missing_test_db_url: "Falta KB_TEST_DATABASE_URL en .env: las '
        "pruebas de integración necesitan la base de pruebas (ver docs/manuals/api.md "
        '§3)."'
    )
    lines = MESSAGES_YAML.read_text(encoding="utf-8").splitlines()
    assert lines.count(line) == 1, "falta la clave exacta en es-CL.yaml"
    idx = lines.index(line)
    assert lines[idx - 1].strip() == "# @23 CA6", lines[idx - 1]
    assert _YAML_SUBSET_LINE.match(line)

    conftest = _load_integration_conftest()
    assert Path(conftest.INITDB_DIR) == ROOT / "deploy" / "initdb"


def test_23_ca6_connect_error_hides_url():
    """@23 CA6 open_test_connection convierte cualquier error en test_db_connect_failed sin URL ni contraseña."""
    conftest = _load_integration_conftest()
    sentinel = "Centinela-PW-ca6-7f3e"
    url = f"postgresql://kb:{sentinel}@127.0.0.1:5433/kb"
    calls: list[tuple[tuple, dict]] = []

    def failing_connect(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError(f"connection failed for {url} (password {sentinel})")

    with pytest.raises(pytest.fail.Exception) as info:
        conftest.open_test_connection(url, connect=failing_connect)

    exc = info.value
    assert str(exc) == "test_db_connect_failed"
    assert exc.msg == "test_db_connect_failed"
    assert exc.pytrace is False
    assert exc.__cause__ is None
    assert exc.__suppress_context__ is True
    for text in (str(exc), repr(exc)):
        assert url not in text
        assert sentinel not in text

    assert len(calls) == 1, calls
    args, kwargs = calls[0]
    assert args == (url,) and kwargs == {"autocommit": True}, calls


# --------------------------------------------------------------------------- CA7

TEST_INTEGRATION_LAST = (
    "\t@cd server && exec uv run --env-file ../.env pytest -q -c pyproject.toml "
    "--rootdir=. tests_integration"
)


def test_23_ca7_test_integration_target():
    """@23 CA7 objetivo test-integration con cabecera @23 CA7, receta de 3 líneas, .PHONY y test intacto."""
    targets = make_targets()
    assert "test-integration" in targets, sorted(targets)
    header, recipe = targets["test-integration"]
    assert "# @23 CA7" in header, header
    assert len(recipe) == 3, recipe
    assert recipe[0] == API_DEV_RECIPE[0]
    assert recipe[1] == API_DEV_RECIPE[1]
    assert recipe[2] == TEST_INTEGRATION_LAST, recipe[2]

    phony = [ln for ln in make_lines() if ln.startswith(".PHONY:")]
    assert len(phony) == 1, phony
    assert "test-integration" in phony[0].split(":", 1)[1].split()

    assert "test-integration" in ENV_TARGETS

    import test_22_postgres_local as t22

    doc = t22.test_22_ca2_test_21_env_targets_extended.__doc__ or ""
    assert "exactamente" not in doc, doc
    assert "incluye" in doc, doc
    src = inspect.getsource(t22.test_22_ca2_test_21_env_targets_extended)
    assert '{"api-dev", "db-up", "db-down", "db-reset"} <= t21.ENV_TARGETS' in src

    test_header, test_recipe = targets["test"]
    assert test_header == FROZEN_TARGETS["test"][0]
    assert tuple(test_recipe) == FROZEN_TARGETS["test"][1]
    for ln in (test_header, *test_recipe):
        assert "tests_integration" not in ln, ln


# --------------------------------------------------------------------------- CA8


def test_23_ca8_env_example_and_manual_vars():
    """@23 CA8 .env.example con DATABASE_URL= y KB_TEST_DATABASE_URL= tras `# @23 CA8`; manual §2 sin valores."""
    example = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    for var in ("DATABASE_URL=", "KB_TEST_DATABASE_URL="):
        idxs = [i for i, ln in enumerate(example) if ln == var]
        assert len(idxs) == 1, (var, example)
        i = idxs[0]
        assert i > 0
        prev = example[i - 1]
        assert prev.lstrip().startswith("#") and "# @23 CA8" in prev, (var, prev)

    import test_22_postgres_local as t22

    src = inspect.getsource(t22.test_22_ca5_manual_and_env_example)
    assert '"DATABASE_URL" not in example_text' not in src
    assert '"KB_TEST_DATABASE_URL" not in example_text' not in src
    assert 'example[i + 1] == "POSTGRES_PASSWORD="' in src

    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")
    s2 = section(manual, "2. Variables de entorno")
    assert s2, "falta la sección ## 2. Variables de entorno"
    assert "DATABASE_URL" in s2.replace("KB_TEST_DATABASE_URL", "")
    assert "KB_TEST_DATABASE_URL" in s2
    for ln in manual.splitlines():
        assert not re.search(r"(DATABASE_URL|KB_TEST_DATABASE_URL)=\S", ln), ln


# --------------------------------------------------------------------------- CA9


def test_23_ca9_manual_lists_repo_modules():
    """@23 CA9 manual §1 con repos.py y repos_pg.py, §3 con make test-integration y formato 5433, §9 fila @23."""
    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")

    s1 = section(manual, "1. Componentes (`server/`)")
    assert s1, "falta la sección ## 1. Componentes (`server/`)"
    assert "server/repos.py" in s1
    assert "server/repos_pg.py" in s1

    s3 = section(manual, "3. Cómo levantarla")
    assert s3, "falta la sección ## 3. Cómo levantarla"
    assert "make test-integration" in s3
    assert "KB_TEST_DATABASE_URL" in s3
    assert "postgresql://kb:<contraseña>@127.0.0.1:5433/kb" in s3
    assert "eso llega con @23" not in s3
    assert "eso llega con @23" not in manual

    s9 = section(manual, "9. Rutas y funcionalidades futuras")
    rows = [ln.strip() for ln in s9.splitlines() if ln.lstrip().startswith("|")]
    header = [c.strip() for c in rows[0].strip("|").split("|")]
    spec_col = header.index("Spec")
    rows_23 = [
        r
        for r in rows
        if "server/repos.py" in r
        and "@23" in [c.strip() for c in r.strip("|").split("|")][spec_col]
    ]
    assert len(rows_23) == 1, rows
    assert "@22" not in rows_23[0], rows_23[0]

    legacy = [
        r for r in rows if "`server/` repositorio + migraciones SQL (Postgres)" in r
    ]
    assert len(legacy) == 1, rows
    cells = [c.strip() for c in legacy[0].strip("|").split("|")]
    assert cells[-1] == "idea", cells
    assert legacy[0] == (
        "| `server/` repositorio + migraciones SQL (Postgres) | Usuarios, roles, "
        "sesiones y eventos de auditoría detrás de un protocolo (doble en memoria "
        "para tests). | Postgres + repositorio | idea |"
    )
