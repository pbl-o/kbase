# Plan: @28 · Vista de Admin en el client
<!-- Archivo: docs/plans/specs/beta-2-0/28-client-vista-admin.md · Plantilla v1.3 -->
Spec: @28 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-08

## 0. Contexto
- Es la parte que @24 (§ "Fuera de alcance": "Client de Admin (@28 sugerido, ver @25)") y @25 (§0 "División" y § "Fuera de alcance") dejaron como `@28` sugerido: una pantalla de gestión mínima en `client/` que muestra las tres vistas de solo lectura de @24 y su entrada en el encabezado. Diseño: `docs/reports/2026-12-07-plan-sesiones-roles.md` §3 (permisos), §6 ("la UI oculta enlaces de admin al User, pero eso es presentación"), §8 (último párrafo: "En el client (Vitest): como User, la vista no muestra entradas de admin. Como Admin, sí") y §9 (vista de Admin).
- Solo consume las rutas de @24 (planificadas en @24, aún no implementadas: `grep -rn "@24" server/` no da resultados): `GET /v1/admin/traces`, `GET /v1/admin/retrieval/coverage`, `GET /v1/admin/wiki` (nombre aún en P1 de @24). No se inventan rutas: lo que falta queda en §5.
- Reutiliza lo planificado en @25 (aún no implementado): `fetchMe()`, `MeResult` y `Me` de `client/lib/session.ts`, `loadAuthTexts()`, `Header.tsx` con el resultado de sesión, el rewrite `/v1/:path*` de `client/next.config.ts` y la navegación con `window.location.assign`. Reutiliza lo ya implementado en @17: `parseMessagesYaml()` y `MessagesFormatError` de `client/lib/uiTexts.ts`.
- Regla 10: la UI solo muestra u oculta; quien autoriza es el servidor (401/403 de @23/@24). Regla 11: el rol se lee de la respuesta de `GET /v1/me`; el client nunca lo envía.
- **No es un dashboard** (fuera de la etapa según `CLAUDE.md`): tres tablas de texto con lo que devuelve el servidor, sin gráficos, series de tiempo, filtros, búsqueda, orden propio, paginación, autorrefresco, exportación ni cálculos propios. Los únicos conteos son los que ya entrega @24 (`totals`, `page_count`, `invalid_lines`); ver P9.
- Depende de: @24 (rutas `/v1/admin/*`, 401/403/503), @25 (`session.ts`, `Header.tsx` con sesión, rewrite `/v1/*`). Para la prueba manual también @23 (login) y @26 (crear un Admin y un User). · Toca contratos fijos: ninguno (no toca SSE, gateway ni `retrieve`; muestra `coverage` con los valores `full|partial|none` tal como llegan).

## 1. Historia de usuario (Funcional)
- **Como** Admin (primer responsable de la wiki)
- **Quiero** abrir una página desde el encabezado donde vea las últimas preguntas con su cobertura, los vacíos pendientes y si la wiki cargó bien
- **Para** saber qué falta en la wiki sin pedirle a nadie que lea los registros, sabiendo que una persona con cuenta User no ve esa entrada y, aunque escriba la dirección a mano, no ve ningún dato

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `client/lib/admin.ts`, cuando se lee como texto, entonces lleva `// @28`; sus únicas líneas `import` son de `"./session"` (`fetchMe` y tipos); no contiene `document.cookie`, `localStorage`, `sessionStorage`, `console.`, `window`, `dangerouslySetInnerHTML` ni caracteres fuera de ASCII; las únicas cadenas que empiezan con `/v1/` son exactamente `"/v1/admin/traces"`, `"/v1/admin/retrieval/coverage"` y `"/v1/admin/wiki"`; y `ADMIN_PATHS` es exactamente `{traces: "/v1/admin/traces", coverage: "/v1/admin/retrieval/coverage", wiki: "/v1/admin/wiki"}`.
- [ ] CA2 · Dado `headerAdminLink(result, text)` (puro), cuando `result` es `{kind: "ok", me: {accessId, roles}}` y `roles` contiene exactamente la cadena `"admin"`, entonces devuelve `{href: "/admin", text}`; y devuelve `null` con `roles` `["user"]`, `[]`, `["Admin"]` o `["administrator"]`, y con `{kind: "anonymous"}` o `{kind: "unavailable"}`.
- [ ] CA3 · Dados `fetchTraces(fetchImpl)`, `fetchCoverage(fetchImpl)` y `fetchWikiStatus(fetchImpl)` con un `fetch` doble, cuando se llama a cada una, entonces hace exactamente una llamada con URL igual a su valor de `ADMIN_PATHS` (sin query), y un `init` con exactamente `{method: "GET", credentials: "same-origin"}` (sin `headers` ni `body`); y la promesa nunca se rechaza.
- [ ] CA4 · Dada cualquiera de las tres funciones de CA3, cuando el servidor responde 200 con un cuerpo válido, entonces devuelve `{kind: "ok", data}`; con 401 `{kind: "session_required"}`; con 403 `{kind: "forbidden"}`; y con 503, 422, cualquier otro estado, cuerpo que no es JSON, cuerpo con forma inválida (CA5–CA7) o error de red, `{kind: "unavailable"}`.
- [ ] CA5 · Dado un 200 de `/v1/admin/traces`, cuando `fetchTraces` lo procesa, entonces el cuerpo es válido solo si es un objeto con `traces` arreglo e `invalid_lines` entero ≥ 0; `data` es `{rows, invalidLines}`, donde cada fila es un arreglo de celdas en el orden de `TRACE_COLUMNS = ["ts", "access_id", "question", "coverage", "pages", "missing_count", "provider", "latency_ms", "error"]`, en el mismo orden en que llegaron; los elementos de `traces` que no son objeto (incluidos `null` y arreglos) se omiten; cualquier otra clave del objeto (por ejemplo `gap_id` o una clave `"text"` con una marca única) no aparece en ninguna celda; y cada celda sigue `toCell`: cadena → igual; número finito → `String(n)`; arreglo → sus elementos de tipo cadena unidos con `", "`; cualquier otro valor (`null`, ausente, booleano, objeto) → `""`.
- [ ] CA6 · Dado un 200 de `/v1/admin/retrieval/coverage`, cuando `fetchCoverage` lo procesa, entonces el cuerpo es válido solo si `totals` es un objeto con `full`, `partial`, `none` y `error` enteros ≥ 0, `gaps` es un arreglo e `invalid_lines` es entero ≥ 0; `data` es `{totals: {full, partial, none, error}, rows, invalidLines}`, con filas en el orden de `GAP_COLUMNS = ["ts", "access_id", "question", "coverage", "pages", "missing"]` y las mismas reglas de CA5 (orden recibido, no objetos omitidos, claves extra como `id` descartadas, `toCell`).
- [ ] CA7 · Dado un 200 de `/v1/admin/wiki`, cuando `fetchWikiStatus` lo procesa, entonces el cuerpo es válido solo si `index_present` es booleano, `page_count` entero ≥ 0, y `pages` y `skipped` son arreglos; `data` es `{indexPresent, pageCount, pages, skipped}`, con `pages` en columnas `WIKI_PAGE_COLUMNS = ["id", "path"]` y `skipped` en `SKIPPED_COLUMNS = ["path", "reason"]`, con las reglas de CA5; una clave extra `title` o `"text"` con una marca única en una página no aparece en ninguna celda.
- [ ] CA8 · Dado `loadAdminScreen(fetchImpl)` con un `fetch` doble que cuenta llamadas, cuando `GET /v1/me` da `anonymous`, entonces devuelve `{kind: "redirect_login"}` con 1 llamada en total; con `unavailable`, `{kind: "unavailable"}` con 1 llamada; con `ok` sin el rol `"admin"`, `{kind: "forbidden"}` con 1 llamada (ninguna a `/v1/admin/*`); y con `ok` y rol `"admin"`, hace 4 llamadas (`/v1/me` y las tres de `ADMIN_PATHS`); la promesa nunca se rechaza.
- [ ] CA9 · Dado `loadAdminScreen` con `/v1/me` de Admin, cuando alguna de las tres rutas da `session_required`, entonces devuelve `{kind: "redirect_login"}`; si ninguna da `session_required` y alguna da `forbidden`, entonces `{kind: "forbidden"}` sin datos de las otras (el servidor manda aunque `/v1/me` diga Admin); y si no, `{kind: "ready", traces, coverage, wiki}`, donde cada sección es `{kind: "ok", data}` o `{kind: "unavailable"}` de forma independiente.
- [ ] CA10 · Dado `client/lib/adminTexts.ts`, cuando `loadAdminTexts(yaml)` recibe `server/messages/es-CL.yaml`, entonces devuelve exactamente las propiedades de `ADMIN_TEXT_KEYS` (§2), lanza `MessagesFormatError(null)` si falta alguna clave o está en blanco, y en el YAML cada una de las 28 claves lleva encima un comentario `# @28 CAx`; el archivo sigue el subconjunto de YAML de `parseMessagesYaml` (test de @17 con el archivo real en verde).
- [ ] CA11 · Dados `client/app/admin/page.tsx` y `client/app/AdminScreen.tsx`, cuando se leen como texto, entonces `admin/page.tsx` lee `server/messages/es-CL.yaml` igual que `client/app/page.tsx` (`process.cwd()`, `".."`, `"server"`, `"messages"`, `"es-CL.yaml"`), llama a `loadAdminTexts` y pasa los textos a `<AdminScreen texts=`; `AdminScreen.tsx` empieza con `"use client"`, contiene `loadAdminScreen(` una sola vez y `window.location.assign("/login")`, y no contiene `fetch(`, `localStorage`, `sessionStorage`, `document.cookie`, `dangerouslySetInnerHTML`, `setInterval`, `setTimeout`, `<canvas`, `<svg`, `<input`, `<select`, `onChange` ni caracteres fuera de ASCII (todo texto llega por `texts`).
- [ ] CA12 · Dado `client/app/Header.tsx`, cuando se lee como texto, entonces contiene `headerAdminLink(` y recibe el texto del enlace por la prop `adminLinkText`; no contiene la cadena `"/admin"` (el `href` sale solo del resultado de `headerAdminLink`); y `client/app/page.tsx` y `client/app/admin/page.tsx` pasan `adminLinkText=` a `<Header`. El caso de `client/lib/__tests__/test_25_session.test.ts` (planificado en @25 CA10) que fija "Header sin entrada de Admin" se reemplaza por esta aserción (ver P4).
- [ ] CA13 · Dado `make test`, cuando corre Vitest, entonces pasan los tests de @28 y los de @13, @15, @17 y @25 sin cambios en sus aserciones salvo el reemplazo de CA12; y pytest no cambia su total.

### Qué NO debe ocurrir ni revelarse
- [ ] Que una persona sin rol `"admin"` en `/v1/me` vea la entrada del encabezado, o que el client llame a `/v1/admin/*` en su nombre desde la vista.
- [ ] Que el client decida permisos: si el servidor responde 403, no se muestra ningún dato aunque `/v1/me` diga Admin.
- [ ] Que el client envíe un rol, un `access_id`, un id de usuario o cualquier encabezado o query propio en las peticiones de Admin.
- [ ] Que se muestre una clave que la respuesta traiga de más (texto de páginas, títulos, `gap_id`, `id`), o que el HTML use `dangerouslySetInnerHTML`.
- [ ] Que los datos de Admin se guarden en `localStorage`, `sessionStorage`, cookies propias, la URL o la consola.
- [ ] Textos al usuario escritos en el código en vez de `server/messages/es-CL.yaml`.
- [ ] Elementos de dashboard: gráficos, series de tiempo, filtros, búsqueda, orden o paginación propios, autorrefresco, exportación o cálculos que el servidor no entrega.
- [ ] Editar la wiki, los registros o usuarios desde la vista (todo es solo lectura).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Admin abre `/` | el encabezado muestra el enlace con el texto de `header_admin_link` hacia `/admin` |
| User abre `/` | el encabezado no muestra entrada de Admin (`headerAdminLink` → `null`) |
| User escribe `/admin` a mano | `loadAdminScreen` → `forbidden` tras 1 llamada (`/v1/me`); se ve `admin_forbidden`; ninguna llamada a `/v1/admin/*` |
| Admin con `/v1/me` correcto, pero el servidor responde 403 en `/v1/admin/traces` | `forbidden`; no se muestran las otras secciones |
| Sin sesión abre `/admin` | `redirect_login` → `window.location.assign("/login")` |
| Caso "sin cobertura": traza `{"coverage": "none", "pages": [], "missing": ["…"], …}` y su fila en `gaps` | fila de trazas con celda `coverage` = `none` y `pages` = `""`; fila en la tabla de vacíos con su `missing`; `totals.none` la cuenta. El texto de `no_answer` no aparece (no viene en la respuesta) |
| `/v1/admin/wiki` responde 503 `admin_unavailable` y las otras dos 200 | trazas y vacíos se muestran; la sección de la wiki muestra `admin_unavailable` |
| Traza con clave extra `"text": "MARCA-UNICA"` | ninguna celda contiene `MARCA-UNICA` |
| `traces` vacío | la tabla muestra `admin_empty_list` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```ts
// client/lib/admin.ts  (@28) — solo importa de "./session" (planificado en @25)
import { fetchMe } from "./session";
import type { MeResult } from "./session";

export const ADMIN_PATHS = {
  traces: "/v1/admin/traces",
  coverage: "/v1/admin/retrieval/coverage",
  wiki: "/v1/admin/wiki",
} as const;                                                        // @28 CA1 CA3
export const TRACE_COLUMNS = ["ts", "access_id", "question", "coverage", "pages",
  "missing_count", "provider", "latency_ms", "error"] as const;    // @28 CA5
export const GAP_COLUMNS = ["ts", "access_id", "question", "coverage", "pages", "missing"] as const; // @28 CA6
export const WIKI_PAGE_COLUMNS = ["id", "path"] as const;          // @28 CA7
export const SKIPPED_COLUMNS = ["path", "reason"] as const;        // @28 CA7

export type AdminResult<T> =
  | { kind: "ok"; data: T } | { kind: "session_required" } | { kind: "forbidden" } | { kind: "unavailable" };
export type TracesData = { rows: string[][]; invalidLines: number };
export type CoverageData = {
  totals: { full: number; partial: number; none: number; error: number };
  rows: string[][]; invalidLines: number;
};
export type WikiStatusData = { indexPresent: boolean; pageCount: number; pages: string[][]; skipped: string[][] };
export type Section<T> = { kind: "ok"; data: T } | { kind: "unavailable" };
export type AdminScreenModel =
  | { kind: "redirect_login" } | { kind: "forbidden" } | { kind: "unavailable" }
  | { kind: "ready"; traces: Section<TracesData>; coverage: Section<CoverageData>; wiki: Section<WikiStatusData> };

export function headerAdminLink(result: MeResult, text: string): { href: "/admin"; text: string } | null; // CA2
export function toCell(value: unknown): string;                                                         // CA5
export function fetchTraces(fetchImpl: typeof fetch): Promise<AdminResult<TracesData>>;                 // CA3 CA4 CA5
export function fetchCoverage(fetchImpl: typeof fetch): Promise<AdminResult<CoverageData>>;             // CA3 CA4 CA6
export function fetchWikiStatus(fetchImpl: typeof fetch): Promise<AdminResult<WikiStatusData>>;         // CA3 CA4 CA7
export function loadAdminScreen(fetchImpl: typeof fetch): Promise<AdminScreenModel>;                    // CA8 CA9
```
```ts
// client/lib/adminTexts.ts  (@28 CA10) — usa parseMessagesYaml y MessagesFormatError de ./uiTexts
export const ADMIN_TEXT_KEYS = {
  headerAdminLink: "header_admin_link",
  title: "admin_title",
  forbidden: "admin_forbidden",
  unavailable: "admin_unavailable",
  emptyList: "admin_empty_list",
  invalidLines: "admin_invalid_lines",
  tracesHeading: "admin_traces_heading",
  coverageHeading: "admin_coverage_heading",
  totalsHeading: "admin_totals_heading",
  gapsHeading: "admin_gaps_heading",
  wikiHeading: "admin_wiki_heading",
  indexPresent: "admin_index_present",
  indexMissing: "admin_index_missing",
  pageCount: "admin_page_count",
  skippedHeading: "admin_skipped_heading",
  colTime: "admin_col_time",
  colAccessId: "admin_col_access_id",
  colQuestion: "admin_col_question",
  colCoverage: "admin_col_coverage",
  colPages: "admin_col_pages",
  colMissing: "admin_col_missing",
  colMissingCount: "admin_col_missing_count",
  colProvider: "admin_col_provider",
  colLatency: "admin_col_latency",
  colError: "admin_col_error",
  colPageId: "admin_col_page_id",
  colPath: "admin_col_path",
  colReason: "admin_col_reason",
} as const;
export type AdminTexts = { [K in keyof typeof ADMIN_TEXT_KEYS]: string };
export function loadAdminTexts(text: string): AdminTexts;
```
- Peticiones: `fetchImpl(path, { method: "GET", credentials: "same-origin" })`, sin query: el servidor aplica su `limit` por defecto (50, @24 CA8/CA9). El client no manda `limit` (P7).
- `loadAdminScreen`: `fetchMe` → si `ok` y rol `"admin"`, las tres rutas en paralelo (`Promise.all`; cada una ya nunca rechaza) → precedencia `session_required` > `forbidden` > secciones independientes.
- Pantalla (`AdminScreen.tsx`, cliente): estado inicial vacío (solo `texts.title`); un `useEffect` llama a `loadAdminScreen(fetch)` una vez; `redirect_login` → `window.location.assign("/login")`; `forbidden` → `texts.forbidden`; `unavailable` → `texts.unavailable`; `ready` → tres secciones con `<table>` de texto plano: trazas (`TRACE_COLUMNS`), cobertura (fila de `totals` con las etiquetas `full`, `partial`, `none`, `error` tal como llegan, más la tabla de vacíos con `GAP_COLUMNS`) y wiki (`indexPresent`/`indexMissing`, `pageCount` + número, tabla de páginas y tabla de omitidas con `skippedHeading`). Si `invalidLines > 0`, se muestra `texts.invalidLines` seguido del número. Lista vacía → `texts.emptyList`. Los valores `coverage`, `error` y `reason` se muestran como código, sin traducir (P3).
- Encabezado: `Header` (tras @25 recibe el resultado de sesión) agrega la prop `adminLinkText: string` y muestra `<Link href={link.href}>{link.text}</Link>` solo si `headerAdminLink(result, adminLinkText)` no es `null`, en la vista de escritorio y en el menú móvil.
- `client/app/admin/page.tsx` (servidor): lee el YAML una vez, llama a `loadAdminTexts` (y a `loadAuthTexts` de @25 para el encabezado), y monta `Header` igual que la página `/` y `<AdminScreen texts={adminTexts} />`. El HTML de `/admin` sin sesión solo trae etiquetas; los datos llegan después, por `fetch`, si el servidor lo permite.

### Archivos a crear / modificar
- `client/lib/admin.ts`, `client/lib/adminTexts.ts` (nuevos)
- `client/app/admin/page.tsx`, `client/app/AdminScreen.tsx` (nuevos)
- `client/app/Header.tsx` (prop `adminLinkText`, enlace condicional) · `client/app/page.tsx` (pasa `adminLinkText`)
- `server/messages/es-CL.yaml` (28 claves nuevas con `# @28 CAx`)
- `client/lib/__tests__/test_28_admin_view.test.ts` (nuevo) · ajuste de `client/lib/__tests__/test_25_session.test.ts` (planificado en @25; solo el caso de CA12)
- **Tamaño:** mediano, cerca del límite (≈9 archivos chicos, solo frontend, sin contratos fijos). Estimado: 1–2 sesiones. División opcional si el revisor la pide: este plan sin la entrada del encabezado (CA1–CA11, CA13) y un `@new` para CA12 (`Header.tsx`, `page.tsx`, ajuste de `test_25`).

### Dependencias (completar o escribir "ninguna")
ninguna (Vitest ya está; los tests usan un `fetch` doble, funciones puras y lectura de archivos como texto, sin DOM ni librerías de testing nuevas).

### Casos borde
- Muchas páginas en la wiki (cientos) → se listan todas en la tabla; sin paginación (la Beta usa la wiki demo).
- `totals` con una clave de más (por ejemplo `unknown`) → se ignora; si falta una de las cuatro, la sección queda `unavailable`.
- Celda con un arreglo que mezcla cadenas y otros tipos → solo se unen las cadenas.
- `latency_ms` como `NaN` o `Infinity` (no debería venir de JSON) → `""`.
- La sesión vence entre `/v1/me` y las rutas de Admin → una da 401 → `redirect_login`.
- Al Admin le quitan el rol con la sesión abierta → `/v1/me` puede seguir diciendo Admin un rato, pero el servidor responde 403 → `forbidden` (el servidor manda).
- Caddy del VPS no reenvía `/v1/*` (revisión 2026-12-08, sección @25) → todas las peticiones fallan → `unavailable` (P6).
- Doble montaje de `useEffect` en desarrollo (React estricto) → dos cargas idénticas; no cambia el resultado (solo lectura).

### Fuera de alcance de este ticket
- Vista de `audit_events` y gestión de usuarios por UI: no hay rutas en @24 (P8). El alta sigue siendo por CLI (@26).
- Selector de `limit`, "ver más", filtros por fecha o usuario, orden, búsqueda, gráficos, autorrefresco y exportación (cercanos a dashboard: fuera de la etapa).
- Traducir los códigos `coverage`, `error` y `reason` a textos (P3).
- Los enlaces fijos del encabezado (`Features`, `Pricing`, `About`, `Contact`): siguen en P2 de @25.
- Cambios en el servidor, en `next.config.ts` (el rewrite `/v1/:path*` es de @25) o en Caddy (P6).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @28`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde (prettier y `tsc`).
- [ ] Tests escritos con `/test-writer @28` (al menos uno por CA, etiquetados `@28 CAx`) — `make test` en verde.
- [ ] `/eval-runner @28`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @28` sin hallazgos bloqueantes.
- [ ] Prueba manual (persona) con `make api-dev` + `make web-dev`, un Admin y un User creados con `make create-user` (@26): el Admin ve el enlace y las tres secciones; el User no ve el enlace y en `/admin` ve `admin_forbidden`; las herramientas del navegador muestran que como User no hay peticiones a `/v1/admin/*` desde la vista.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@28]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `client/lib/admin.ts` | módulo (`// @28`), `ADMIN_PATHS` | CA1, CA3 | planificado |
| código | `client/lib/admin.ts` | `headerAdminLink()` | CA2, CA12 | planificado |
| código | `client/lib/admin.ts` | `fetchTraces()`, `fetchCoverage()`, `fetchWikiStatus()` | CA3, CA4 | planificado |
| código | `client/lib/admin.ts` | `toCell()`, `TRACE_COLUMNS` (validación de trazas) | CA5 | planificado |
| código | `client/lib/admin.ts` | `GAP_COLUMNS` (validación de cobertura y vacíos) | CA6 | planificado |
| código | `client/lib/admin.ts` | `WIKI_PAGE_COLUMNS`, `SKIPPED_COLUMNS` (validación de estado de la wiki) | CA7 | planificado |
| código | `client/lib/admin.ts` | `loadAdminScreen()`, `AdminScreenModel` | CA8, CA9 | planificado |
| código | `client/lib/adminTexts.ts` | `ADMIN_TEXT_KEYS`, `loadAdminTexts()` | CA10 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `header_admin_link` (`# @28 CA10 CA12`) | CA10, CA12 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `admin_title`, `admin_forbidden`, `admin_unavailable`, `admin_empty_list`, `admin_invalid_lines` (`# @28 CA10 CA11`) | CA10, CA11 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `admin_traces_heading`, `admin_coverage_heading`, `admin_totals_heading`, `admin_gaps_heading`, `admin_wiki_heading`, `admin_skipped_heading`, `admin_index_present`, `admin_index_missing`, `admin_page_count` (`# @28 CA10 CA11`) | CA10, CA11 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `admin_col_time`, `admin_col_access_id`, `admin_col_question`, `admin_col_coverage`, `admin_col_pages`, `admin_col_missing`, `admin_col_missing_count`, `admin_col_provider`, `admin_col_latency`, `admin_col_error`, `admin_col_page_id`, `admin_col_path`, `admin_col_reason` (`# @28 CA10 CA11`) | CA10, CA11 | planificado |
| código | `client/app/admin/page.tsx` | página de servidor (lee YAML, `loadAdminTexts`) | CA11, CA12 | planificado |
| código | `client/app/AdminScreen.tsx` | `AdminScreen` (carga única, redirección, tablas de texto) | CA11 | planificado |
| código | `client/app/Header.tsx` | prop `adminLinkText`, enlace vía `headerAdminLink()` | CA12 | planificado |
| código | `client/app/page.tsx` | pasa `adminLinkText` a `Header` | CA12 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA1 admin.ts is pure and only calls the three admin paths` | CA1 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA2 headerAdminLink only for admin role` | CA2 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA3 admin request shape` | CA3 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA4 admin status mapping` | CA4 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA5 traces projection drops extra keys` | CA5 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA6 coverage totals and gaps projection` | CA6 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA7 wiki status projection without titles` | CA7 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA8 loadAdminScreen gate and call count` | CA8 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA9 server 401/403 wins over /v1/me` | CA9 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA10 loadAdminTexts keys and tags` | CA10 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA11 admin page and screen text constraints` | CA11 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA12 Header admin entry only via headerAdminLink` | CA12 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | reemplazo del caso "Header sin entrada de Admin" (planificado en @25 CA10) | CA12 | planificado |
| test | `client/lib/__tests__/test_28_admin_view.test.ts` | `@28 CA13 previous suites kept` (conteo vía `make test`) | CA13 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: textos de las 28 claves nuevas (`header_admin_link`, `admin_*`); los redacta el dueño de la KB. Sin ellos falla el test de CA10 con el archivo real.]
- [PREGUNTA P2: ¿se muestra la columna `access_id` en trazas y vacíos? El plan la muestra (es un id opaco permitido por el contrato de logs) y no muestra `gap_id` ni `id`.]
- [PREGUNTA P3: ¿los códigos `coverage` (`full|partial|none`), `error` y `reason` de las omitidas (`symlink`, `not_utf8`, `no_frontmatter`, `invalid_frontmatter`, `invalid_id`, `missing_title`, `duplicate_id`, de `server/wiki_tools.py`) se muestran como código (plan) o con un texto por código en `es-CL.yaml`?]
- [PREGUNTA P4: @25 CA10 dice que `Header.tsx` "no muestra ninguna entrada de Admin" y su test lo fija. Este plan reemplaza esa aserción (CA12) sin editar @25. ¿Se acepta así o se actualiza antes el texto de @25?]
- [PREGUNTA P5: la revisión de 2026-12-08 marca como bloqueante de @25 de dónde saca `Header` la sesión (es hermano de `ChatScreen`). @28 supone que `Header` recibe el `MeResult` como dice @25 §2; si @25 cambia ese diseño, CA12 se ajusta.]
- [PREGUNTA P6: Caddy en el VPS solo reenvía `/chat/stream`; sin reenviar `/v1/*`, la vista de Admin (y el login de @25) no funciona en el despliegue. ¿Spec aparte?]
- [PREGUNTA P7: el client no envía `limit` y muestra las 50 filas por defecto de @24. ¿Basta, o se quiere un "ver más" (se acerca a paginación)?]
- [PREGUNTA P8: el diseño §3 lista "ver eventos de auditoría" para el Admin, pero @24 no tiene ruta para eso (P4 de @24). Tampoco hay gestión de usuarios por API. ¿Se planifican aparte o se posponen?]
- [PREGUNTA P9: la fila de `totals` (cuatro números que ya calcula el servidor) ¿se acepta como pantalla de gestión mínima o se considera dashboard y se saca?]
- [PREGUNTA P10: la vista muestra rutas de páginas (`pages`, `path`) al Admin. La revisión de @24 pide declararlo como excepción acotada a la memoria "errores sin rutas crudas". ¿Se confirma la excepción para la vista de Admin?]
