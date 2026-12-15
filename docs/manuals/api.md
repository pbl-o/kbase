# Manual de la API

Manual vivo (antes `docs/reports/2026-12-07-api-manual.md`). Describe la API tal como está en `main` y traza las rutas y funcionalidades planificadas. Cómo se mantiene: sección 10.

## 1. Componentes (`server/`)

| Módulo | Responsabilidad | Símbolos clave |
| --- | --- | --- |
| `server/main.py` | App FastAPI: `POST /chat/stream` (exige `Origin` permitido y sesión desde @25), `POST /v1/auth/login`, `POST /v1/auth/logout` y `GET /v1/me` (@25). Guarda `auth` y `allowed_origins` en `app.state`. | `create_app`, `app`, `DEFAULT_ALLOWED_ORIGINS` |
| `server/deps.py` | Dependencias de las rutas (@25): revisión de `Origin`, sesión por cookie `kb_session`, lectura del cuerpo y errores `{"error": …}`. Las rutas de login, logout y `/v1/me` corren en el pool de hilos (argon2 y Postgres nunca en el bucle de eventos). | `ApiError`, `require_auth`, `require_chat_auth`, `require_origin`, `read_json_body`, `current_user`, `chat_user`, `client_ip` |
| `server/bootstrap.py` | Arma las piezas reales desde `os.environ` y aplica el guard de la regla 8. Desde @24 arma también `Auth` sobre Postgres (sin abrir la conexión al arrancar); desde @25 lee `KB_ALLOWED_ORIGINS`. | `build_components`, `build_service`, `build_auth`, `build_allowed_origins`, `BootstrapError`, `BOOTSTRAP_CODES`, `SYNTHETIC_WIKI_DIRS` |
| `server/config.py` | Resuelve las rutas desde las variables `KB_*`. | `load_settings`, `Settings` |
| `server/gateway.py` + `server/chains.yaml` | Cadenas y failover; es el único punto de llamada a modelos. | `load_chains`, `Gateway.call`, `RESTART`, `GatewayUnavailable` |
| `server/providers/base.py` | Errores de proveedor y reglas de failover. | `ProviderError` y subclases, `retry_reason`, `failure_reason`, `Provider` |
| `server/providers/gemini.py` | Adaptador REST de Gemini sobre httpx. | `GeminiProvider` |
| `server/wiki_tools.py` | Lectura de la wiki: índice, listado, páginas. | `WikiReader`, `Page`, `PAGE_ID_RE` |
| `server/navigator.py` | `retrieve()` en 2 pasos (select, assess). | `Navigator`, `MAX_PAGES`, `NAV_TIER` |
| `server/coverage.py` | Decisión responder / `no_answer` y validación de citas. | `classify_coverage`, `decide`, `validate_citations` |
| `server/answer.py` | Respuesta con citas, en stream. | `Answerer`, `AnswerStream`, `ANSWER_TIER` |
| `server/chat.py` | Orquesta una pregunta en eventos SSE y escribe los logs. | `ChatService.events`, `format_sse`, `validate_question` |
| `server/gaplog.py` | `server/logs/traces.jsonl` y `server/logs/gaps.jsonl` (solo metadatos). | `LogWriter.record_trace`, `LogWriter.record_gap`, `ACCESS_ID_RE` |
| `server/messages.py` | Catálogo de textos `server/messages/es-CL.yaml`. | `load_messages`, `MessageCatalog` |
| `server/repos.py` | Tipos y protocolos de los repositorios de usuarios (@23), sesiones y auditoría (@24). Sin psycopg; email sin distinguir mayúsculas, solo roles `admin` y `user`. | `User`, `UserRepo`, `ROLES`, `normalize_email`, `DuplicateEmail`, `UnknownRole`, `Session`, `SessionRepo`, `AuditRepo`, `AUDIT_EVENTS` |
| `server/repos_pg.py` | Repositorios sobre Postgres (@23, @24). SQL parametrizado; no cierran la conexión que reciben. `SharedConnection` abre una sola conexión perezosa y la reabre si se cae. | `PostgresUserRepo`, `PostgresSessionRepo`, `PostgresAuditRepo`, `SharedConnection` |
| `server/auth.py` | Lógica de login sin HTTP (@24): contraseñas argon2id, token de sesión (en la tabla solo su sha256), `access_id` e `ip_hash` con HMAC, sesiones de 8 h de inactividad y 24 h de tope, máximo 20 activas por usuario. Las rutas HTTP están en `server/main.py` (@25). | `Auth.login`, `Auth.resolve`, `Auth.logout`, `CurrentUser`, `hash_password`, `verify_password`, `derive_access_id`, `AuthUnavailable`, `InvalidLogin` |
| `server/ratelimit.py` | Límite de intentos de login (@28): contadores en memoria por cuenta (5 fallos) y por IP (20 fallos) en 15 min, bloqueo de 15 min, tope de 10 000 claves; IP real detrás de proxies de confianza (`KB_TRUSTED_PROXIES`). Guarda solo claves HMAC, nunca el email ni la IP. Guía de uso seguro: `docs/manuals/login-limiter.md`. | `LoginLimiter`, `resolve_client_ip`, `parse_trusted_proxies` |
| `server/eval_harness.py` | Evaluación (`make eval CHAIN= SPEC=`), resultados en `server/eval/results/`. | — |

Recursos que pertenecen a `server/`: `server/prompts/`, `server/messages/`, `server/eval/`, `server/logs/` y `server/tests/` (pytest con la wiki sintética `server/tests/fixtures/wiki`). La wiki que se consulta vive aparte, en `wiki/` (ver `wiki/README.md`).

## 2. Variables de entorno
- `KB_CHAIN`: cadena de `server/chains.yaml`. Por defecto `beta_free`.
- `GEMINI_API_KEY`: llave del adaptador `gemini_free` (`ADAPTERS` en `bootstrap.py`). Sin ella, el arranque falla con `missing_api_key`.
- Rutas (las relativas se resuelven contra `KB_ROOT`, la raíz del repo):
  - `KB_ROOT`: raíz del repo. Si es relativa, se resuelve contra el directorio actual (R-04-R3).
  - `KB_WIKI_DIR`: wiki que se consulta. Por defecto `server/tests/fixtures/wiki`; para la demo, `wiki/demo`.
  - `KB_LOGS_DIR`: por defecto `server/logs`.
  - `KB_MESSAGES_PATH`: por defecto `server/messages/es-CL.yaml`.
- `KB_API_URL` (client): destino del rewrite de `client/next.config.ts`. Por defecto `http://localhost:8000`.
- `POSTGRES_PASSWORD` (@22): contraseña del Postgres local de `deploy/compose.yaml`. Va solo en `.env`, entre comillas. La imagen la usa únicamente al crear el volumen `pgdata`; si la cambias después, sigue valiendo la anterior hasta `make db-reset`.
- `DATABASE_URL` (@23): URL de Postgres para la app. La declara @23 y la lee @24 al conectar los repositorios. Va solo en `.env`, entre comillas; en local apunta al puerto 5433 (formato en §3).
- `SESSION_SECRET` (@24): llave HMAC para `access_id` e `ip_hash`, de 32 caracteres o más. Va solo en `.env`, entre comillas. Sin ella, `build_auth` falla con `missing_session_secret` (o `session_secret_invalid` si es corta). No firma el token de sesión: el token es aleatorio y en la tabla va su sha256.
  - **Ojo al rotar `SESSION_SECRET`:** cambian todos los `access_id` (y los `ip_hash`), así que las trazas y vacíos nuevos ya no se pueden unir con los anteriores del mismo usuario; las sesiones abiertas siguen valiendo.
- `KB_ALLOWED_ORIGINS` (@25): orígenes exactos (esquema, host y puerto, sin barra final) aceptados en `Origin` por los POST de `/v1/auth/*` y `/chat/stream`, separados por coma. Sin valor (o vacía) vale `http://localhost:3000`. Las entradas mal formadas se descartan y el log dice `bootstrap_failed code=allowed_origins_invalid`; si no queda ninguna válida, todos esos POST responden 403 (falla cerrado).
- `KB_TRUSTED_PROXIES` (@28): IP o redes (CIDR) de los proxies de confianza, separadas por coma. Solo si la conexión llega desde una de ellas se lee `X-Forwarded-For` para saber la IP real del cliente; si no, el encabezado se ignora. Sin valor (o vacía) vale `127.0.0.1,::1`. Una entrada inválida (red con bits de host, corchetes, zona `%`, IPv4 mapeada) deja `build_auth` en `None` con `trusted_proxies_invalid`. Detalle y casos borde en `docs/manuals/login-limiter.md`.
- `KB_TEST_DATABASE_URL` (@23): URL de la base que usa `make test-integration`. Va solo en `.env`, entre comillas. Los tests solo crean y borran sus propios esquemas `test_<hex>`, así que puede apuntar a la misma base local.

> **Rutas viejas en `.env`:** un `.env` escrito antes de @19 puede traer `KB_LOGS_DIR=logs` o `KB_WIKI_DIR=demo/wiki`, que ya no existen. Bórralas, o cámbialas a `server/logs` y `wiki/demo` (R-env-stale en `docs/RISKS.md`).

## 3. Cómo levantarla
Camino principal (@21), desde la raíz del repo:
```bash
make api-dev    # API en el puerto 8000; inyecta .env con uv run --env-file dentro de la receta
make web-dev    # página de chat (pnpm dev en client/), sin secretos
```
- `make api-dev` valida `.env` antes de arrancar. Si falta, muestra `falta .env en la raíz (ver .env.example)`. Si una línea no se puede interpretar, muestra solo `no se pudo cargar .env (revisa que los valores vayan entre comillas)`, sin mostrar el aviso de uv, porque trae un fragmento del valor. Los valores van siempre entre comillas. Si el mensaje aparece la primera vez que uv descarga algo, vuelve a correr el comando.
- **Wiki:** make no fija `KB_WIKI_DIR`. Sin esa variable en `.env`, la API usa la wiki sintética de tests (`server/tests/fixtures/wiki`). Para la demo, pon `KB_WIKI_DIR="wiki/demo"` en `.env`.
- **Precedencia:** una variable ya definida en el entorno (exportada en la shell o pasada como `make api-dev VAR=x`) gana sobre .env, porque `uv run --env-file` no pisa variables existentes. Ojo con un `KB_WIKI_DIR` viejo exportado en la terminal.
- `uvicorn` no está en las dependencias (R-uvicorn). `--with` lo trae solo para esa corrida.
- La API lee el entorno **una sola vez, al arrancar**: si cambias `.env`, reiníciala.
- La app nunca abre `.env`: solo lee `os.environ`.

Sin make, por ejemplo para depurar (lo corre una persona):
```bash
cd server
uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000
```
```bash
cd client
pnpm dev
```
El client se corre desde `client/`, porque la página lee `../server/messages/es-CL.yaml`.

### Postgres local (@22)
Solo para desarrollo, en `127.0.0.1:5433` (puerto 5433 en tu máquina para convivir con un Postgres local en 5432; dentro del contenedor sigue en 5432). Necesita Docker y `POSTGRES_PASSWORD` en `.env`. La app todavía no se conecta: los repositorios los conecta @24 (`build_auth`) y las rutas que los usan llegan con @25.
```bash
make db-up      # levanta solo el servicio postgres de deploy/compose.yaml
make db-down    # lo detiene; el volumen pgdata y los datos se conservan
make db-reset   # destructivo: borra el volumen pgdata local y vuelve a levantar
```
- **Esquema inicial:** `deploy/initdb/0001_users_roles.sql` crea `roles`, `users` y `user_roles` e inserta los roles `admin` y `user`. La imagen lo ejecuta solo con el volumen vacío, es decir, la primera vez. Si editas el SQL con el volumen ya creado, no pasa nada hasta `make db-reset`. No hay migraciones en la Beta 2.
- `make db-reset` es **destructivo** y no pide confirmación: borra todos los datos locales. Úsalo solo en tu máquina.
- `make db-up` vuelve antes de que Postgres esté listo. Espera el estado `healthy` (lo corre una persona, porque nombra `.env`):
  ```bash
  uv run --env-file .env --no-project docker compose -f deploy/compose.yaml ps
  uv run --env-file .env --no-project docker compose -f deploy/compose.yaml exec postgres psql -U kb -d kb -c '\dt'
  ```
- Las tres recetas validan `.env` igual que `make api-dev` y nunca muestran valores. Sin `POSTGRES_PASSWORD`, `docker compose` falla con `falta POSTGRES_PASSWORD` antes de crear el contenedor.

### Pruebas de integración (@23)
`make test` nunca usa Postgres. Las pruebas del repositorio contra la base local van aparte (las corre una persona, porque la receta lee `.env`):
```bash
make db-up
make test-integration   # pytest sobre server/tests_integration
```
- Necesita `KB_TEST_DATABASE_URL` en `.env`, entre comillas, con el formato `postgresql://kb:<contraseña>@127.0.0.1:5433/kb` (la contraseña es la de `POSTGRES_PASSWORD`). `DATABASE_URL` usa el mismo formato.
- **Caracteres especiales en la contraseña:** dentro de la URL, `@ : / ? # % [ ]` y el espacio tienen significado (por ejemplo, la `@` separa la contraseña del host), y las comillas de `.env` no lo evitan. Usa una contraseña de solo letras y números (`python3 -c "import secrets; print(secrets.token_hex(24))"`, en tu terminal) o codifica esos caracteres solo en la URL (`@` → `%40`). Si cambias `POSTGRES_PASSWORD`, corre `make db-reset`: la imagen solo la toma al crear el volumen. Una URL mal partida también falla con `test_db_connect_failed`.
- Sin esa variable, falla con el texto de `integration_missing_test_db_url`. Con Postgres apagado o una URL errónea, falla con `test_db_connect_failed`; nunca muestra la URL ni la contraseña.
- Cada test crea su propio esquema `test_<hex>`, corre ahí todos los `deploy/initdb/*.sql` y lo borra al terminar. Si una corrida se corta a la fuerza, puede quedar un esquema `test_<hex>` huérfano; `make db-reset` lo elimina.

### Alta de usuarios (@26)
No hay usuarios por defecto ni registro abierto: el primer Admin y los User de prueba los crea una persona desde una terminal interactiva (la receta lee `.env`; sin terminal, la CLI corta con `tty_required` antes de pedir nada).
```bash
make db-up
make create-user EMAIL=tu@correo ROLE=admin   # o ROLE=user
```
- Necesita `DATABASE_URL` y `SESSION_SECRET` (al menos 32 caracteres, el mismo que usa la API) en `.env`.
- La contraseña se pide dos veces, sin eco, y debe tener entre 12 y 1024 caracteres (sin reglas de composición; los espacios cuentan). Nunca se pasa por argumento, variable de entorno ni tubería.
- Éxito: `user_created access_id=<id> role=<rol>` (exit 0). Error: una sola línea `create_user_failed code=<código>`, sin email, contraseña ni URL. Códigos: `usage`, `missing_database_url`, `missing_session_secret`, `session_secret_invalid`, `messages_invalid`, `invalid_email`, `tty_required` (exit 2); `password_mismatch`, `password_length`, `email_taken`, `database_unavailable`, `audit_failed`, `unexpected` (exit 1); `interrupted` (Ctrl+C → 130, Ctrl+D → 1).
- `audit_failed`: el usuario **quedó creado**, pero no se registró el evento `user_created`. No hay borrado por CLI; repetir el comando responde `email_taken`.
- Si cortas con Ctrl+C mientras se guarda, repite el comando: `email_taken` indica que la cuenta sí se creó.

## 4. Cómo revisarla
- `make test`: pytest (`server/tests`) y Vitest (`client/`), sin red y con el LLM simulado (`server/tests/fakes.py`).
- `make lint`: ruff, prettier, tsc.
- Prueba manual del alta (@26): `make db-reset`, `make create-user EMAIL=… ROLE=admin` y `make create-user EMAIL=… ROLE=user` (§3); luego ambos entran con la prueba de sesión de abajo.
- Prueba manual de sesión y stream (@25; requiere `DATABASE_URL`, `SESSION_SECRET` y un usuario creado con `make create-user`). La cookie `kb_session` es `Secure`: `curl` la guarda igual con `-c`/`-b` en `localhost`.
  ```bash
  O='Origin: http://localhost:3000'
  curl -i -c /tmp/kb.cookies -X POST localhost:8000/v1/auth/login -H "$O" \
       -H 'content-type: application/json' -d '{"email":"tu@correo","password":"…"}'
  curl -b /tmp/kb.cookies localhost:8000/v1/me
  curl -N -b /tmp/kb.cookies -X POST localhost:8000/chat/stream -H "$O" \
       -H 'content-type: application/json' -d '{"question":"¿Cuánto pesa un beagle?"}'
  curl -i -b /tmp/kb.cookies -X POST localhost:8000/v1/auth/logout -H "$O"
  rm /tmp/kb.cookies   # el archivo guarda un token de sesión válido
  ```
  Cada evento llega como `event: <nombre>` + `data: <json>` + línea en blanco (`format_sse`).

## 5. Señales de buen funcionamiento
- **Al arrancar,** no aparece ninguna línea `bootstrap_failed`; aparece `Uvicorn running on …`.
- **Con respuesta:** `status{retrieving}` → `status{answering}` → `token`… → `sources{pages}` → `done{coverage}`.
- **Sin cobertura:** `status{retrieving}` → `token` con el mensaje fijo → `sources{pages:[]}` → `done{coverage:"none"}`, y se escribe una fila en `server/logs/gaps.jsonl`.
- **`restart` a mitad del stream:** un proveedor falló después de emitir tokens y el siguiente regeneró la respuesta. Es normal en `beta_free`.

## 6. Diagnóstico de fallas
Un 503 `{"error":"chat_unavailable"}` (chat) o `{"error":"auth_unavailable"}` (`/v1/auth/*`, `/v1/me`) significa que el arranque falló o que Postgres no responde. El log de la API dice `bootstrap_failed code=<código>`:

| Código | Causa habitual | Arreglo |
| --- | --- | --- |
| `missing_api_key` | `GEMINI_API_KEY` no llegó al proceso. | Cárgala en la misma terminal y reinicia. Para comprobarla sin mostrarla: `[ -n "$GEMINI_API_KEY" ] && echo ok`. |
| `free_chain_requires_synthetic_wiki` | `KB_WIKI_DIR` apunta a una wiki no sintética (`wiki/official`, una ruta vieja como `demo/wiki`, o un symlink). | Usa `wiki/demo` o quita la variable. |
| `logs_unavailable` | La carpeta de logs no existe o no se puede escribir. Suele ser un `KB_LOGS_DIR=logs` viejo en `.env`. | Borra la variable (el valor por defecto es `server/logs`). |
| `wiki_unavailable` | La carpeta de la wiki no existe. | Revisa `KB_WIKI_DIR`. |
| `missing_database_url` / `missing_session_secret` / `session_secret_invalid` (@24) | `build_auth` no encontró `DATABASE_URL` o `SESSION_SECRET`, o el secreto tiene menos de 32 caracteres. Se informa solo el primero en ese orden. | Revisa `.env` (valores entre comillas). Para comprobar sin mostrar: `[ -n "$SESSION_SECRET" ] && echo ok`. |
| `allowed_origins_invalid` (@25) | Alguna entrada de `KB_ALLOWED_ORIGINS` no tiene la forma `http(s)://host[:puerto]` en minúsculas. Se descarta; si no queda ninguna, todo POST protegido da 403. | Corrige la lista (sin barra final ni mayúsculas). |
| `trusted_proxies_invalid` (@28) | Alguna entrada de `KB_TRUSTED_PROXIES` no es una IP o red válida (por ejemplo una red con bits de host, `[::1]` o `fe80::1%eth0`). El log no muestra el valor. | Corrige la lista (redes con su dirección base, sin corchetes ni puertos) o déjala vacía para usar `127.0.0.1,::1`. |
| `messages_invalid` / `prompts_unavailable` / `chains_invalid` / `chain_unknown` / `provider_without_adapter` | Textos, prompts o cadenas mal formados, o un `KB_CHAIN` inexistente. | Corre `make test`: los tests de @04, @08, @11 y @15 señalan el archivo. |

Otras fallas:
- **422** `invalid_question` o `question_too_long`: pregunta vacía, mal formada o de más de 1000 caracteres.
- **Rutas de sesión (@25):**

  | Ruta | Éxito | Errores (`{"error": …}`) |
  | --- | --- | --- |
  | `POST /v1/auth/login` (`{"email","password"}`) | 200 `{"access_id","roles"}` + cookie `kb_session` (`HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=86400`) | 403 `csrf_rejected` · 422 `invalid_login` · 429 `too_many_attempts` (@28) · 401 `invalid_credentials` (con `message`, igual para email inexistente, contraseña incorrecta o cuenta deshabilitada) · 503 `auth_unavailable` |
  | `POST /v1/auth/logout` | 204 + cookie de borrado (`Max-Age=0`), también sin sesión | 403 `csrf_rejected` · 503 `auth_unavailable` |
  | `GET /v1/me` (no exige `Origin`) | 200 `{"access_id","roles"}` | 401 `session_required` · 503 `auth_unavailable` |
  | `POST /chat/stream` | SSE sin cambios | 503 `chat_unavailable` · 403 `csrf_rejected` · 401 `session_required` · 422 (como antes) |

  - **403 `csrf_rejected`:** falta `Origin`, es `null` o no está exactamente en `KB_ALLOWED_ORIGINS`. Se revisa antes de leer el cuerpo.
  - **429 `too_many_attempts` (@28):** la cuenta o la IP superaron el límite de intentos fallidos. El cuerpo es `{"error":"too_many_attempts","message":<auth_too_many_attempts>}` y el encabezado `Retry-After` dice cuántos segundos faltan. El cuerpo es el mismo si el email existe o no y si el bloqueo es por cuenta o por IP. Se revisa después del 422 y antes de verificar la contraseña. Para volver a cero en local, reinicia la API (`docs/manuals/login-limiter.md` §6).
  - **401 `session_required`:** sin cookie `kb_session`, o la sesión venció, se revocó o el usuario está deshabilitado. Hasta @27 la página de chat muestra el error genérico (R-chat-401).
  - Los roles y el `access_id` salen solo de la sesión; un `role` en el cuerpo, query, encabezado o cookie se ignora.
- **Evento `error`:** muestra el texto fijo `chat_error`. La causa queda codificada en la traza (`retrieve_*`, `answer_*`, `message_unavailable`, `invalid_result`, `internal_error`, `client_disconnected`).
- **Advertencia de `uv` sobre `VIRTUAL_ENV`:** la shell tiene un `.venv` viejo activo. `deactivate` o una terminal nueva.

## 7. Estrategia de fetch
1. **Select** (`fast`): el modelo ve `_index.md` y el catálogo y elige ids. Solo se aceptan ids conocidos que cumplan `PAGE_ID_RE`, hasta `MAX_PAGES=3`.
2. **Assess** (`fast`): el modelo ve esas páginas y devuelve `covered_by` y `missing`. `classify_coverage` decide `full`, `partial` o `none` en código.
3. **Answer** (`smart`, stream): `server/prompts/answer.md` obliga a citar con `[[p:id]]`, y `validate_citations` rechaza citas a páginas no leídas.
4. **Failover:** en `dev` (`transient`) solo se cambia de proveedor con timeout, 429 o 5xx. En `beta_free` (`any`) se cambia ante cualquier error de proveedor.

## 8. Rate y tokens
- Son 3 llamadas por pregunta respondida. En `beta_free` van todas al mismo proyecto de Gemini, así que el RPM del free tier limita a pocas preguntas por minuto, y un 429 de cuota afecta a toda la cadena (R-free-quota).
- Los tokens no se cuentan: el adaptador no lee `usageMetadata` y la traza guarda `provider=None` (R-trace-provider).
- Login (@28): hay límite de intentos fallidos por cuenta y por IP (429 con `Retry-After`; ver §6 y `docs/manuals/login-limiter.md`).
- El chat sigue sin límite por IP: solo existe el tope de 1000 caracteres por pregunta.

## 9. Rutas y funcionalidades futuras
Se actualiza cuando una spec se aprueba (`planificado`) y cuando se implementa (`hecho`). Los ids `@21+` se asignan al crear cada spec en `docs/plans/specs/beta-2-0/`. Diseño en `docs/reports/2026-12-07-plan-sesiones-roles.md`.

| Ruta / módulo | Qué hará | Spec | Estado |
| --- | --- | --- | --- |
| `make api-dev` / `make web-dev` | Levantar la API inyectando el entorno (`make api-dev`) y el client sin secretos (`make web-dev`). | @21 | hecho |
| `make db-up` / `make db-down` / `make db-reset` | Postgres local en compose con esquema inicial por SQL de inicio (solo con volumen vacío). | @22 | hecho |
| `server/repos.py` · `server/repos_pg.py` · `make test-integration` | Repositorio de usuarios (doble en memoria y Postgres) y pruebas de integración contra el Postgres local. | @23 | hecho |
| `server/auth.py` · `deploy/initdb/0002_sessions_audit.sql` | Sesiones y auditoría (tablas, repositorios, doble en memoria) y lógica de login/resolve/logout sin HTTP. | @24 | hecho |
| `server/` repositorio + migraciones SQL (Postgres) | Usuarios, roles, sesiones y eventos de auditoría detrás de un protocolo (doble en memoria para tests). | Postgres + repositorio | idea |
| `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/me` · `server/deps.py` | Sesión por cookie `HttpOnly; Secure; SameSite=Lax`, rotación de id al iniciar sesión, CSRF por `Origin` (`KB_ALLOWED_ORIGINS`); `/chat/stream` exige sesión. | @25 | hecho |
| `require_role("admin")` · `GET /v1/admin/traces` · `GET /v1/admin/retrieval/coverage` | Auditoría del tráfico (solo metadatos) y backlog de vacíos para el Admin. | roles y auditoría | idea |
| `ChatService.events(question, access_id=…)` | `access_id` opaco por usuario en las trazas y vacíos, tomado de la sesión en `server/main.py`. | @25 | hecho |
| CLI de alta de usuarios (`create-user --role admin\|user`) | Alta del primer Admin, por terminal y con la contraseña pedida por prompt. | @26 | hecho |
| `server/ratelimit.py` · `KB_TRUSTED_PROXIES` | Límite de intentos de login por cuenta y por IP (429 con `Retry-After`) e IP real detrás de proxies de confianza; guía en `docs/manuals/login-limiter.md`. | @28 | hecho |
| `WikiSource` (FS → HTTP) | La wiki como servicio de solo lectura. | wiki como servicio | idea |
| Proveedor, modelo y tokens en las trazas · timeouts por capas · circuit breaker | Refactor del gateway. | refactor API | idea |

## 10. Cómo mantener este manual
- Toda spec que agregue o cambie un endpoint, un módulo de `server/`, una variable `KB_*` o un código de `BOOTSTRAP_CODES` actualiza este archivo en el mismo commit, incluida la tabla de la sección 9.
- La fila de Trazabilidad de esa spec incluye `docs/manuals/api.md`, y `/code-reviewer @NN` lo revisa.
- Los comandos y nombres de este manual se verifican contra el código (`grep`) antes del commit.
