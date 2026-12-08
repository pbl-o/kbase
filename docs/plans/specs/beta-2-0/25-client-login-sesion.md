# Plan: @25 · Client: página de login, estado de sesión y salida
<!-- Archivo: docs/plans/specs/beta-2-0/25-client-login-sesion.md · Plantilla v1.3 -->
Spec: @25 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- Desde @23 el chat exige sesión y la página recibe 401 (`R-chat-401`). Esta spec agrega en `client/` la página de login, el estado de sesión vía `GET /v1/me`, la salida y el manejo del 401 del chat. Diseño: `docs/reports/2026-12-07-plan-sesiones-roles.md` §5.5 (rewrite del mismo origen) y §9.
- **División:** el pedido incluye además la **vista de Admin** (trazas, vacíos, estado de la wiki) y la regla "sin entradas de admin para User". Se propone separarla en `@new` sugerido (**@28 · Client: vista de Admin**, depende de @24 y @25) porque consume tres rutas nuevas con tablas propias y su propio set de textos; junta con esto pasaría de 2 sesiones. Este plan es la primera parte: no muestra ninguna entrada de Admin a nadie (tampoco al Admin), así que no hay riesgo de mostrarla a un User.
- Regla 10: la UI solo muestra u oculta; la protección real está en el servidor (@23, @24).
- Depende de: @23 (rutas `/v1/auth/*`, `/v1/me`, 401 en `/chat/stream`, clave `auth_invalid_credentials`) · Toca contratos fijos: ninguno (el SSE no cambia; el client solo agrega el caso 401).
- Tests existentes que fijan lo que esta spec cambia: `client/__tests__/test_15_next_config.test.ts` (lista exacta de rewrites, "solo `/chat/stream`") y las restricciones de `client/lib/chat.ts` de `test_13_ca14` (sin imports, sin `href`, sin `document.cookie`…), que se mantienen.

## 1. Historia de usuario (Funcional)
- **Como** persona con cuenta (Admin o User)
- **Quiero** entrar con mi email y contraseña antes de usar el chat, y poder salir
- **Para** usar el asistente con mi sesión, y que si mi sesión vence me lleve de vuelta a entrar en vez de mostrar un error confuso

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `client/next.config.ts`, cuando se evalúan sus `rewrites()` con `KB_API_URL` ausente, vacío o `http://api:9000`, entonces devuelven exactamente `[{source: "/chat/stream", destination: "<base>/chat/stream"}, {source: "/v1/:path*", destination: "<base>/v1/:path*"}]`; `compress` sigue `false`; y `test_15_next_config.test.ts` se ajusta a esa lista (su caso "only /chat/stream is rewritten" pasa a "only /chat/stream and /v1/* are rewritten").
- [ ] CA2 · Dado `client/lib/session.ts`, cuando se lee como texto, entonces no tiene `import`/`require`, no contiene `document.cookie`, `localStorage`, `sessionStorage`, `console.`, `href` ni textos en español, y lleva `// @25`; y recibe `fetchImpl` por parámetro.
- [ ] CA3 · Dado `fetchMe(fetchImpl)`, cuando la respuesta de `GET /v1/me` es 200 con `{"access_id": str, "roles": [str]}`, entonces devuelve `{kind: "ok", me: {accessId, roles}}`; con 401 devuelve `{kind: "anonymous"}`; con 503, cuerpo inválido o error de red devuelve `{kind: "unavailable"}`; y nunca rechaza la promesa. La petición es `GET /v1/me` con `credentials: "same-origin"` y sin cuerpo.
- [ ] CA4 · Dado `login(fetchImpl, email, password)`, cuando el servidor responde 200, entonces devuelve `{kind: "ok"}`; con 401 `invalid_credentials` y `message` string devuelve `{kind: "invalid", message}`; con 422 `{kind: "invalid_input"}`; con 403 `csrf_rejected`, 503 u otro caso devuelve `{kind: "unavailable"}`; la petición es `POST /v1/auth/login` con `content-type: application/json`, cuerpo exactamente `{"email", "password"}` y `credentials: "same-origin"`; y el resultado nunca contiene la contraseña.
- [ ] CA5 · Dado `checkLoginInput(email, password)`, cuando alguno está vacío (tras `trim` en el email), entonces devuelve `"empty"`; cuando el email supera 254 o la contraseña 1024 caracteres, `"too_long"`; si no, `"ok"`; y la pantalla no llama a `login` salvo con `"ok"`.
- [ ] CA6 · Dado `logout(fetchImpl)`, cuando se llama, entonces hace `POST /v1/auth/logout` con `credentials: "same-origin"` y devuelve `{kind: "ok"}` con 204 y `{kind: "unavailable"}` en cualquier otro caso, sin rechazar.
- [ ] CA7 · Dado `gateDecision(result)` (puro), cuando `result.kind` es `ok`, `anonymous` o `unavailable`, entonces devuelve `"render"`, `"redirect_login"` y `"unavailable"`, respectivamente; y la página `/` (vía `SessionGate`) llama a `fetchMe` una vez al montar y actúa según esa decisión (redirige a `/login` o muestra el texto `session_unavailable`).
- [ ] CA8 · Dado `client/lib/chat.ts`, cuando `/chat/stream` responde 401 con `{"error": "session_required"}`, entonces `streamChat` devuelve `{kind: "session_required"}` (nuevo en `StreamOutcome`); 403 `csrf_rejected` sigue dando `{kind: "failed"}`; los demás resultados de hoy no cambian; y `ChatScreen` ante `session_required` redirige a `/login`.
- [ ] CA9 · Dado `client/lib/authTexts.ts`, cuando `loadAuthTexts(yaml)` recibe `server/messages/es-CL.yaml`, entonces devuelve las claves `login_title`, `login_email_label`, `login_password_label`, `login_submit_button`, `login_empty_fields`, `login_too_long`, `login_unavailable`, `session_unavailable`, `header_login_link`, `header_logout_button` y `auth_invalid_credentials` (esta última de @23, reutilizada), y lanza `MessagesFormatError(null)` si falta alguna o está en blanco; en el YAML cada clave nueva lleva `# @25 CAx`.
- [ ] CA10 · Dado `headerView(result)` (puro), cuando la sesión es `ok`, entonces devuelve `{loginLink: false, logoutButton: true}`; con `anonymous` o `unavailable`, `{loginLink: true, logoutButton: false}`; y `client/app/Header.tsx` usa esos valores con los textos de `header_login_link` y `header_logout_button`, ya no contiene `href="/signup"` ni los textos fijos `Log in`, `Iniciar Sesión` o `Get Started`, y no muestra ninguna entrada de Admin.
- [ ] CA11 · Dada la página `client/app/login/page.tsx`, cuando se lee como texto, entonces lee `server/messages/es-CL.yaml` igual que `client/app/page.tsx` (ruta `..`, `server`, `messages`, `es-CL.yaml`) y pasa los textos a `LoginScreen`; `LoginScreen` tiene campos `type="email"` y `type="password"` con `autocomplete="username"` y `autocomplete="current-password"`, y ningún texto literal en español fuera de los que llegan por props.
- [ ] CA12 · Dado `make test`, cuando corre Vitest, entonces pasan los tests nuevos de @25 y los de @13, @15 (ajustado) y @17 sin cambios en sus aserciones salvo lo descrito en CA1 y CA8; y pytest no cambia su total.

### Qué NO debe ocurrir ni revelarse
- [ ] Que el client guarde el token, la contraseña o los roles en `localStorage`, `sessionStorage`, cookies propias o la URL.
- [ ] Que el client decida permisos: los roles de `/v1/me` solo muestran u ocultan.
- [ ] Que el mensaje de login distinga si el email existe (se usa solo `auth_invalid_credentials`).
- [ ] Entradas, enlaces o textos de Admin en esta spec (van en @28), o un enlace de registro (`/signup`).
- [ ] Textos al usuario escritos en el código en vez de `server/messages/es-CL.yaml`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Abrir `/` sin sesión | `fetchMe` → `anonymous` → redirige a `/login` |
| Login correcto | `{kind:"ok"}` → navega a `/` y se ve el chat |
| Login con contraseña incorrecta | se muestra el `message` del servidor (texto de `auth_invalid_credentials`) |
| Email vacío | se muestra `login_empty_fields`; no hay petición |
| Sesión vence a mitad de uso y se envía una pregunta | `/chat/stream` → 401 → `session_required` → `/login` |
| Caso "sin cobertura" con sesión válida | igual que hoy: el chat muestra el texto de `no_answer` que llega por `token`; nada cambia en el client |
| Clic en salir | `POST /v1/auth/logout` → navega a `/login` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```ts
// client/lib/session.ts  (@25) — puro, sin imports
export type Me = { accessId: string; roles: string[] };
export type MeResult = { kind: "ok"; me: Me } | { kind: "anonymous" } | { kind: "unavailable" };
export type LoginResult =
  | { kind: "ok" } | { kind: "invalid"; message: string } | { kind: "invalid_input" } | { kind: "unavailable" };
export function fetchMe(fetchImpl: typeof fetch): Promise<MeResult>;
export function login(fetchImpl: typeof fetch, email: string, password: string): Promise<LoginResult>;
export function logout(fetchImpl: typeof fetch): Promise<{ kind: "ok" } | { kind: "unavailable" }>;
export function checkLoginInput(email: string, password: string): "ok" | "empty" | "too_long";
export function gateDecision(result: MeResult): "render" | "redirect_login" | "unavailable";
export function headerView(result: MeResult): { loginLink: boolean; logoutButton: boolean };
export const MAX_EMAIL_CHARS = 254; export const MAX_PASSWORD_CHARS = 1024;

// client/lib/chat.ts  (@25 CA8)
export type StreamOutcome = /* los de hoy */ | { kind: "session_required" };

// client/lib/authTexts.ts  (@25 CA9)
export const AUTH_TEXT_KEYS: { readonly [prop: string]: string };
export function loadAuthTexts(text: string): AuthTexts;   // usa parseMessagesYaml de uiTexts.ts
```
```ts
// client/next.config.ts  (@25 CA1)
return [
  { source: "/chat/stream", destination: `${base}/chat/stream` },
  { source: "/v1/:path*", destination: `${base}/v1/:path*` },
];
```
- Componentes: `client/app/login/page.tsx` (servidor: lee el YAML), `client/app/LoginScreen.tsx` (cliente), `client/app/SessionGate.tsx` (cliente: envuelve `ChatScreen`), `client/app/Header.tsx` (recibe textos y el resultado de sesión). La navegación usa `window.location.assign` (recarga completa, sin estado en memoria).

### Archivos a crear / modificar
- `client/next.config.ts` · `client/__tests__/test_15_next_config.test.ts` (ajuste)
- `client/lib/session.ts`, `client/lib/authTexts.ts` (nuevos) · `client/lib/chat.ts` (`session_required`)
- `client/app/login/page.tsx`, `client/app/LoginScreen.tsx`, `client/app/SessionGate.tsx` (nuevos) · `client/app/page.tsx`, `client/app/ChatScreen.tsx`, `client/app/Header.tsx`
- `server/messages/es-CL.yaml` (10 claves nuevas)
- `client/lib/__tests__/test_25_session.test.ts` (nuevo)
- `docs/RISKS.md` (`R-chat-401` → cerrado)
- **Tamaño:** solo frontend, pero cerca del máximo (≈13 archivos chicos); ya se separó la vista de Admin (@28). Estimado: 1–2 sesiones.

### Dependencias (completar o escribir "ninguna")
ninguna (Vitest ya está; los tests usan `fetch` doble y funciones puras, sin DOM ni librerías de testing nuevas).

### Casos borde
- `/v1/me` tarda o falla por red → `unavailable` → se muestra `session_unavailable`, sin redirigir en bucle.
- Ya con sesión, abrir `/login` → la página igual funciona; un login nuevo rota la sesión (@23 CA6).
- Login correcto pero `/v1/me` luego da 401 (cookie bloqueada por el navegador) → vuelve a `/login`; se documenta como síntoma de cookie `Secure` sin HTTPS fuera de `localhost`.
- Doble clic en "entrar" → el botón se deshabilita mientras hay una petición en curso.
- Navegadores que no envían `Origin` en POST del mismo origen (antiguos) → el servidor responde 403 → `unavailable`.

### Fuera de alcance de este ticket
- Vista de Admin y su entrada en el encabezado (@28 sugerido); límite de intentos (@27 sugerido).
- Los enlaces de navegación fijos del encabezado (`Features`, `Pricing`, `About`, `Contact`): ver P2.
- Registro, recuperación de contraseña, "recordarme", historial de chat.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @25`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde (prettier y `tsc`).
- [ ] Tests escritos con `/test-writer @25` (al menos uno por CA, etiquetados `@25 CAx`) — `make test` en verde.
- [ ] `/eval-runner @25`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @25` sin hallazgos bloqueantes.
- [ ] Prueba manual con `make api-dev` + `make web-dev`: entrar, preguntar, salir; abrir `/` sin sesión redirige a `/login`; las herramientas del navegador muestran la cookie `kb_session` como `HttpOnly`.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@25]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `client/next.config.ts` | `rewrites()` con `/v1/:path*` | CA1 | planificado |
| código | `client/lib/session.ts` | módulo puro (`// @25`) | CA2 | planificado |
| código | `client/lib/session.ts` | `fetchMe()` | CA3 | planificado |
| código | `client/lib/session.ts` | `login()` | CA4 | planificado |
| código | `client/lib/session.ts` | `checkLoginInput()` | CA5 | planificado |
| código | `client/lib/session.ts` | `logout()` | CA6 | planificado |
| código | `client/lib/session.ts`, `client/app/SessionGate.tsx`, `client/app/page.tsx` | `gateDecision()`, `SessionGate` | CA7 | planificado |
| código | `client/lib/chat.ts`, `client/app/ChatScreen.tsx` | `StreamOutcome.session_required`, redirección | CA8 | planificado |
| código | `client/lib/authTexts.ts` | `AUTH_TEXT_KEYS`, `loadAuthTexts()` | CA9 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `login_title`, `login_email_label`, `login_password_label`, `login_submit_button`, `login_empty_fields`, `login_too_long`, `login_unavailable`, `session_unavailable`, `header_login_link`, `header_logout_button` (`# @25 CAx`) | CA9 | planificado |
| código | `client/lib/session.ts`, `client/app/Header.tsx` | `headerView()`, encabezado | CA10 | planificado |
| código | `client/app/login/page.tsx`, `client/app/LoginScreen.tsx` | página y formulario | CA11 | planificado |
| doc | `docs/RISKS.md` | `R-chat-401` cerrado | CA8 | planificado |
| test | `client/__tests__/test_15_next_config.test.ts` | ajuste de la lista de rewrites | CA1 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA1 rewrites include /v1` | CA1 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA2 session.ts is pure` | CA2 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA3 fetchMe outcomes` | CA3 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA4 login outcomes and request shape` | CA4 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA5 checkLoginInput` | CA5 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA6 logout outcomes` | CA6 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA7 gateDecision` | CA7 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA8 streamChat 401 session_required` | CA8 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA9 loadAuthTexts keys and tags` | CA9 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA10 headerView and Header without signup` | CA10 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA11 login page reads messages, input attributes` | CA11 | planificado |
| test | `client/lib/__tests__/test_25_session.test.ts` | `@25 CA12 previous suites kept` (conteo vía `make test`) | CA12 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: textos de las 10 claves nuevas (`login_title` … `header_logout_button`); los redacta el dueño de la KB.]
- [PREGUNTA P2: ¿se quitan los enlaces fijos `Features`, `Pricing`, `About`, `Contact` del encabezado (textos fuera de `es-CL.yaml` y rutas inexistentes) en esta spec o en otra?]
- [PREGUNTA P3: ¿qué hace la página de login si ya hay sesión válida: muestra el formulario igual (plan) o redirige a `/`?]
