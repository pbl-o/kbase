# Diseño: sesiones con Admin y User (Beta 2.0) · 2026-12-07

Documento de diseño, no es una spec. Fija el flujo y los matices del primer paso de la Beta 2.0 para que las specs (`docs/plans/specs/beta-2-0/`, desde @20) nazcan alineadas entre sí y con el plan original (`../extras/KB_Assistant_Master_Document_EN.pdf`, §1.2 y Parte II).

Decisiones de la persona (2026-12-07):
- Antes de cualquier sesión se cambia la etapa en `CLAUDE.md`.
- Usuarios y sesiones van en **Postgres ya**.
- Los secretos se usan **sin verlos** (ver `2026-12-07-secretos-estrategia.md`).
- Las specs siguen la numeración desde @20.

## 1. Objetivo y alcance
- **Admin:** audita el tráfico y es el primer responsable de la wiki.
- **User:** sirve para probar la escalada de privilegios y lo que ve cada rol.
- **Después:** los roles Funcional (especialista, en el maestro) y Dev reciben atributos de estos dos roles. El modelo debe admitir roles nuevos sin reescribir el esquema.
- **Fuera de este paso:**
  - registro abierto;
  - recuperación de contraseña;
  - historial de chat;
  - recuperación por código para el rol user;
  - respuestas recortadas por rol (maestro §2: "user: trimmed answers, template titles");
  - puntaje de riesgo;
  - límites diarios.

  En este paso, el User ve el mismo chat que hoy.

## 2. Puerta previa: cambio de etapa (@20)
Hoy `CLAUDE.md` deja fuera de alcance "Cuentas, roles, sesiones, Postgres" y obliga a detenerse. La spec @20 (meta, aprobada por una persona):
- pasa `CLAUDE.md` a la etapa **"Beta 2.0 / pre-MVP"**: permite sesiones, roles y Postgres, y mantiene fuera RAG, crossover, staging y dashboards;
- agrega reglas nuevas:
  - "la autorización se decide solo en el servidor";
  - "ningún rol ni dato de usuario viene del cliente";
  - "contraseñas y llaves de sesión nunca en git, logs ni mensajes";
- crea `docs/plans/specs/beta-2-0/` y amplía el hook para que la aprobación humana cubra esa subcarpeta;
- deja el mapa del repo al día (`docs/manuals/`, `beta-2-0/`).

## 3. Roles y permisos

| Capacidad | Admin | User | Nota |
| --- | --- | --- | --- |
| Chat (`POST /chat/stream`) | ✓ | ✓ | Con sesión. Sin sesión → 401. |
| Ver su propia sesión (`GET /v1/me`) | ✓ | ✓ | Devuelve id opaco y roles; nunca el hash ni la sesión de otro. |
| Ver trazas (`GET /v1/admin/traces`) | ✓ | ✗ | Solo metadatos (contrato de logs de `CLAUDE.md`). |
| Ver backlog de vacíos y cobertura (`GET /v1/admin/retrieval/coverage`) | ✓ | ✗ | Lo que hoy es `server/logs/gaps.jsonl`. |
| Ver estado de la wiki (páginas, `_index.md`, omitidas) | ✓ | ✗ | Lectura vía `WikiReader`; sin texto de páginas en la respuesta. |
| Ver eventos de auditoría (logins, accesos denegados) | ✓ | ✗ | Tabla `audit_events`. |
| Gestionar usuarios | (después) | ✗ | Por ahora, solo con la CLI (§7). |

- **Rutas:** los nombres siguen la tabla de endpoints de operaciones del maestro (`/v1/admin/traces`, `/v1/admin/retrieval/coverage`, `/v1/me`) para que el MVP se sume sin renombrar. `POST /chat/stream` conserva su ruta actual (contrato SSE fijo).
- **"Responsable de la wiki":**
  - el Admin es dueño del **backlog de vacíos y de la salud de la wiki**, no su editor;
  - la app sigue siendo solo lectura sobre `wiki/` (regla 7, y luego el servicio de wiki);
  - editar la wiki se hace en su propio repo o flujo, con la skill `wiki-authoring-beta`.
- **Modelo de roles:** tablas `roles` y `user_roles` (no un booleano `is_admin`), para sumar `functional` y `dev` sin migraciones destructivas. Los permisos se expresan en código como un mapa rol → capacidades, con un solo punto de verdad.

## 4. Datos (Postgres)
- **Tablas mínimas:**
  - `users`: `id` uuid, `email` único, `password_hash`, `created_at`, `disabled_at`.
  - `roles`: `name`; semilla con `admin` y `user`.
  - `user_roles`: `user_id`, `role`.
  - `sessions`: `id` opaco aleatorio de 256 bits; en la tabla se guarda su **hash**, no el valor. Además `user_id`, `created_at`, `expires_at`, `revoked_at`, `last_seen_at`.
  - `audit_events`: `at`, `actor_id` (nullable), `event` (`login_ok`, `login_failed`, `logout`, `access_denied`, `admin_view`), `target` y `ip_hash`. Sin contraseñas, sin cookies y sin texto de preguntas.
- **Migraciones:** archivos SQL numerados en `server/migrations/`, aplicados por un comando de make. Nada de crear tablas al vuelo desde el código de la app.
- **Repositorio:** un protocolo en `server/` (`UserRepo`, `SessionRepo`, `AuditRepo`).
  - En tests, un doble en memoria (regla 3: sin red).
  - Contra Postgres real, un target opcional `make test-integration` con el Postgres del compose. No forma parte de `make test`.
- **Trazas:** `access_id` ya existe en `server/gaplog.py` (`ACCESS_ID_RE`) y en `ChatService.events(question, access_id=None)` (`server/chat.py`). `server/main.py` pasa `None` (decisión @12 P2 y @15 D3).
  - Con sesiones, se pasa un **id opaco por usuario**, derivado y estable, nunca el email.
  - Las trazas siguen en JSONL en esta etapa. Moverlas a Postgres es otra spec.

## 5. Flujo de autenticación
1. **`POST /v1/auth/login`** (email + contraseña):
   - verificación con **argon2id**, con rehash si cambian los parámetros;
   - mensaje de error único y genérico, sin decir si el email existe (memoria "errores sin rutas crudas");
   - límite de intentos por IP y por cuenta.
   - Al aceptar:
     - **crea una sesión nueva** con id nuevo, lo que evita la fijación de sesión;
     - entrega la cookie `HttpOnly; Secure; SameSite=Lax; Path=/`, con expiración corta (por ejemplo 8 h) y renovación deslizante con tope absoluto;
     - registra `login_ok`.
2. **`POST /v1/auth/logout`:** marca `revoked_at` y borra la cookie.
3. **`GET /v1/me`:** devuelve el id opaco y los roles. El client lo usa **solo para mostrar u ocultar** cosas.
4. **CSRF:** en toda ruta que cambie estado (login, logout, chat), se usa `SameSite=Lax` más un token de doble envío o la verificación del encabezado `Origin`. El chat SSE es un POST, así que también lo cubre.
5. **Dónde vive la sesión:** Next.js reenvía `/chat/stream` (y reenviará `/v1/*`) al server con su rewrite (`client/next.config.ts`). Así la cookie es del mismo origen, sin CORS.

## 6. Autorización
- **Una sola dependencia de FastAPI:**
  - `current_user()` resuelve la sesión desde la cookie (hash, revocación, expiración);
  - `require_role("admin")` protege **todas** las rutas `/v1/admin/*`;
  - las rutas nuevas niegan por defecto, y un test recorre las rutas de la app y exige que cada `/v1/admin/*` tenga la dependencia.
- **El servidor decide.** Cualquier rol o id que venga en el cuerpo, la query o un encabezado se ignora.
- **La UI** oculta enlaces de admin al User, pero eso es presentación: la protección está en el servidor.

## 7. Alta del primer Admin y del User de prueba
- Con un comando de terminal que corre una persona: `cd server && uv run python -m admin_cli create-user --role admin` (nombre final en la spec).
  - Pide la contraseña **por prompt**, nunca por argumento, variable de entorno o archivo.
  - Registra un evento de auditoría.
- El User de prueba se crea igual, con `--role user`.
- Sin credenciales por defecto, sin semillas con contraseñas y sin usuarios en fixtures reales. Los tests crean usuarios en el doble en memoria.

## 8. Pruebas de escalada de privilegios (objetivo explícito)
Todas en `server/tests/`, con el doble en memoria:

| Caso | Esperado |
| --- | --- |
| User → cualquier `GET /v1/admin/*` | 403 y `audit_events.access_denied` |
| Sin cookie → `/chat/stream` o `/v1/*` | 401 |
| Cookie alterada, expirada o revocada | 401 |
| User envía `role: admin` en cuerpo, query o encabezado | Se ignora: sigue siendo User (403 en admin) |
| Sesión fijada antes del login (id preexistente) | El login entrega un id distinto |
| Id de otro usuario en una URL (IDOR) | 403 o 404, sin datos ajenos |
| Respuestas de `/v1/admin/traces` | Sin texto de wiki ni de preguntas completas más allá del contrato de logs |
| Lista de rutas | Toda `/v1/admin/*` tiene `require_role("admin")` |

En el client (Vitest): como User, la vista no muestra entradas de admin. Como Admin, sí.

## 9. Client
- Página de login y estado de sesión, con los textos en `server/messages/es-CL.yaml` (claves nuevas `# @NN CAx`).
- Vista de Admin: tabla de trazas, backlog de vacíos y estado de la wiki, protegidas por `GET /v1/me` y por el 403 del servidor.
- El chat SSE no cambia su contrato; solo viaja con la cookie.

## 10. Dependencias nuevas (regla 9: cada una con su fila en "Dependencias" de una spec aprobada)
- Driver de Postgres: `psycopg` (v3).
- Hash de contraseñas: `argon2-cffi`.
- Migraciones: SQL plano con un runner mínimo propio, o una herramienta. Se decide en la spec de Postgres; preferencia: sin herramienta nueva.
- Las políticas `exclude-newer` (uv) y `minimumReleaseAge` (pnpm) aplican igual. No se editan `exclude-newer-package` ni `minimumReleaseAgeExclude`.

## 11. Infraestructura
- **Postgres local:** servicio `postgres` en `deploy/compose.yaml` (`deploy/` hoy está vacío), con volumen local. La contraseña sale del flujo de secretos (etapa 1 o 2).
- **Secretos nuevos:** `DATABASE_URL` y `SESSION_SECRET`, por el mismo camino que `GEMINI_API_KEY` ("usar sin ver").
- **CI:** `make test` sigue sin base de datos. Los tests de integración con `services: postgres` efímero van en un workflow aparte, en una etapa posterior (`docs/manuals/github-actions.md` §8).
- **Hosting sigue abierto.** Postgres sirve en las dos opciones del maestro (VPS + Compose, o Render con Postgres administrado), así que no bloquea esta etapa.

## 12. Specs propuestas (en `docs/plans/specs/beta-2-0/`)
Cada una chica, con tests primero y aprobación humana:

| Orden | Spec | Contenido | Depende de |
| --- | --- | --- | --- |
| 1 | @20 | Etapa Beta 2.0 en `CLAUDE.md`, carpeta `beta-2-0/`, hook con subcarpeta, agentes | — |
| 2 | @21 | Secretos etapa 1: `make api-dev` / `web-dev` + propuesta de `deny` | @20 |
| 3 | @22 | Postgres en compose + protocolo de repositorio + migraciones (`users`, `roles`, `user_roles`) | @20, @21 |
| 4 | @23 | Login, logout, `/v1/me`, sesiones, CSRF, límite de intentos, `audit_events` | @22 |
| 5 | @24 | `require_role` + `/v1/admin/traces` + `/v1/admin/retrieval/coverage` + estado de wiki + pruebas de escalada; `access_id` en trazas | @23 |
| 6 | @25 | Client: login, estado de sesión, vista de Admin | @24 |
| 7 | @26 | CLI de alta de usuarios (Admin y User) | @22 |

- Los ids son tentativos: se fijan al crear cada spec con `/spec-creator @new`.
- La etapa 2 de secretos (sops + age) se intercala antes de @22 si la persona la prefiere antes de `DATABASE_URL`.
- **Eval:** ninguna de estas specs toca navigator, coverage, answer, prompts ni gateway, así que `/eval-runner` no es obligatorio.

## 13. Encaje con la hoja de ruta
Reordena la hoja de ruta del informe de traspaso (§5):
1. GitHub + Actions y etapas 1 a 3 de secretos. Las sesiones agregan secretos, así que conviene tenerlas antes.
2. **@20**, el cambio de etapa.
3. **Sesiones y roles (@21–@26).**
4. Wiki como servicio (antes "@20"; toma el próximo id libre).
5. Refactor de la API, contenedores, endurecimiento de FastAPI y Caddy.
6. Registro abierto.

Riesgos que este orden asume:
- **Sesiones antes del endurecimiento:** flags de cookie y `Secure` detrás de Caddy, CORS si el client se separa de origen. Se mitiga con la cookie del mismo origen (rewrite de Next) y con pruebas de flags en @23.
- **Postgres antes del hosting:** se mitiga con el protocolo de repositorio y SQL portable.
- **Recuperación por rol del maestro** (código para users, navegador para admin y especialista): queda **fuera**. El User de esta etapa sigue usando el navegador sobre la wiki demo, y es aceptable mientras la wiki sea sintética (regla 8 y `beta_free`). Antes de usar la wiki oficial con usuarios reales, hay que revisarlo.
