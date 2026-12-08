# Plan: @24 · `require_role("admin")`, rutas `/v1/admin/*` y pruebas de escalada
<!-- Archivo: docs/plans/specs/beta-2-0/24-roles-admin-escalada.md · Plantilla v1.3 -->
Spec: @24 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- Diseño: `docs/reports/2026-12-07-plan-sesiones-roles.md` §3 (permisos), §6 (autorización) y §8 (pruebas de escalada). Decisión de la persona (no se reabre): el Admin audita el tráfico y es el primer responsable de la wiki (dueño del backlog de vacíos y de su salud, **no** su editor); el User sirve para probar la escalada.
- Esta spec da al Admin tres vistas de solo lectura por API (trazas, backlog de vacíos con cobertura, estado de la wiki), todas con solo metadatos, y fija con tests que un User o alguien sin sesión no llega a ellas.
- Rutas con los nombres del maestro: `/v1/admin/traces`, `/v1/admin/retrieval/coverage`. El estado de la wiki no tiene nombre en el maestro: se propone `/v1/admin/wiki` (P1).
- Depende de: @23 (sesiones, `current_user`, `audit_events`) · Toca contratos fijos: ninguno. Las respuestas cumplen el contrato de logs (solo metadatos: id de acceso, pregunta, rutas de páginas, coverage, proveedor, latencia); `coverage` ∈ `full|partial|none`.

## 1. Historia de usuario (Funcional)
- **Como** Admin (primer responsable de la wiki)
- **Quiero** ver qué se preguntó, con qué cobertura, qué vacíos quedaron y si la wiki cargó bien
- **Para** priorizar qué falta en la wiki sin leer los logs a mano, y tener la certeza de que un User no puede ver nada de esto

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `server/permissions.py`, cuando se lee, entonces `ROLE_CAPABILITIES` es el único mapa rol → capacidades, con `admin` ⊇ `{"admin.traces", "admin.coverage", "admin.wiki"}` y `user` sin ninguna capacidad que empiece con `admin.`; `require_role("admin")` devuelve una dependencia de FastAPI; y `require_role("otro")` (rol fuera del mapa) levanta `ValueError` al definirse.
- [ ] CA2 · Dada la app de `create_app(...)`, cuando se recorren sus `APIRoute`, entonces cada ruta cuyo `path` empieza con `/v1/admin/` tiene `REQUIRE_ADMIN` entre sus dependencias (recorrido recursivo del `dependant`) y su `name` es una capacidad de `ROLE_CAPABILITIES["admin"]` que no está en `ROLE_CAPABILITIES["user"]`; y hay al menos las tres rutas de este plan.
- [ ] CA3 · Dada la misma app, cuando se llama a **cada** `APIRoute` que no está en `PUBLIC_ROUTES = {("POST", "/v1/auth/login"), ("POST", "/v1/auth/logout")}` sin cookie (con `Origin` permitido en los POST), entonces responde 401 `{"error": "session_required"}` (niega por defecto; una ruta nueva sin protección rompe este test).
- [ ] CA4 · Dada una sesión válida de User, cuando hace `GET` a cada ruta `/v1/admin/*` del recorrido, entonces responde 403 `{"error": "forbidden"}` sin datos, y se registra `access_denied` con `actor_id` = id del User y `target` = path de la ruta (sin query).
- [ ] CA5 · Dada una sesión de User, cuando agrega `role=admin` o `roles=admin` en la query, `X-Role: admin` o `X-User-Roles: admin` en encabezados, una cookie `role=admin` o un cuerpo JSON `{"role": "admin"}`, entonces cada `/v1/admin/*` sigue respondiendo 403.
- [ ] CA6 · Dadas cookies alterada, vencida (reloj inyectado) y revocada, cuando se usan en cada `/v1/admin/*`, entonces responden 401; y dada una cookie fijada antes del login (valor inventado), cuando el Admin hace login, entonces recibe un token distinto y el valor fijado sigue dando 401 en `/v1/admin/traces`.
- [ ] CA7 · Dado un User, cuando intenta datos de otro usuario por URL (`GET /v1/admin/traces?access_id=<id de otro>`, `GET /v1/me?user_id=<uuid de otro>`, `GET /v1/users/<uuid de otro>`), entonces recibe 403, sus propios datos (los parámetros se ignoran) y 404, respectivamente; ninguna respuesta contiene el `access_id` ni el UUID del otro.
- [ ] CA8 · Dada una sesión de Admin y un `traces.jsonl` sintético en `tmp_path`, cuando hace `GET /v1/admin/traces?limit=N`, entonces responde 200 `{"traces": [...], "invalid_lines": k}` con a lo más `N` trazas (por defecto 50, máximo 200), de la más nueva a la más antigua; cada traza tiene solo las claves `ts, access_id, question, coverage, pages, missing, missing_count, provider, latency_ms, error, gap_id` (cualquier otra clave del archivo se descarta); las líneas que no son JSON o no son objeto se saltan y se cuentan en `invalid_lines`; `limit` no entero, < 1 o > 200 responde 422 `{"error": "invalid_limit"}`; y si el archivo no existe, `{"traces": [], "invalid_lines": 0}`.
- [ ] CA9 · Dada una sesión de Admin y archivos sintéticos `traces.jsonl` y `gaps.jsonl`, cuando hace `GET /v1/admin/retrieval/coverage?limit=N`, entonces responde 200 `{"totals": {"full": a, "partial": b, "none": c, "error": d}, "gaps": [...], "invalid_lines": k}`, donde `totals` cuenta todas las trazas por `coverage` (`error` = trazas con `coverage` nulo) y `gaps` trae a lo más `N` filas de `gaps.jsonl`, de la más nueva a la más antigua, cada una solo con `id, ts, access_id, question, coverage, pages, missing, missing_count`.
- [ ] CA10 · Dada una sesión de Admin y la wiki sintética de `tmp_path`, cuando hace `GET /v1/admin/wiki`, entonces responde 200 `{"index_present": bool, "page_count": n, "pages": [{"id", "path"}], "skipped": [{"path", "reason"}]}` según `WikiReader.list_pages()`, `WikiReader.skipped()` y la presencia de `_index.md`; sin títulos ni texto de páginas ni del índice.
- [ ] CA11 · Dada una wiki sintética cuya página e índice contienen una marca única (`WIKI_BODY_MARKER`) y un `traces.jsonl` con una línea que trae una clave extra `"text"` con esa marca, cuando el Admin consulta las tres rutas, entonces ninguna respuesta contiene la marca.
- [ ] CA12 · Dada una consulta exitosa del Admin a cualquier `/v1/admin/*`, cuando responde 200, entonces se registra `admin_view` con `actor_id` = Admin y `target` = path; `AUDIT_EVENTS` incluye `access_denied` y `admin_view`.
- [ ] CA13 · Dado `create_app(service, auth, admin=None)`, cuando un Admin llama a `/v1/admin/*`, entonces responde 503 `{"error": "admin_unavailable"}` (después de comprobar sesión y rol: un User sigue recibiendo 403); `build_admin(env)` arma `AdminData` desde `KB_LOGS_DIR` y `KB_WIKI_DIR` con los mismos códigos de `BOOTSTRAP_CODES` que hoy (`logs_unavailable`, `wiki_unavailable`); y `server/main.py` queda `app = create_app(build_service(), build_auth(), build_admin())` (ajuste de `test_15_ca8`).
- [ ] CA14 · Dado `docs/manuals/api.md`, cuando se lee, entonces documenta las tres rutas con sus respuestas y marca su fila de §9 con `@24`.

### Qué NO debe ocurrir ni revelarse
- [ ] Texto de páginas de la wiki, de `_index.md` o títulos en cualquier respuesta de `/v1/admin/*`.
- [ ] Que un User, alguien sin sesión o una cookie inválida obtengan cualquier dato de `/v1/admin/*` (ni conteos, ni "vacío").
- [ ] Que el rol venga del cliente o que la UI sea la única barrera.
- [ ] Que las rutas de Admin escriban o editen la wiki o los logs (solo lectura).
- [ ] Emails, ids internos, hashes o tokens en las respuestas o en `audit_events.target`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Admin `GET /v1/admin/traces?limit=2` con 5 trazas | 200 con las 2 más nuevas |
| User `GET /v1/admin/traces` | 403 `{"error":"forbidden"}` + `access_denied` |
| Sin cookie `GET /v1/admin/wiki` | 401 `{"error":"session_required"}` |
| User `GET /v1/admin/traces` con `X-Role: admin` | 403 |
| Caso "sin cobertura": traza con `coverage:"none"` y su fila en `gaps.jsonl` | aparece en `totals.none` y en `gaps` con sus `pages` y `missing`, sin texto de wiki |
| Admin `GET /v1/admin/traces?limit=500` | 422 `{"error":"invalid_limit"}` |
| `GET /v1/users/<uuid>` | 404 (no existe la ruta) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# server/permissions.py (@24 CA1 CA2)
ROLE_CAPABILITIES: Mapping[str, frozenset[str]] = {
    "admin": frozenset({"chat", "me", "admin.traces", "admin.coverage", "admin.wiki"}),
    "user": frozenset({"chat", "me"}),
}
def require_role(role: str) -> Callable[..., CurrentUser]   # 401 sin sesión, 403 forbidden + access_denied
REQUIRE_ADMIN = require_role("admin")
PUBLIC_ROUTES: frozenset[tuple[str, str]]

# server/logreader.py (@24 CA8 CA9) — solo lectura, O_NOFOLLOW, nunca escribe
TRACE_FIELDS: tuple[str, ...]; GAP_FIELDS: tuple[str, ...]
DEFAULT_LIMIT = 50; MAX_LIMIT = 200
def read_recent(path: Path, fields: Sequence[str], limit: int) -> tuple[list[dict], int]
def coverage_totals(path: Path) -> tuple[dict[str, int], int]

# server/admin.py (@24) — APIRouter(prefix="/v1/admin", dependencies=[Depends(REQUIRE_ADMIN)])
@dataclass(frozen=True) class AdminData: logs_dir: Path; wiki: WikiReader
GET /v1/admin/traces              name="admin.traces"
GET /v1/admin/retrieval/coverage  name="admin.coverage"
GET /v1/admin/wiki                name="admin.wiki"   (P1)

# server/main.py · server/bootstrap.py
def create_app(service=None, auth=None, admin: AdminData | None = None) -> FastAPI
def build_admin(env: Mapping[str, str] | None = None) -> AdminData | None
```
```json
GET /v1/admin/traces → {"traces":[{"ts":"…","access_id":"…","question":"…","coverage":"none","pages":["a.md"],"missing":["…"],"missing_count":1,"provider":null,"latency_ms":12,"error":null,"gap_id":"…"}],"invalid_lines":0}
GET /v1/admin/retrieval/coverage → {"totals":{"full":0,"partial":0,"none":1,"error":0},"gaps":[{"id":"…","ts":"…","access_id":"…","question":"…","coverage":"none","pages":[],"missing":["…"],"missing_count":1}],"invalid_lines":0}
GET /v1/admin/wiki → {"index_present":true,"page_count":3,"pages":[{"id":"horarios","path":"horarios.md"}],"skipped":[{"path":"x.md","reason":"symlink"}]}
```
- `missing` se muestra porque ya es la excepción declarada del contrato de logs (@09 P2/P8); no se agrega ningún campo nuevo.
- Orden de dependencias en `/v1/admin/*`: sesión (401) → rol (403) → datos disponibles (503) → parámetros (422).

### Archivos a crear / modificar
- `server/permissions.py`, `server/logreader.py`, `server/admin.py` (nuevos)
- `server/main.py` (incluye el router, `admin=`) · `server/bootstrap.py` (`build_admin`) · `server/repos.py` (`AUDIT_EVENTS`)
- `server/tests/test_24_admin_escalation.py` (nuevo) · ajuste de `server/tests/test_15_bootstrap.py` (`test_15_ca8`)
- `docs/manuals/api.md`

### Dependencias (completar o escribir "ninguna")
ninguna

### Casos borde
- `traces.jsonl` muy grande → se lee línea a línea con una cola de tamaño `limit` (memoria acotada); `coverage_totals` recorre el archivo completo (aceptable en la Beta; P2).
- `traces.jsonl` es un symlink → se trata como inexistente (O_NOFOLLOW).
- Línea con `coverage` fuera de `full|partial|none|null` → cuenta en `invalid_lines`, no en `totals`.
- El estado de la wiki refleja lo que cargó `WikiReader` al arrancar la API; cambios posteriores en disco no se ven hasta reiniciar.
- `/docs` y `/openapi.json` de FastAPI no son `APIRoute`: no entran al recorrido; su exposición queda para el endurecimiento.

### Fuera de alcance de este ticket
- Vista de `audit_events` para el Admin (en §3 del diseño; `@new` sugerido aparte), gestión de usuarios por API, roles `functional`/`dev`.
- Client de Admin (@28 sugerido, ver @25); límite de intentos (@27 sugerido).
- Mover trazas a Postgres; filtros por fecha o usuario; dashboards (fuera de la etapa).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @24`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @24` (al menos uno por CA, etiquetados `@24 CAx`) — `make test` en verde, sin red ni base de datos.
- [ ] `/eval-runner @24`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @24` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@24]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/permissions.py` | `ROLE_CAPABILITIES`, `require_role()`, `REQUIRE_ADMIN`, `PUBLIC_ROUTES` | CA1, CA2, CA3, CA4, CA5 | planificado |
| código | `server/logreader.py` | `read_recent()`, `TRACE_FIELDS`, `GAP_FIELDS` | CA8, CA9, CA11 | planificado |
| código | `server/logreader.py` | `coverage_totals()` | CA9 | planificado |
| endpoint | `server/admin.py` | `GET /v1/admin/traces` | CA8, CA11, CA12 | planificado |
| endpoint | `server/admin.py` | `GET /v1/admin/retrieval/coverage` | CA9, CA11, CA12 | planificado |
| endpoint | `server/admin.py` | `GET /v1/admin/wiki` | CA10, CA11, CA12 | planificado |
| código | `server/admin.py` | `AdminData` | CA13 | planificado |
| código | `server/repos.py` | `AUDIT_EVENTS` + `access_denied`, `admin_view` | CA4, CA12 | planificado |
| código | `server/main.py`, `server/bootstrap.py` | `create_app(..., admin=)`, `build_admin()` | CA13 | planificado |
| doc | `docs/manuals/api.md` | rutas de Admin, §9 | CA14 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca1_role_capabilities_single_map` | CA1 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca2_admin_routes_require_admin` | CA2 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca3_all_routes_deny_without_session` | CA3 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca4_user_gets_403_and_access_denied` | CA4 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca5_client_supplied_role_ignored` | CA5 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca6_bad_cookies_401_and_fixation` | CA6 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca7_idor_other_user_ids` | CA7 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca8_traces_fields_order_limit` | CA8 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca9_coverage_totals_and_gaps` | CA9 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca10_wiki_status_metadata_only` | CA10 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca11_no_wiki_text_in_admin_responses` | CA11 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca12_admin_view_audited` | CA12 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca13_admin_unavailable_and_wiring` | CA13 | planificado |
| test | `server/tests/test_15_bootstrap.py` | ajuste de `test_15_ca8` (línea de `main.py`) | CA13 | planificado |
| test | `server/tests/test_24_admin_escalation.py` | `test_24_ca14_manual_documents_admin_routes` | CA14 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: ¿se acepta `/v1/admin/wiki` como nombre de la ruta de estado de la wiki (no está en el maestro)?]
- [PREGUNTA P2: ¿alcanza recorrer `traces.jsonl` completo para los totales, o se quiere acotar a un período (por ejemplo, últimos N días)?]
- [PREGUNTA P3: ¿el Admin puede ver los títulos de las páginas en el estado de la wiki? El plan los excluye por ser contenido de la wiki.]
- [PREGUNTA P4: ¿se agrega ya la vista de `audit_events` para el Admin (§3 del diseño) como spec aparte, o se pospone?]
