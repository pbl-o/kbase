# Plan: @23 · Login, logout, `/v1/me` y sesiones por cookie; `/chat/stream` exige sesión
<!-- Archivo: docs/plans/specs/beta-2-0/23-login-sesiones.md · Plantilla v1.3 -->
Spec: @23 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- Diseño: `docs/reports/2026-12-07-plan-sesiones-roles.md` §4 (tablas `sessions` y `audit_events`), §5 (flujo de autenticación), §8 (casos de escalada que tocan sesión) y §11 (`SESSION_SECRET`). Decisiones de la persona (no se reabren): Postgres ya, Admin y User, secretos "usar sin ver", sin historial de chat.
- **División:** el pedido incluye además el **límite de intentos de login** (por IP y por cuenta). Se propone separarlo en `@new` sugerido (**@27 · Límite de intentos de login**, depende de @23) porque requiere decidir cómo se obtiene la IP real detrás del rewrite de Next y de Caddy (P4) y dónde viven los contadores (memoria o Postgres). Este plan es la primera parte y deja `ip_hash` en `audit_events` listo para @27.
- Depende de: @22 (repositorio, migraciones, `psycopg`), @21 (recetas con entorno) · Toca contratos fijos: **sí, el acceso a `POST /chat/stream`**: pasa a exigir sesión (401 sin cookie válida) y un `Origin` permitido (403). Los eventos SSE, su orden y sus datos **no** cambian. Motivo: §3 del diseño ("Chat con sesión. Sin sesión → 401"). Además, `server/main.py` pasa un `access_id` opaco a `ChatService.events` (hoy `None`, decisión @12 P2 / @15 D3), dentro del contrato de logs (solo metadatos).
- Efecto conocido: desde el commit de @23 hasta @25, la página de chat recibe 401 y muestra el error genérico, porque aún no hay pantalla de login. Se registra como riesgo `R-chat-401` (ver CA15).

## 1. Historia de usuario (Funcional)
- **Como** persona con una cuenta (Admin o User)
- **Quiero** entrar con mi email y contraseña, salir cuando termine y que el chat solo funcione con mi sesión
- **Para** que solo quienes tienen cuenta usen el asistente y que cada pregunta quede asociada a un identificador anónimo, no a mi email

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `server/migrations/0002_sessions_audit.sql`, cuando se lee, entonces crea `sessions(id_hash text primary key, user_id uuid not null references users(id) on delete cascade, created_at timestamptz not null, expires_at timestamptz not null, absolute_expires_at timestamptz not null, revoked_at timestamptz null, last_seen_at timestamptz not null)` y `audit_events(id bigserial primary key, at timestamptz not null default now(), actor_id uuid null references users(id) on delete set null, event text not null, target text null, ip_hash text null)`; y ninguna de las dos tiene columnas `password`, `token`, `cookie`, `question` ni `email`.
- [ ] CA2 · Dados `InMemorySessionRepo` e `InMemoryAuditRepo` (en `server/tests/fakes.py`) pasados por `check_session_repo_contract` y `check_audit_repo_contract` (en `server/tests/repo_contract.py`), cuando se ejercitan, entonces `create`/`get`/`touch`/`revoke` de sesiones y `record` de auditoría cumplen las firmas de §2; `record` con un `event` fuera de `AUDIT_EVENTS` levanta `ValueError`; y con `make test-integration`, `PostgresSessionRepo` y `PostgresAuditRepo` pasan los mismos contratos.
- [ ] CA3 · Dado `hash_password(pw)`, cuando se llama, entonces devuelve un hash que empieza con `$argon2id$` y nunca contiene `pw`; `verify_password(hash, pw)` devuelve `(True, None)` con la contraseña correcta, `(False, None)` con una incorrecta y con un hash corrupto (sin excepción), y `(True, nuevo_hash)` cuando el hash guardado usa parámetros distintos de los actuales (rehash).
- [ ] CA4 · Dado un usuario activo con rol `user` en los dobles, cuando hace `POST /v1/auth/login` con `{"email","password"}` correctos y `Origin` permitido, entonces responde 200 con exactamente `{"access_id": <derive_access_id(...)>, "roles": ["user"]}`; entrega `Set-Cookie` `kb_session=<token>` con `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/` y `Max-Age` = segundos de `SESSION_ABSOLUTE_TTL`; el token tiene ≥ 43 caracteres URL-safe; el repositorio guarda `sha256(token)` y ningún campo guardado contiene el token; si `verify_password` pidió rehash, se llama `update_password_hash`; y se registra `login_ok` con `actor_id` = id del usuario e `ip_hash` no nulo.
- [ ] CA5 · Dados un email inexistente, una contraseña incorrecta y un usuario con `disabled_at` no nulo, cuando cada uno hace login, entonces los tres responden 401 con el **mismo** cuerpo `{"error": "invalid_credentials", "message": <texto de auth_invalid_credentials>}`, sin `Set-Cookie` de sesión; se registra `login_failed` (sin contraseña ni email en ningún campo); y en el caso de email inexistente igual se ejecuta una verificación argon2 contra un hash señuelo (un espía cuenta 1 llamada de verificación en los tres casos). Un cuerpo mal formado (no JSON, sin campos, no `str`, email > 254 o contraseña > 1024 caracteres) responde 422 `{"error": "invalid_login"}` sin consultar el repositorio.
- [ ] CA6 · Dada una petición de login que ya trae una cookie `kb_session` (válida de otro login, o un valor inventado por un atacante), cuando el login es correcto, entonces el token nuevo es distinto del recibido y, si la cookie previa correspondía a una sesión válida, esa sesión queda con `revoked_at` no nulo.
- [ ] CA7 · Dado el resolvedor de sesión (`Auth.resolve` y la dependencia `current_user`), cuando la cookie falta, no existe en el repositorio, fue alterada en un carácter, está revocada, venció por inactividad (`expires_at`), venció por tope absoluto (`absolute_expires_at`) —con reloj inyectado— o su usuario está deshabilitado o ya no existe, entonces la ruta protegida responde 401 `{"error": "session_required"}`; y cuando es válida y pasaron más de `SESSION_TOUCH_INTERVAL` desde `last_seen_at`, se actualizan `last_seen_at` y `expires_at = min(now + SESSION_IDLE_TTL, absolute_expires_at)`.
- [ ] CA8 · Dada una sesión válida de un User, cuando hace `GET /v1/me` (también con `?role=admin`, encabezado `X-Role: admin` o cookie extra `role=admin`), entonces responde 200 con exactamente las claves `access_id` y `roles`, y `roles == ["user"]`; la respuesta no contiene el email, el id interno, el hash de contraseña ni el token. `GET /v1/me` no exige `Origin`.
- [ ] CA9 · Dada una sesión válida, cuando hace `POST /v1/auth/logout` con `Origin` permitido, entonces responde 204, la sesión queda revocada, se registra `logout` y la respuesta trae `Set-Cookie` `kb_session=""` con `Max-Age=0` y los mismos atributos; reusar la cookie vieja en `GET /v1/me` da 401. Sin sesión válida, logout responde 204 con la misma cookie de borrado y no registra auditoría.
- [ ] CA10 · Dado `KB_ALLOWED_ORIGINS` (por defecto `http://localhost:3000`), cuando `POST /v1/auth/login`, `POST /v1/auth/logout` o `POST /chat/stream` llegan sin `Origin`, con `Origin: null` o con un origen que no calza exactamente (esquema, host y puerto) con la lista, entonces responden 403 `{"error": "csrf_rejected"}` sin leer el cuerpo ni consultar repositorios.
- [ ] CA11 · Dado `POST /chat/stream` con `Origin` permitido, cuando no hay sesión válida, entonces responde 401 `{"error": "session_required"}` antes de leer el cuerpo y sin llamar a `service.events`; y con sesión válida, entonces la secuencia de eventos SSE es la misma de hoy (mismos nombres, orden y datos que `test_15_ca9` con el proveedor guionizado, incluido el caso sin cobertura), y `service.events` recibe `access_id = derive_access_id(SESSION_SECRET, user.id)`, que queda en la traza y, si aplica, en la fila de vacíos. El orden de respuestas es: auth no disponible → 503 `chat_unavailable`; origen → 403; sesión → 401; servicio no disponible → 503 `chat_unavailable`; cuerpo → 422.
- [ ] CA12 · Dado `derive_access_id(secret, user_id)`, cuando se llama, entonces devuelve 32 caracteres hexadecimales que calzan con `ACCESS_ID_RE` de `server/gaplog.py`; es estable para el mismo usuario y secreto, distinto entre usuarios y entre secretos, y no contiene el email ni el UUID del usuario. `hash_ip(secret, ip)` devuelve 32 hex, o `None` si no hay IP.
- [ ] CA13 · Dado `build_auth(env, ...)` en `server/bootstrap.py`, cuando falta `DATABASE_URL`, falta `SESSION_SECRET`, `SESSION_SECRET` tiene menos de 32 caracteres o falta/está vacía la clave `auth_invalid_credentials`, entonces devuelve `None` y registra solo `bootstrap_failed code=<missing_database_url|missing_session_secret|session_secret_invalid|messages_invalid>` (nunca valores); con todo presente devuelve un `Auth`; y `server/main.py` arma `app = create_app(build_service(), build_auth())`, de modo que sin entorno `/chat/stream` sigue respondiendo 503 `{"error": "chat_unavailable"}` (`test_15_ca8` ajustado a la nueva línea) y `/v1/me` responde 503 `{"error": "auth_unavailable"}`.
- [ ] CA14 · Dado un repositorio que levanta error de base de datos durante una petición, cuando se llama a `/v1/auth/login`, `/v1/auth/logout` o `/v1/me`, entonces responde 503 `{"error": "auth_unavailable"}`, y en `/chat/stream` 503 `{"error": "chat_unavailable"}`; el cuerpo y el log no contienen trazas, SQL ni `DATABASE_URL`.
- [ ] CA15 · Dados `server/pyproject.toml`, los tests previos y la documentación, cuando se leen, entonces `dependencies` agrega `argon2-cffi` (y `uv.lock` lo incluye); `test_01_ca1` y `PYPROJECT_SHA256` de `test_19_ca7` se ajustan; `_post` de `test_15` usa `Auth` con dobles, una sesión y `Origin` permitido; `make test` pasa con 0 skipped; `docs/manuals/api.md` documenta las tres rutas, `SESSION_SECRET`, `KB_ALLOWED_ORIGINS`, los códigos nuevos de `BOOTSTRAP_CODES` y marca las filas de §9 con `@23`; y `docs/RISKS.md` tiene la fila `R-chat-401` (abierto; se cierra con @25).

### Qué NO debe ocurrir ni revelarse
- [ ] Que una respuesta de login distinga entre "email no existe", "contraseña incorrecta" y "cuenta deshabilitada".
- [ ] Que el token de sesión, el hash de contraseña, la contraseña, el email o `SESSION_SECRET` aparezcan en respuestas (salvo el token en `Set-Cookie`), logs, trazas, `audit_events` o mensajes de error.
- [ ] Que un rol o id enviado por el cliente (cuerpo, query, encabezado, cookie) cambie el usuario o los roles resueltos.
- [ ] Que cambien los eventos SSE o su orden, o que la decisión de cobertura salga de `server/coverage.py`.
- [ ] Que se agregue historial de chat o se guarde el texto de las preguntas en Postgres.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Login correcto de un User | 200 `{"access_id":"<32 hex>","roles":["user"]}` + cookie `kb_session` |
| Login con contraseña incorrecta | 401 `{"error":"invalid_credentials","message":"<auth_invalid_credentials>"}` |
| Login con email que no existe | mismo 401 y mismo cuerpo que la fila anterior |
| Login con `"role":"admin"` en el cuerpo, usuario User | 200 con `"roles":["user"]` |
| `POST /chat/stream` sin cookie | 401 `{"error":"session_required"}` |
| `POST /chat/stream` desde `Origin: https://otro.test` | 403 `{"error":"csrf_rejected"}` |
| Caso sin cobertura, con sesión válida | mismo flujo de hoy: `token` con el texto de `no_answer`, `sources{pages:[]}`, `done{coverage:"none"}`; la fila de `gaps.jsonl` lleva el `access_id` opaco |
| Cookie con un carácter cambiado | 401 `{"error":"session_required"}` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```text
POST /v1/auth/login    body {"email": str, "password": str}   (Origin requerido)
  200 {"access_id": str, "roles": [str]}  + Set-Cookie kb_session=<token>; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=<abs>
  401 {"error":"invalid_credentials","message": str} · 422 {"error":"invalid_login"}
  403 {"error":"csrf_rejected"} · 503 {"error":"auth_unavailable"}
POST /v1/auth/logout   (Origin requerido) → 204 + Set-Cookie kb_session=""; Max-Age=0; HttpOnly; Secure; SameSite=Lax; Path=/
GET  /v1/me            → 200 {"access_id": str, "roles": [str]} · 401 {"error":"session_required"} · 503 {"error":"auth_unavailable"}
POST /chat/stream      + 401 {"error":"session_required"} · 403 {"error":"csrf_rejected"}; resto igual (SSE sin cambios)
```
```python
# server/repos.py (@23 CA2)
AUDIT_EVENTS: tuple[str, ...] = ("login_ok", "login_failed", "logout")  # @24 y @26 agregan los suyos
@dataclass(frozen=True)
class Session: id_hash: str; user_id: UUID; created_at: datetime; expires_at: datetime
               absolute_expires_at: datetime; revoked_at: datetime | None; last_seen_at: datetime
class SessionRepo(Protocol):
    def create(self, session: Session) -> None: ...
    def get(self, id_hash: str) -> Session | None: ...
    def touch(self, id_hash: str, now: datetime, expires_at: datetime) -> None: ...
    def revoke(self, id_hash: str, now: datetime) -> None: ...
class AuditRepo(Protocol):
    def record(self, event: str, *, actor_id: UUID | None, target: str | None, ip_hash: str | None) -> None: ...

# server/auth.py (@23)
SESSION_COOKIE = "kb_session"
SESSION_IDLE_TTL = timedelta(hours=8)          # P1
SESSION_ABSOLUTE_TTL = timedelta(hours=24)     # P1 (propuesta, por confirmar)
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)
MAX_EMAIL_CHARS = 254; MAX_PASSWORD_CHARS = 1024; MIN_SESSION_SECRET_CHARS = 32
@dataclass(frozen=True)
class CurrentUser: user_id: UUID; access_id: str; roles: frozenset[str]
def hash_password(password: str) -> str
def verify_password(stored_hash: str, password: str) -> tuple[bool, str | None]
def hash_token(token: str) -> str                      # sha256 hex
def derive_access_id(secret: str, user_id: UUID) -> str  # hmac-sha256 hex[:32]
def hash_ip(secret: str, ip: str | None) -> str | None   # hmac-sha256("ip:"+ip) hex[:32]
class AuthUnavailable(Exception): ...
class Auth:
    def __init__(self, users, sessions, audit, *, secret: str, allowed_origins: frozenset[str],
                 invalid_credentials_message: str, now=None, new_token=None) -> None
    def origin_allowed(self, origin: str | None) -> bool
    def login(self, email: str, password: str, *, previous_token: str | None, ip: str | None) -> tuple[CurrentUser, str] | None
    def resolve(self, token: str | None) -> CurrentUser | None
    def logout(self, token: str | None, *, ip: str | None) -> None

# server/deps.py (@23 CA7) — dependencias FastAPI
def current_user(request: Request) -> CurrentUser       # 401 session_required / 503 auth_unavailable
def require_origin(request: Request) -> None             # 403 csrf_rejected

# server/main.py
def create_app(service: ChatService | None = None, auth: Auth | None = None) -> FastAPI
app = create_app(build_service(), build_auth())
# server/bootstrap.py
def build_auth(env: Mapping[str, str] | None = None, *, connect=None) -> Auth | None
```
- CSRF: verificación exacta del encabezado `Origin` contra `KB_ALLOWED_ORIGINS` (lista separada por comas). Se elige frente al doble envío porque el client es del mismo origen gracias al rewrite de Next y no necesita leer ni reenviar un token (P3).
- `SESSION_SECRET` se usa solo como llave HMAC para `access_id` e `ip_hash`. El token de sesión es aleatorio (`secrets.token_urlsafe(32)`, 256 bits) y en la tabla va su sha256.
- IP para `ip_hash`: `request.client.host` (ver P4 y @27).
- Conexión: una conexión `psycopg` por petición (sin pool) a través de los repos Postgres.

### Archivos a crear / modificar
- `server/migrations/0002_sessions_audit.sql` (nuevo)
- `server/repos.py`, `server/repos_pg.py` (sesiones y auditoría) · `server/auth.py`, `server/deps.py` (nuevos)
- `server/main.py` (rutas, `create_app(service, auth)`, `access_id`) · `server/bootstrap.py` (`build_auth`, `BOOTSTRAP_CODES`)
- `server/messages/es-CL.yaml` (`auth_invalid_credentials`)
- `server/pyproject.toml`, `server/uv.lock`
- `server/tests/fakes.py`, `server/tests/repo_contract.py`, `server/tests/test_23_auth_sessions.py` (nuevo), `server/tests_integration/test_23_pg_integration.py` (nuevo)
- Ajustes: `server/tests/test_15_bootstrap.py` (`_post`, `test_15_ca8`), `server/tests/test_01_api_base.py`, `server/tests/test_19_repo_layout.py`
- `docs/manuals/api.md`, `docs/RISKS.md`, `.env.example` (`SESSION_SECRET=`, `KB_ALLOWED_ORIGINS=` sin valor)
- **Tamaño:** grande para una spec (backend solo, pero muchos archivos). Ya se sacó el límite de intentos (@27). Estimado: 2 sesiones.

### Dependencias (completar o escribir "ninguna")
| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `argon2-cffi` (trae `argon2-cffi-bindings`, `cffi`, `pycparser`) | la que resuelva `uv lock` con `exclude-newer = "3 days"`; se anota en el commit | argon2id con rehash (§5 del diseño) | `passlib` (sin mantenimiento activo), `hashlib.scrypt` de la stdlib (no es argon2id; P2) | MIT (`argon2-cffi`, `argon2-cffi-bindings`, `cffi`), BSD-3-Clause (`pycparser`); verificar en el lock | No: solo wheels (`no-build = true`); si falta un wheel, `uv lock` falla y se revisa | se verifica con `uv lock` (≥ 3 días) |
- No se editan `exclude-newer-package`, `no-build-package`, `allowBuilds` ni `minimumReleaseAgeExclude`.

### Casos borde
- Dos logins seguidos del mismo usuario en navegadores distintos → dos sesiones válidas (no hay sesión única; P5).
- Reloj del servidor retrocede → `expires_at` se compara con el `now` inyectado; nunca se extiende más allá de `absolute_expires_at`.
- Cookie con caracteres fuera de URL-safe o de largo > 128 → se trata como inexistente (401) sin consultar el repositorio.
- `Origin` con barra final o mayúsculas en el host → no calza exactamente → 403 (la lista se escribe normalizada).
- Un User deshabilitado con sesión abierta → su siguiente petición da 401.
- `TestClient` de FastAPI usa `http://testserver`: los tests fijan `Secure` leyendo el encabezado `Set-Cookie`, no confiando en que el cliente la reenvíe; envían la cookie de forma explícita.
- `test_19` prohíbe ciertas carpetas sueltas con barra en `server/**/*.py`: los textos nuevos arman esas rutas con `Path`.

### Fuera de alcance de este ticket
- Límite de intentos por IP y por cuenta (@27 sugerido); `require_role` y rutas `/v1/admin/*` (@24); pantalla de login y manejo del 401 en el client (@25); alta de usuarios (@26).
- Registro abierto, recuperación de contraseña, sesión única, historial de chat, respuestas recortadas por rol.
- Ocultar `/docs` y `/openapi.json` de FastAPI (endurecimiento posterior).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @23`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @23` (al menos uno por CA, etiquetados `@23 CAx`) — `make test` en verde, 0 skipped, sin red ni base de datos.
- [ ] `make test-integration` en verde (lo corre una persona).
- [ ] `/eval-runner @23`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway; el SSE no cambia).
- [ ] `/code-reviewer @23` sin hallazgos bloqueantes.
- [ ] Prueba manual: con un usuario creado a mano en la base local (hasta @26), login por `curl` con `Origin`, `/v1/me`, chat con la cookie y logout.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@23]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| migración | `server/migrations/0002_sessions_audit.sql` | `sessions`, `audit_events` (`-- @23 CA1`) | CA1 | planificado |
| código | `server/repos.py` | `Session`, `SessionRepo`, `AuditRepo`, `AUDIT_EVENTS` | CA2 | planificado |
| código | `server/repos_pg.py` | `PostgresSessionRepo`, `PostgresAuditRepo` | CA2 | planificado |
| código | `server/tests/fakes.py` | `InMemorySessionRepo`, `InMemoryAuditRepo` | CA2 | planificado |
| código | `server/tests/repo_contract.py` | `check_session_repo_contract()`, `check_audit_repo_contract()` | CA2 | planificado |
| código | `server/auth.py` | `hash_password()`, `verify_password()` | CA3 | planificado |
| código | `server/auth.py` | `Auth.login()`, `hash_token()` | CA4, CA5, CA6 | planificado |
| código | `server/auth.py` | `Auth.resolve()`, constantes de TTL | CA7 | planificado |
| código | `server/auth.py` | `Auth.logout()` | CA9 | planificado |
| código | `server/auth.py` | `Auth.origin_allowed()` | CA10 | planificado |
| código | `server/auth.py` | `derive_access_id()`, `hash_ip()` | CA12 | planificado |
| código | `server/deps.py` | `current_user()`, `require_origin()` | CA7, CA10 | planificado |
| endpoint | `server/main.py` | `POST /v1/auth/login` | CA4, CA5, CA6, CA14 | planificado |
| endpoint | `server/main.py` | `GET /v1/me` | CA8, CA14 | planificado |
| endpoint | `server/main.py` | `POST /v1/auth/logout` | CA9, CA14 | planificado |
| endpoint | `server/main.py` | `POST /chat/stream` (sesión, origen, `access_id`) | CA10, CA11 | planificado |
| código | `server/bootstrap.py` | `build_auth()`, `BOOTSTRAP_CODES` | CA13 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `auth_invalid_credentials` (`# @23 CA5`) | CA5 | planificado |
| deps | `server/pyproject.toml`, `server/uv.lock` | `argon2-cffi` | CA15 | planificado |
| doc | `docs/manuals/api.md`, `docs/RISKS.md`, `.env.example` | rutas, variables, códigos, `R-chat-401` | CA15 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca1_migration_0002_schema` | CA1 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca2_session_and_audit_repo_contracts` | CA2 | planificado |
| test | `server/tests_integration/test_23_pg_integration.py` | `test_23_ca2_postgres_session_audit_contracts` | CA2 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca3_argon2id_hash_verify_rehash` | CA3 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca4_login_ok_cookie_flags_and_hash_stored` | CA4 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca5_login_failures_identical_and_decoy_verify` | CA5 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca6_login_rotates_preexisting_session` | CA6 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca7_invalid_sessions_401_and_sliding_renewal` | CA7 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca8_me_ignores_client_roles` | CA8 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca9_logout_revokes_and_clears_cookie` | CA9 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca10_origin_check_on_state_changing_routes` | CA10 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca11_chat_requires_session_sse_unchanged` | CA11 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca12_access_id_and_ip_hash` | CA12 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca13_build_auth_codes_without_values` | CA13 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca14_db_error_503_without_details` | CA14 | planificado |
| test | `server/tests/test_23_auth_sessions.py` | `test_23_ca15_deps_docs_and_previous_tests` | CA15 | planificado |
| test | `server/tests/test_15_bootstrap.py`, `test_01_api_base.py`, `test_19_repo_layout.py` | ajustes de `_post`, `test_15_ca8`, `test_01_ca1`, `PYPROJECT_SHA256` | CA13, CA15 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: ¿se confirman 8 h de inactividad (dato del diseño) y cuál es el tope absoluto de una sesión? El plan propone 24 h solo como valor de partida.]
- [PREGUNTA P2: ¿se confirma `argon2-cffi` (diseño §10) frente a `hashlib.scrypt` sin dependencia nueva?]
- [PREGUNTA P3: ¿basta la verificación de `Origin` o se quiere además un token de doble envío?]
- [PREGUNTA P4 (para @27): detrás del rewrite de Next y de Caddy, ¿se confía en `X-Forwarded-For` y desde qué proxies? Hasta entonces `ip_hash` usa la IP del proxy.]
- [PREGUNTA P5: ¿un usuario puede tener varias sesiones abiertas a la vez?]
- [PREGUNTA P6: texto de `auth_invalid_credentials` (lo redacta el dueño de la KB; debe ser genérico, sin decir si el email existe).]
