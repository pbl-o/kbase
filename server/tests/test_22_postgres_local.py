"""Tests de @22: Postgres local en compose con esquema inicial por SQL de inicio.

Plan: docs/plans/specs/beta-2-0/22-postgres-repo-migraciones.md.
Solo leen archivos (YAML y texto): deploy/compose.yaml, deploy/initdb/, el
Makefile, server/main.py, server/bootstrap.py, el manual y el ejemplo de entorno.
No ejecutan docker ni make, no abren el archivo de entorno real. Sin red.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from conftest import require_local_doc
from test_21_secrets_stage1 import (
    API_DEV_RECIPE,
    FROZEN_TARGETS,
    make_lines,
    make_targets,
    section,
)

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose.yaml"
INITDB_DIR = ROOT / "deploy" / "initdb"
INITDB_SQL = INITDB_DIR / "0001_users_roles.sql"
MAIN_PY = ROOT / "server" / "main.py"
BOOTSTRAP_PY = ROOT / "server" / "bootstrap.py"
API_MANUAL = ROOT / "docs" / "manuals" / "api.md"
ENV_EXAMPLE = ROOT / ".env.example"

COMPOSE_CMD = (
    "uv run --env-file .env --no-project docker compose -f deploy/compose.yaml"
)
DB_RECIPES = {
    "db-up": (f"\t@exec {COMPOSE_CMD} up -d postgres",),
    "db-down": (f"\t@exec {COMPOSE_CMD} down",),
    "db-reset": (
        f"\t@{COMPOSE_CMD} down -v",
        f"\t@exec {COMPOSE_CMD} up -d postgres",
    ),
}

MANUAL_ROW_22 = (
    "| `make db-up` / `make db-down` / `make db-reset` | Postgres local en compose "
    "con esquema inicial por SQL de inicio (solo con volumen vacío). | @22 | hecho |"
)

SQL_ROLES = "create table roles ( name text primary key );"
SQL_USERS = (
    "create table users ( id uuid primary key, email text not null unique, "
    "password_hash text not null, created_at timestamptz not null default now(), "
    "disabled_at timestamptz null );"
)
SQL_USER_ROLES = (
    "create table user_roles ( user_id uuid not null references users(id) "
    "on delete cascade, role text not null references roles(name), "
    "primary key (user_id, role) );"
)
SQL_INSERT_ROLES = "insert into roles (name) values ('admin'), ('user');"


def normalized_sql(text: str) -> str:
    """Quita líneas que empiezan con `--`, pasa a minúsculas y colapsa espacios."""
    kept = [ln for ln in text.splitlines() if not ln.lstrip().startswith("--")]
    return re.sub(r"\s+", " ", " ".join(kept).lower()).strip()


# --------------------------------------------------------------------------- CA1


def test_22_ca1_compose_postgres_service():
    """@22 CA1 compose: solo postgres, imagen 18 con digest, entorno sin valor literal, 127.0.0.1, volúmenes y healthcheck."""
    assert COMPOSE.is_file(), "falta deploy/compose.yaml"
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(data, dict), data

    services = data.get("services")
    assert isinstance(services, dict) and set(services) == {"postgres"}, services
    pg = services["postgres"]

    assert re.fullmatch(r"postgres:18@sha256:[0-9a-f]{64}", str(pg.get("image"))), (
        pg.get("image")
    )

    env = pg.get("environment")
    assert isinstance(env, dict), env
    assert set(env) == {"POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD"}, env
    assert env["POSTGRES_USER"] == "kb"
    assert env["POSTGRES_DB"] == "kb"
    assert re.fullmatch(
        r"\$\{POSTGRES_PASSWORD:\?[^}]*\}", str(env["POSTGRES_PASSWORD"])
    ), env["POSTGRES_PASSWORD"]

    assert pg.get("ports") == ["127.0.0.1:5433:5432"], pg.get("ports")

    volumes = pg.get("volumes")
    assert isinstance(volumes, list) and len(volumes) == 2, volumes
    assert sorted(volumes) == sorted(
        ["pgdata:/var/lib/postgresql", "./initdb:/docker-entrypoint-initdb.d:ro"]
    ), volumes
    for vol in volumes:
        assert "/var/lib/postgresql/data" not in vol, vol

    top_volumes = data.get("volumes")
    assert isinstance(top_volumes, dict) and "pgdata" in top_volumes, top_volumes

    test = (pg.get("healthcheck") or {}).get("test")
    items = [test] if isinstance(test, str) else list(test or [])
    assert any("pg_isready" in str(item) for item in items), test


# --------------------------------------------------------------------------- CA2


def test_22_ca2_db_make_targets():
    """@22 CA2 db-up/db-down/db-reset: cabecera etiquetada, validación de .env de @21 y recetas exactas."""
    targets = make_targets()
    for name, tail in DB_RECIPES.items():
        assert name in targets, (name, sorted(targets))
        header, recipe = targets[name]
        assert "# @22 CA2" in header, header
        if name == "db-reset":
            assert "destructivo" in header, header
        assert len(recipe) == 2 + len(tail), (name, recipe)
        assert recipe[0] == API_DEV_RECIPE[0], (name, recipe[0])
        assert recipe[1] == API_DEV_RECIPE[1], (name, recipe[1])
        assert tuple(recipe[2:]) == tail, (name, recipe[2:])


def test_22_ca2_down_v_only_in_db_reset():
    """@22 CA2 `down -v` aparece en el Makefile solo dentro de la receta de db-reset."""
    reset_recipe = set(make_targets().get("db-reset", ("", []))[1])
    hits = [ln for ln in make_lines() if "down -v" in ln]
    assert hits, "ninguna línea con down -v"
    for ln in hits:
        assert ln in reset_recipe, ln


def test_22_ca2_phony_and_frozen_targets():
    """@22 CA2 .PHONY incluye db-* y los cinco de @21; test, lint y eval intactos y sin docker."""
    phony = [ln for ln in make_lines() if ln.startswith(".PHONY:")]
    assert len(phony) == 1, phony
    names = set(phony[0].split(":", 1)[1].split())
    for name in (
        "test",
        "lint",
        "eval",
        "api-dev",
        "web-dev",
        "db-up",
        "db-down",
        "db-reset",
    ):
        assert name in names, (name, phony[0])

    targets = make_targets()
    for name, (header, recipe) in FROZEN_TARGETS.items():
        got_header, got_recipe = targets[name]
        assert got_header == header, (name, got_header)
        assert tuple(got_recipe) == recipe, (name, got_recipe)
        for ln in (got_header, *got_recipe):
            assert "docker" not in ln, (name, ln)


def test_22_ca2_test_21_env_targets_extended():
    """@22 CA2 ENV_TARGETS de test_21 incluye {api-dev, db-up, db-down, db-reset} (@23 CA7)."""
    import test_21_secrets_stage1 as t21

    assert {"api-dev", "db-up", "db-down", "db-reset"} <= t21.ENV_TARGETS


# --------------------------------------------------------------------------- CA3


def test_22_ca3_initdb_schema():
    """@22 CA3 SQL de inicio: tres tablas exactas, solo el insert de roles, sin schema_migrations."""
    assert INITDB_SQL.is_file(), "falta deploy/initdb/0001_users_roles.sql"
    sql = normalized_sql(INITDB_SQL.read_text(encoding="utf-8"))

    for stmt in (SQL_ROLES, SQL_USERS, SQL_USER_ROLES, SQL_INSERT_ROLES):
        assert stmt in sql, stmt
    assert sql.count("create table") == 3, sql
    assert sql.count("insert into") == 1, sql
    assert "insert into users" not in sql
    assert "insert into user_roles" not in sql
    assert "schema_migrations" not in sql

    entries = sorted(p.name for p in INITDB_DIR.iterdir())
    # @24 CA1 suma 0002_sessions_audit.sql
    assert entries == ["0001_users_roles.sql", "0002_sessions_audit.sql"], entries


# --------------------------------------------------------------------------- CA4


def test_22_ca4_app_does_not_create_tables():
    """@22 CA4 server/main.py y server/bootstrap.py no contienen `create\\s+table` (sin distinguir mayúsculas)."""
    for path in (MAIN_PY, BOOTSTRAP_PY):
        text = path.read_text(encoding="utf-8")
        assert re.search(r"create\s+table", text, re.IGNORECASE) is None, path.name


# --------------------------------------------------------------------------- CA5


def test_22_ca5_manual_and_env_example():
    """@22 CA5 manual §2, §3 y fila §9 en hecho; .env.example con POSTGRES_PASSWORD= tras `# @22 CA5`."""
    example_text = ENV_EXAMPLE.read_text(encoding="utf-8")
    example = example_text.splitlines()
    pairs = [
        i
        for i in range(len(example) - 1)
        if example[i].lstrip().startswith("#")
        and "# @22 CA5" in example[i]
        and example[i + 1] == "POSTGRES_PASSWORD="
    ]
    assert len(pairs) == 1, example

    require_local_doc(API_MANUAL)  # manuales locales desde 2026-12-15
    manual = API_MANUAL.read_text(encoding="utf-8")

    s2 = section(manual, "2. Variables de entorno")
    assert s2, "falta la sección ## 2. Variables de entorno"
    assert "POSTGRES_PASSWORD" in s2

    s3 = section(manual, "3. Cómo levantarla")
    assert s3, "falta la sección ## 3. Cómo levantarla"
    for needle in (
        "make db-up",
        "make db-down",
        "make db-reset",
        "deploy/initdb/0001_users_roles.sql",
        "volumen vacío",
        "destructivo",
        "127.0.0.1:5433",
    ):
        assert needle in s3, needle

    for ln in manual.splitlines():
        assert not re.search(r"POSTGRES_PASSWORD=\S", ln), ln

    s9_lines = [
        ln.strip()
        for ln in section(manual, "9. Rutas y funcionalidades futuras").splitlines()
    ]
    assert MANUAL_ROW_22 in s9_lines, s9_lines
    assert any(
        "`server/` repositorio + migraciones SQL (Postgres)" in ln for ln in s9_lines
    ), s9_lines
