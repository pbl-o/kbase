# Plan: @22 · Postgres en compose, repositorio de usuarios y migraciones SQL
<!-- Archivo: docs/plans/specs/beta-2-0/22-postgres-repo-migraciones.md · Plantilla v1.3 -->
Spec: @22 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- Las sesiones Admin/User necesitan dónde guardar usuarios y roles. Decisión de la persona (2026-12-07, no se reabre): Postgres desde ya (`docs/reports/2026-12-07-plan-sesiones-roles.md` §4, §10, §11).
- Esta spec deja la base lista y vacía de usuarios: servicio `postgres` en `deploy/compose.yaml`, migraciones SQL numeradas (`users`, `roles`, `user_roles`), un runner mínimo propio, el protocolo `UserRepo` con su doble en memoria para tests y su versión Postgres. Sesiones y auditoría van en @23; el alta de usuarios en @26.
- **Runner propio vs herramienta:** se elige runner propio (~100 líneas en `server/migrate.py`): SQL plano, sin dependencia nueva (regla 9), sin generación automática de esquemas y fácil de auditar. Alembic o yoyo agregarían paquetes y un DSL que esta etapa no necesita.
- Depende de: @20, @21 (patrón de recetas con entorno) · Toca contratos fijos: ninguno.
- Tests existentes que fijan lo que esta spec cambia: `test_01_ca1` (conjunto exacto de dependencias de runtime) y `test_19_ca7` (`PYPROJECT_SHA256` de `server/pyproject.toml`). Se ajustan en el mismo commit (ver §2).

## 1. Historia de usuario (Funcional)
- **Como** desarrollador
- **Quiero** una base de datos local con las tablas de usuarios y roles, creada con un comando y sin contraseñas en el repo
- **Para** que las siguientes specs (login, roles, alta de usuarios) tengan dónde guardar cuentas, y poder probarlas sin base de datos en `make test`

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `deploy/compose.yaml`, cuando se parsea como YAML, entonces `services` tiene solo la clave `postgres`; su `image` empieza con `postgres:` y no termina en `:latest`; `environment.POSTGRES_PASSWORD` calza con `^\$\{POSTGRES_PASSWORD:\?[^}]*\}$` (sin valor literal); `environment.POSTGRES_USER` y `environment.POSTGRES_DB` valen `kb`; `ports` es exactamente `["127.0.0.1:5432:5432"]`; hay un volumen con nombre `pgdata` montado en `/var/lib/postgresql/data` y declarado en `volumes` de primer nivel; y `healthcheck.test` contiene `pg_isready`.
- [ ] CA2 · Dado el `Makefile`, cuando se leen los objetivos `db-up`, `migrate` y `test-integration`, entonces cada cabecera lleva `# @22 CAx`, cada receta sigue el patrón de @21 (`@test -f .env || …` y luego `@set -a; . ./.env; set +a; …`), y terminan en, respectivamente, `exec docker compose -f deploy/compose.yaml up -d postgres`, `cd server && exec uv run python -m migrate` y `cd server && exec uv run pytest -q -c pyproject.toml --rootdir=. tests_integration`; `.PHONY` los incluye; `ENV_TARGETS` de `test_21` se amplía con los tres; y la receta de `test` no cambia ni menciona `tests_integration`.
- [ ] CA3 · Dado `server/migrations/0001_users_roles.sql`, cuando se lee, entonces crea `roles(name text primary key)`, `users(id uuid primary key, email text not null unique, password_hash text not null, created_at timestamptz not null default now(), disabled_at timestamptz null)` y `user_roles(user_id uuid not null references users(id) on delete cascade, role text not null references roles(name), primary key (user_id, role))`; inserta en `roles` exactamente `admin` y `user`; y no contiene `INSERT INTO users` ni `INSERT INTO user_roles`.
- [ ] CA4 · Dada una carpeta de migraciones en `tmp_path`, cuando se llama `discover(dir)`, entonces devuelve las migraciones ordenadas por versión con su `checksum` sha256; y levanta `MigrationError` con código `bad_filename` (nombre que no calza `^\d{4}_[a-z0-9_]+\.sql$`), `duplicate_version` (dos archivos con la misma versión) o `version_gap` (versiones no contiguas desde `0001`).
- [ ] CA5 · Dada una conexión doble (`FakeConnection`) y migraciones `0001`, `0002`, cuando se llama `apply(conn, migrations)` sobre una base vacía, entonces crea `schema_migrations` si no existe, toma `pg_advisory_xact_lock(MIGRATION_LOCK_ID)`, ejecuta ambas en orden dentro de una sola transacción, registra `version`, `name` y `checksum`, y devuelve `[1, 2]`; una segunda llamada devuelve `[]` sin ejecutar SQL de migraciones; si el checksum guardado de una versión aplicada difiere del archivo, levanta `MigrationError("checksum_mismatch")` sin ejecutar nada; si la base tiene una versión aplicada que no existe en la carpeta, levanta `MigrationError("unknown_applied_version")`; y si una migración falla, la transacción se revierte y no se registra ninguna versión.
- [ ] CA6 · Dado `python -m migrate` (función `main(env, connect)`), cuando falta `DATABASE_URL`, entonces sale con código 2 e imprime solo `migrate_failed code=missing_database_url`; cuando la conexión falla, imprime solo `migrate_failed code=database_unavailable`; cuando aplica, imprime `migrate_ok applied=<versiones>`; y en ningún caso la salida (stdout, stderr, logs) contiene el valor de `DATABASE_URL` (el test usa un valor falso con una marca y comprueba que la marca no aparece).
- [ ] CA7 · Dado `InMemoryUserRepo` (en `server/tests/fakes.py`) pasado por `check_user_repo_contract(make_repo)` (en `server/tests/repo_contract.py`), cuando se ejercita, entonces: `create(email, password_hash, roles)` devuelve un `User` con `id` UUID, `email` normalizado (`strip().lower()`), `roles` como `frozenset` y `disabled_at=None`; `get_by_email` encuentra sin distinguir mayúsculas; `get_by_id` de un id inexistente devuelve `None`; un email repetido levanta `DuplicateEmail`; un rol fuera de `admin|user` levanta `UnknownRole` sin crear el usuario; `roles` vacío levanta `ValueError`; `update_password_hash` cambia solo el hash; y `repr(user)` no contiene el hash.
- [ ] CA8 · Dado `PostgresUserRepo` (en `server/repos_pg.py`), cuando se corre `make test-integration` con `KB_TEST_DATABASE_URL` definido, entonces pasa el mismo `check_user_repo_contract` contra un esquema temporal `test_<hex>` creado con las migraciones reales y borrado al terminar; y sin `KB_TEST_DATABASE_URL` los tests de integración fallan con el mensaje `falta KB_TEST_DATABASE_URL` (no se saltan en silencio). Además, en `make test`, un test de texto comprueba que `server/repos_pg.py` y `server/migrate.py` no arman SQL con f-strings, `%` ni `.format(` sobre valores (solo parámetros `%s` de psycopg).
- [ ] CA9 · Dado `server/pyproject.toml`, cuando se lee, entonces `dependencies` es `["fastapi", "pyyaml", "httpx", "psycopg[binary]"]` (P1), `exclude-newer-package` y `no-build-package` siguen vacíos, `uv.lock` incluye `psycopg` y `psycopg-binary`; `test_01_ca1` espera `{"fastapi", "pyyaml", "httpx", "psycopg"}` y `test_19_ca7` fija el nuevo sha256.
- [ ] CA10 · Dado `docs/manuals/api.md`, cuando se lee, entonces §1 lista `server/migrate.py`, `server/repos.py` y `server/repos_pg.py`; §2 lista `DATABASE_URL`, `POSTGRES_PASSWORD` y `KB_TEST_DATABASE_URL` sin valores; y §9 marca la fila de repositorio + migraciones con `@22`. Dado `.env.example`, contiene las líneas `DATABASE_URL=`, `POSTGRES_PASSWORD=` y `KB_TEST_DATABASE_URL=` sin valor.

### Qué NO debe ocurrir ni revelarse
- [ ] Contraseñas, URLs de conexión con credenciales o usuarios semilla en git, en `deploy/compose.yaml`, en migraciones, en tests o en la salida de `migrate`.
- [ ] Que la app (`server/main.py`, `server/bootstrap.py`) cree o altere tablas al arrancar.
- [ ] Que `make test` necesite Docker, Postgres o red.
- [ ] Que Postgres quede expuesto fuera de `127.0.0.1`.
- [ ] Que se edite una migración ya aplicada sin que el runner lo detecte.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make db-up` y luego `make migrate` en una base nueva | `migrate_ok applied=1` |
| `make migrate` otra vez | `migrate_ok applied=` (nada pendiente) |
| `0001_users_roles.sql` editado tras aplicarlo | `migrate_failed code=checksum_mismatch`, exit ≠ 0 |
| `make migrate` sin `.env` | `falta .env en la raíz (ver .env.example)`, exit 2 |
| `repo.create("Ana@Example.test", h, {"user"})` y `get_by_email("ana@example.test")` | el mismo `User` |
| Caso "sin cobertura" (no aplica: esta spec no toca el chat, `retrieve` ni `no_answer`) | — |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# server/repos.py  (@22 CA7) — sin psycopg
ROLES: tuple[str, ...] = ("admin", "user")
class DuplicateEmail(Exception): ...
class UnknownRole(Exception): ...
def normalize_email(email: str) -> str  # strip().lower()

@dataclass(frozen=True)
class User:
    id: uuid.UUID
    email: str
    password_hash: str = field(repr=False)
    created_at: datetime
    disabled_at: datetime | None
    roles: frozenset[str]

class UserRepo(Protocol):
    def create(self, email: str, password_hash: str, roles: Iterable[str]) -> User: ...
    def get_by_email(self, email: str) -> User | None: ...
    def get_by_id(self, user_id: uuid.UUID) -> User | None: ...
    def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None: ...

# server/repos_pg.py  (@22 CA8)
class PostgresUserRepo:  # implementa UserRepo
    def __init__(self, connect: Callable[[], "psycopg.Connection"]) -> None: ...

# server/migrate.py  (@22 CA4 CA5 CA6)
MIGRATIONS_DIR: Path            # server/migrations
MIGRATION_LOCK_ID: int          # constante para pg_advisory_xact_lock
MIGRATE_CODES = ("bad_filename", "duplicate_version", "version_gap", "checksum_mismatch",
                 "unknown_applied_version", "missing_database_url", "database_unavailable",
                 "migration_failed")
@dataclass(frozen=True)
class Migration: version: int; name: str; sql: str; checksum: str
class MigrationError(Exception): code: str
def discover(directory: Path) -> list[Migration]
def apply(conn, migrations: Sequence[Migration]) -> list[int]
def main(env: Mapping[str, str] | None = None, connect=None) -> int
```
- Tabla del runner: `schema_migrations(version int primary key, name text not null, checksum text not null, applied_at timestamptz not null default now())`.
- `id` de usuarios: `uuid.uuid4()` en Python (mismo comportamiento en el doble y en Postgres; sin extensiones).
- `KB_TEST_DATABASE_URL`: lo leen solo los tests de `server/tests_integration/` (conftest crea `test_<hex>`, fija `search_path`, aplica migraciones y borra el esquema).

### Archivos a crear / modificar
- `deploy/compose.yaml` (nuevo; se borra `deploy/.gitkeep`)
- `server/migrations/0001_users_roles.sql` (nuevo)
- `server/migrate.py`, `server/repos.py`, `server/repos_pg.py` (nuevos)
- `server/tests/fakes.py` (`InMemoryUserRepo`, `FakeConnection`) · `server/tests/repo_contract.py` (nuevo, no se colecta) · `server/tests/test_22_postgres_repo.py` (nuevo)
- `server/tests_integration/conftest.py`, `server/tests_integration/test_22_pg_integration.py` (nuevos; fuera de `make test`)
- `Makefile` (`db-up`, `migrate`, `test-integration`, `.PHONY`) · `server/tests/test_21_secrets_stage1.py` (`ENV_TARGETS`)
- `server/pyproject.toml`, `server/uv.lock` · `server/tests/test_01_api_base.py` (CA1) · `server/tests/test_19_repo_layout.py` (sha)
- `.env.example` · `docs/manuals/api.md`
- **Tamaño:** toca más de 5 archivos, pero es una sola pieza de backend/infra (sin client, sin rutas HTTP, sin contratos fijos); dividirla dejaría el repositorio sin esquema o el esquema sin consumidor. Estimado: 1–2 sesiones.

### Dependencias (completar o escribir "ninguna")
| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `psycopg[binary]` (trae `psycopg` y `psycopg-binary`) | la que resuelva `uv lock` con `exclude-newer = "3 days"`; se anota en el commit | Driver de Postgres v3 (§10 del diseño) | `psycopg` sin `binary` + libpq del sistema (P1); `asyncpg` (API distinta, sin protocolo DB-API) | LGPL-3.0 (verificar en el lock; P2) | No: solo wheels (`no-build = true`); si no hay wheel para la plataforma, `uv lock` falla y se vuelve a P1 | se verifica con `uv lock` (≥ 3 días) |
- Transitivas esperadas: `typing-extensions` (si aplica a la versión de Python). Se listan en el commit tal como queden en `uv.lock`.
- Imagen `postgres:<versión>` de Docker Hub: no es paquete del proyecto; versión en P3.
- No se editan `exclude-newer-package`, `no-build-package`, `allowBuilds` ni `minimumReleaseAgeExclude`.

### Casos borde
- Dos `make migrate` simultáneos → el segundo espera el advisory lock y luego no aplica nada.
- Carpeta de migraciones vacía → `apply` devuelve `[]` (solo crea `schema_migrations`).
- Archivo `.sql` con fin de línea CRLF → el checksum se calcula sobre los bytes tal cual; cambiar finales de línea cuenta como edición.
- Email con espacios o mayúsculas → se normaliza antes de buscar y de guardar; la unicidad se aplica al valor normalizado.
- `DATABASE_URL` con caracteres especiales → se pasa tal cual a `psycopg.connect`; nunca se imprime ni se parsea en el código.
- `deploy/compose.yaml` sin `POSTGRES_PASSWORD` en el entorno → `docker compose` falla por `:?` antes de crear el contenedor.

### Fuera de alcance de este ticket
- Tablas `sessions` y `audit_events`, `SessionRepo`, `AuditRepo` (@23); alta de usuarios (@26).
- Workflow de CI con `services: postgres` (etapa posterior, `docs/manuals/github-actions.md` §8).
- Servicios `caddy`, `server`, `client` en compose; pool de conexiones; mover trazas a Postgres.
- Secretos etapa 2 (sops + age).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @22`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @22` (al menos uno por CA, etiquetados `@22 CAx`) — `make test` en verde, sin Docker ni red.
- [ ] `make test-integration` en verde contra el Postgres de `make db-up` (lo corre una persona).
- [ ] `/eval-runner @22`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @22` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@22]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| infra | `deploy/compose.yaml` | servicio `postgres` (`# @22 CA1`) | CA1 | planificado |
| código | `Makefile` | objetivos `db-up`, `migrate`, `test-integration` | CA2 | planificado |
| migración | `server/migrations/0001_users_roles.sql` | `roles`, `users`, `user_roles` (`-- @22 CA3`) | CA3 | planificado |
| código | `server/migrate.py` | `discover()` | CA4 | planificado |
| código | `server/migrate.py` | `apply()`, `MIGRATION_LOCK_ID` | CA5 | planificado |
| código | `server/migrate.py` | `main()`, `MIGRATE_CODES` | CA6 | planificado |
| código | `server/repos.py` | `User`, `UserRepo`, `normalize_email`, `DuplicateEmail`, `UnknownRole`, `ROLES` | CA7 | planificado |
| código | `server/repos_pg.py` | `PostgresUserRepo` | CA8 | planificado |
| código | `server/tests/fakes.py` | `InMemoryUserRepo`, `FakeConnection` | CA5, CA7 | planificado |
| código | `server/tests/repo_contract.py` | `check_user_repo_contract()` | CA7, CA8 | planificado |
| deps | `server/pyproject.toml`, `server/uv.lock` | `psycopg[binary]` | CA9 | planificado |
| doc | `.env.example`, `docs/manuals/api.md` | variables y módulos | CA10 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca1_compose_postgres_service` | CA1 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca2_make_targets_with_env` | CA2 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `ENV_TARGETS` ampliado | CA2 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca3_migration_0001_schema` | CA3 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca4_discover_order_and_errors` | CA4 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca5_apply_idempotent_checksum_rollback` | CA5 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca6_main_codes_never_print_url` | CA6 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca7_in_memory_user_repo_contract` | CA7 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca8_sql_is_parameterized` | CA8 | planificado |
| test | `server/tests_integration/test_22_pg_integration.py` | `test_22_ca8_postgres_user_repo_contract`, `test_22_ca8_migrate_real_db` | CA8 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca9_psycopg_dependency` | CA9 | planificado |
| test | `server/tests/test_01_api_base.py`, `server/tests/test_19_repo_layout.py` | ajuste de `test_01_ca1` y `PYPROJECT_SHA256` | CA9 | planificado |
| test | `server/tests/test_22_postgres_repo.py` | `test_22_ca10_manual_and_env_example` | CA10 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: ¿`psycopg[binary]` (wheel con libpq incluida, cómodo para dev) o `psycopg` + libpq del sistema (más liviano en contenedores)? El plan asume `binary`.]
- [PREGUNTA P2: ¿se acepta la licencia LGPL-3.0 de psycopg para este proyecto?]
- [PREGUNTA P3: ¿qué versión mayor de la imagen `postgres` se fija (y si se fija por digest)?]
- [PREGUNTA P4: ¿se confirma normalizar emails con `strip().lower()` (unicidad sin distinguir mayúsculas)?]
