# Plan: @13 · Página de chat (1/3): lógica de stream, estado y citas
<!-- Archivo: docs/plans/13-chat-page-stream-logic.md · Plantilla v1.3 -->
Spec: @13 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: @12 implementa `POST /chat/stream` y fija el JSON de cada evento SSE (`status`, `token`, `restart`, `sources`, `done`, `error`), pero `web/` sigue siendo la carcasa vacía de @02 (`<main />`). Falta que el navegador consuma ese stream, arme la respuesta (incluido `restart`), reemplace los marcadores `[[p:id]]` de @11 por chips con el título de la página y maneje los `422`/`503` de @12. Infraestructura del camino a la demo: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @01 (objetivo `test` del `Makefile`, @01 CA4, que CA14 conserva), @02 (base web, `make lint` con `prettier` y `tsc`, `include` de `web/tsconfig.json`), @11 (formato de marcador `[[p:id]]`), @12 (contrato HTTP y JSON exacto de cada evento SSE) · Toca contratos fijos: **ninguno se modifica**. Este plan **consume** el contrato SSE tal como lo fija @12 §2 y `coverage ∈ full|partial|none`.
- Alcance (regla de tamaño, D1 decidida): "Página de chat" se divide en 3 planes; solo se escribe este:
  - **@13 (este plan, parte 1)**: módulo TypeScript puro `web/lib/chat.ts` (validación de la pregunta, lectura del SSE, estado del chat, segmentos de cita) + tests con Vitest + `make test`. Sin interfaz y sin textos al usuario.
  - `@new` sugerido **"Pantalla de chat y textos"**: `web/app/page.tsx` + componente cliente que usa `web/lib/chat.ts`, carga de textos desde `messages/es-CL.yaml` (claves y valores nuevos, incluidos el aviso de respuesta incompleta de D3 y el texto de espera "Pensando…" de D7), chips visibles, retiro de `test_02_ca5_app_shell_is_empty` (@02, Casos borde).
  - `@new` sugerido **"Ruta /chat/stream de web a API (desarrollo y Caddy)"**: que `fetch("/chat/stream")` desde el navegador llegue a la API en el mismo origen vía Caddy (D4), sin buffer del SSE.
- Decisiones D1–D8: respondidas por la persona (sección 5). La aprobación del plan sigue siendo de una persona.

## 1. Historia de usuario (Funcional)
- **Como** tester de la Beta
- **Quiero** que la página de chat muestre la respuesta a medida que llega, con las páginas que la respaldan como etiquetas con su título, y que me avise si la pregunta está vacía, es demasiado larga o algo falló (sin perder lo que alcanzó a llegar)
- **Para** probar la base de conocimiento sin ver marcadores, códigos ni errores técnicos

(Este plan entrega la lógica que hace posible esa experiencia; la pantalla llega en el plan `@new` "Pantalla de chat y textos".)

### Convenciones para los criterios
- Todo vive en `web/lib/chat.ts`; los tests están en `web/lib/__tests__/test_13_chat.test.ts` (Vitest, D2; ubicación `web/**/__tests__/` que fija `.claude/agents/test-writer.md`) y en `tests/test_13_chat_tooling.py` (pytest, solo lee archivos). En Vitest: `describe("@13 CAx …")` con `it("test_13_caX_…")`.
- Eventos (misma notación que @12): `status(retrieving)` = `{name: "status", data: {stage: "retrieving"}}`; `token("x")` = `{name: "token", data: {text: "x"}}`; `restart` = `{name: "restart", data: {}}`; `sources([...])` = `{name: "sources", data: {pages: [...]}}`; `done(c)` = `{name: "done", data: {coverage: c}}`; `error("m")` = `{name: "error", data: {message: "m"}}`.
- `sse(e)` = el texto que produce `format_sse` de @12 CA2: `` `event: ${e.name}\ndata: ${JSON.stringify(e.data)}\n\n` `` (JSON compacto, UTF-8 sin escapar), codificado con `TextEncoder`. `sseRaw(name, dataJson)` = lo mismo con el JSON de `data` escrito a mano (para claves extra o datos inválidos).
- Páginas sintéticas: `ALFA = {id: "alfa", title: "Alfa"}`, `BETA = {id: "beta", title: "Beta"}`, `S = [ALFA, BETA]`.
- Secuencias de @12: `SEQ_FULL = [status(retrieving), status(answering), token("Uno [[p:alfa]]."), sources([ALFA]), done("full")]`; `SEQ_PARTIAL = [status(retrieving), status(answering), token("Uno [[p:alfa]]."), token("\n\nPARCIAL"), sources([ALFA]), done("partial")]`; `SEQ_NONE = [status(retrieving), token("SIN"), sources([]), done("none")]`; `SEQ_VIOLATION = [status(retrieving), status(answering), token("Uno [[p:gamma]]."), restart, token("SIN"), sources([]), done("full")]`.
- Dobles de red (entorno `node` de Vitest, Node 24; ningún test usa la red):
  - `body(chunks, {hang})` = `ReadableStream` cuyo `start` encola los trozos dados; si `hang` es falso cierra el stream, si es verdadero no cierra ni define `pull` (lectura pendiente para siempre). Su callback `cancel` registra la llamada (`cancelled === true`). Toda comprobación `cancelled === true` usa `hang: true`: en un stream ya cerrado, `reader.cancel()` no invoca el callback `cancel` de la fuente y la comprobación no sería confiable.
  - `fakeFetch(status, headers, body)` registra `(url, init)` y devuelve `new Response(body, {status, headers})`. **Ignora `init.signal`** salvo que se indique lo contrario.
  - `fakeFetchReject(err)` rechaza con `err`; `fakeFetchPending()` devuelve una promesa que nunca se resuelve e ignora `init.signal`; `fakeFetchHonorsSignal()` devuelve una promesa que rechaza con `new DOMException("aborted", "AbortError")` cuando `init.signal` dispara `abort`.
  - Los tests de cancelación dependen del tiempo límite por defecto de Vitest: si `streamChat` no resolviera, el test falla por tiempo; no queda colgado.

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Validación de la pregunta. Dado `checkQuestion(raw)`, cuando se llama con:
  - `""`, `"   "`, `"\n\t "` → `"empty"`; `" ".repeat(1001)` → `"empty"` (vacía se revisa antes que el largo, igual que @12 CA1);
  - `"a".repeat(1000)`, `"ñ".repeat(1000)`, `"😀".repeat(1000)` → `"ok"` (se cuentan puntos de código, como `len()` de Python, no unidades UTF-16);
  - `"a".repeat(1001)`, `"😀".repeat(1001)` → `"too_long"`;

  y `MAX_QUESTION_CHARS === 1000`. `checkQuestion` no recorta ni modifica el texto que luego se envía.
- [ ] CA2 · Lectura del SSE. Dado `p = createSseParser()`:
  - (a–c) con `bytes` = concatenación de `sse(e)` para `e` en `SEQ_FULL` con `"Uno [[p:alfa]]."` reemplazado por `"Año [[p:alfa]]."`, cuando se entregan los bytes (a) en un solo `push`, (b) de a un byte por `push`, (c) en dos `push` cortados en medio de los 2 bytes de `ñ`, entonces la concatenación de lo que devuelven todos los `push` más `p.end()` es, en los tres casos, igual (deep-equal) a esa secuencia de eventos, y `p.end()` devuelve `[]`;
  - (d) claves extra dentro de `data` se descartan; el evento devuelto solo tiene las claves de la tabla de §2. Con un solo `push` de cada bloque:

    | Bloque entregado | Evento devuelto (deep-equal) |
    | --- | --- |
    | `sseRaw("restart", '{"x":1}')` | `{name: "restart", data: {}}` |
    | `sseRaw("token", '{"text":"a","y":2}')` | `{name: "token", data: {text: "a"}}` |
    | `sseRaw("sources", '{"pages":[{"id":"alfa","title":"Alfa","path":"x"}],"z":0}')` | `{name: "sources", data: {pages: [{id: "alfa", title: "Alfa"}]}}` |
    | `sseRaw("done", '{"coverage":"none","k":"v"}')` | `{name: "done", data: {coverage: "none"}}` |
- [ ] CA3 · SSE inválido. Dado `createSseParser()`, cuando se entrega cualquiera de estos bloques completos, entonces `push` lanza `SseProtocolError`:
  - nombre de evento fuera de `SSE_EVENTS` (`event: otro`); bloque sin línea `event: ` o sin línea `data: `; una línea que no empieza con `event: ` ni `data: `;
  - `data` que no es JSON válido o no es un objeto;
  - `data` con forma incorrecta: `status` con `stage` fuera de `STAGES`; `token` con `text` no `string`; `sources` con `pages` no arreglo o con un elemento sin `id`/`title` `string`; `done` con `coverage` fuera de `full|partial|none`; `error` con `message` no `string`;

  y además `p.end()` lanza `SseProtocolError` si queda un bloque incompleto en el buffer (stream cortado a mitad de evento).
- [ ] CA4 · Estado con cobertura completa. Dado `s0 = chatReducer(initialChatState, {type: "submit", question: "q"})`, cuando se aplican en orden los eventos de `SEQ_FULL` como `{type: "event", event}`, entonces:
  - `initialChatState` es `{phase: "idle", question: "", answer: "", sources: [], coverage: null, errorMessage: null}`;
  - `s0.phase === "waiting"` y `s0.question === "q"`; tras `status(retrieving)` la fase es `"retrieving"`; tras `status(answering)` es `"answering"`;
  - el estado final es exactamente `{phase: "done", question: "q", answer: "Uno [[p:alfa]].", sources: [ALFA], coverage: "full", errorMessage: null}`.
- [ ] CA5 · Cobertura parcial y sin cobertura. Igual que CA4:
  - con `SEQ_PARTIAL` el estado final es `{phase: "done", question: "q", answer: "Uno [[p:alfa]].\n\nPARCIAL", sources: [ALFA], coverage: "partial", errorMessage: null}`;
  - con `SEQ_NONE` la fase sigue en `"retrieving"` después de `token("SIN")` (un `token` no cambia la fase) y el estado final es `{phase: "done", question: "q", answer: "SIN", sources: [], coverage: "none", errorMessage: null}`.
- [ ] CA6 · Reinicio. Con `SEQ_VIOLATION` el estado final es `{phase: "done", question: "q", answer: "SIN", sources: [], coverage: "full", errorMessage: null}`. Variante: `token("A"), restart, token("B")` deja `answer === "B"`.
- [ ] CA7 · Error con texto parcial conservado (D3). Dado `s0` de CA4:
  - (a) cuando se aplican `status(retrieving)`, `status(answering)`, `token("Uno [[p:al")`, `error("FALLO")`, entonces el estado final es exactamente `{phase: "error", question: "q", answer: "Uno [[p:al", sources: [], coverage: null, errorMessage: "FALLO"}`, `isAnswerIncomplete(estado) === true` y `segmentAnswer(estado.answer, estado.sources, false)` es `[T("Uno ")]` (el marcador a medio llegar no se muestra);
  - (b) cuando se aplican `status(retrieving)`, `token("Uno [[p:alfa]].")`, `sources([ALFA])`, `error("FALLO")`, entonces el estado final es `{phase: "error", question: "q", answer: "Uno [[p:alfa]].", sources: [ALFA], coverage: null, errorMessage: "FALLO"}` (se conservan `answer` y `sources` tal como estaban) y `segmentAnswer(estado.answer, estado.sources, false)` es `[T("Uno "), C(ALFA), T(".")]` (fila 4 de CA13: un marcador completo cuya página está en `sources` se muestra como chip aunque la respuesta haya quedado incompleta);
  - (c) cuando se aplica `{type: "fail", message: "X"}` desde `"answering"` con `answer === "Uno"`, entonces el estado es `{phase: "error", question: "q", answer: "Uno", sources: [], coverage: null, errorMessage: "X"}` e `isAnswerIncomplete === true`; desde `"waiting"` o `"retrieving"` sin texto, `answer === ""` e `isAnswerIncomplete === false`;
  - (d) `isAnswerIncomplete` es `false` para `initialChatState` y para todos los estados finales de CA4–CA6 (incluye `SEQ_NONE`).

  `isAnswerIncomplete(s)` es `true` si y solo si `s.phase === "error"` y `s.answer !== ""`. El texto del aviso de "respuesta incompleta" no está en este plan (lo define el plan de pantalla en `messages/es-CL.yaml`).
- [ ] CA8 · Acciones ignoradas y pureza. Dado el reductor:
  - `submit` con fase `"waiting"`, `"retrieving"` o `"answering"` devuelve un estado deep-equal al de entrada (una pregunta a la vez, D6);
  - cualquier `event` o `fail` con fase `"idle"`, `"done"` o `"error"` devuelve un estado deep-equal al de entrada (p. ej., un `token` después de `done` o de `error` no cambia `answer`);
  - `submit` desde `"done"` o `"error"` deja `{phase: "waiting", question: <nueva>, answer: "", sources: [], coverage: null, errorMessage: null}` (no se conserva la respuesta anterior, tampoco el texto parcial de un error: sin historial, D6);
  - el reductor no muta su entrada: aplicado sobre un estado congelado en profundidad (`Object.freeze` recursivo) no lanza y devuelve los valores esperados de CA4–CA7.
- [ ] CA9 · Petición y stream exitoso. Dado `fakeFetch(200, {"Content-Type": "text/event-stream; charset=utf-8"}, body(<sse(e) de SEQ_FULL repartido en 3 trozos arbitrarios>))` y un `AbortController` sin abortar, cuando se llama `streamChat("  hola  ", onEvent, {fetchImpl, signal})`, entonces:
  - `fetchImpl` se llamó 1 vez con `url === CHAT_STREAM_PATH === "/chat/stream"`, `method: "POST"`, cabeceras `Content-Type: application/json` y `Accept: text/event-stream`, `body === JSON.stringify({question: "  hola  "})` (sin recortar) y el mismo `signal`;
  - `onEvent` recibió exactamente los eventos de `SEQ_FULL`, en orden;
  - la promesa se resuelve con `{kind: "completed"}`.

  Variante (bytes después del evento final). El cuerpo usa siempre `hang: true` (el stream no se cierra; ver "Dobles de red"), con el mismo `fakeFetch(200, SSE, …)`. Casos:
  - (v1) `body([<sse de SEQ_FULL> + sse(token("EXTRA"))], {hang: true})`: `EXTRA` llega en el **mismo** trozo que `done`;
  - (v2) `body([<sse de SEQ_FULL>, sse(token("EXTRA"))], {hang: true})`: `EXTRA` llega en un trozo **posterior**;
  - (v3) `body([sse(status(retrieving)) + sse(error("FALLO")) + sse(token("EXTRA"))], {hang: true})`.

  En los tres, `onEvent` recibió exactamente los eventos hasta `done` (v1, v2: `SEQ_FULL`) o hasta `error` (v3: `[status(retrieving), error("FALLO")]`), nunca `token("EXTRA")`; el lector se cancela (`cancelled === true`); y la promesa resuelve `{kind: "completed"}` aunque el cuerpo siga abierto.
- [ ] CA10 · Respuestas no exitosas. Dado `fakeFetch` que devuelve cada caso de la tabla, cuando se llama `streamChat("q", onEvent, {fetchImpl})`, entonces resuelve con el resultado de la tabla y `onEvent` no se llama:

  | Respuesta | Resultado |
  | --- | --- |
  | `422 {"error": "question_too_long", "message": "LARGO"}` | `{kind: "too_long", message: "LARGO"}` |
  | `422 {"error": "invalid_question"}` | `{kind: "invalid"}` |
  | `503 {"error": "chat_unavailable"}` | `{kind: "unavailable"}` |
  | `422 {"error": "question_too_long"}` (sin `message` `string`) · `422` con cuerpo no JSON · `500` · `404` | `{kind: "failed"}` |
  | `200` con `Content-Type: application/json` y cuerpo `body([<bytes de "{}">], {hang: true})` | `{kind: "failed"}` y el cuerpo se cancela sin leerlo (`cancelled === true`); la promesa resuelve aunque el cuerpo quede pendiente |
- [ ] CA11 · Fallas durante la conexión. Dado `streamChat("q", onEvent, {fetchImpl})`, cuando:
  - (a) `fetchImpl = fakeFetchReject(new TypeError("SECRETO-RED"))`;
  - (b) el cuerpo `200` trae `sse` de `status(retrieving)` y `token("Uno")` y luego termina sin `done` ni `error`;
  - (c) el cuerpo `200` trae `sse(status(retrieving))` y luego `event: otro\ndata: {}\n\n`;
  - (d) el lector del cuerpo falla con un error tras el primer trozo (el `ReadableStream` llama `controller.error(...)`);
  - (e) el cuerpo `200` es `body(<sse de SEQ_FULL>, {hang: true})` y `onEvent` lanza un error al recibir el primer evento;

  entonces la promesa se resuelve (nunca se rechaza) con exactamente `{kind: "failed"}`, sin campos extra (ni código HTTP ni texto de la excepción); en (b)–(d) `onEvent` recibió los eventos válidos anteriores a la falla, en orden; en (c) y (e) el lector se cancela (`cancelled === true`; en (c) el cuerpo usa `hang: true`) y en (e) `onEvent` se llamó exactamente 1 vez.
- [ ] CA12 · Cancelación. Dado un `AbortController` `ac` y `options = {fetchImpl, signal: ac.signal}`:
  - (a) con `ac.abort()` antes de llamar, `streamChat` resuelve `{kind: "aborted"}`, `fetchImpl` no se llama y `onEvent` no se llama;
  - (b) con `fakeFetch(200, SSE, body([sse(status(retrieving))], {hang: true}))` (el doble ignora `init.signal`), el test espera a que `onEvent` reciba el primer evento y entonces llama `ac.abort()`: `streamChat` resuelve `{kind: "aborted"}`, el lector se cancela (`cancelled === true`) y `onEvent` se llamó exactamente 1 vez;
  - (c) con `fakeFetchPending()` (ignora la señal), si se llama `ac.abort()` después de llamar `streamChat`, resuelve `{kind: "aborted"}` y `onEvent` no se llama;
  - (d) con `fakeFetchHonorsSignal()`, si se llama `ac.abort()` después de llamar `streamChat`, resuelve `{kind: "aborted"}` (no `failed`).
- [ ] CA13 · Segmentos de cita (D5). Gramática del marcador, la misma de @11 §2 (`CITATION_OPEN = "[[p:"`, `CITATION_CLOSE = "]]"`; mal formado = `[[p:` sin `]]` posterior en el mismo párrafo, id vacío o id con espacios en blanco; comparación de ids exacta): un marcador **completo** es `[[p:<id>]]` con `<id>` no vacío y sin espacios en blanco. Reglas: un marcador completo cuyo `id` está en `sources` → chip, **sin importar `final`**; un marcador completo cuyo `id` no está en `sources` → oculto; un marcador a medio llegar al final de `answer` (prefijo de `[[p:<id>]]`) → oculto si `final` es falso y texto literal si es verdadero; un marcador mal formado que no está al final → texto literal. Dado `segmentAnswer(answer, sources, final)`, cuando se llama con cada fila, entonces devuelve exactamente la salida (`T(x)` = `{kind: "text", text: x}`, `C(p)` = `{kind: "cite", id: p.id, title: p.title}`; textos contiguos se unen y no hay textos vacíos):

  | `answer` | `sources` | `final` | Salida |
  | --- | --- | --- | --- |
  | `"Uno [[p:alfa]]."` | `S` | `true` | `[T("Uno "), C(ALFA), T(".")]` |
  | `"Dos [[p:beta]] [[p:alfa]].\n\nTres [[p:alfa]]."` | `S` | `true` | `[T("Dos "), C(BETA), T(" "), C(ALFA), T(".\n\nTres "), C(ALFA), T(".")]` |
  | `"Uno [[p:alfa]]."` | `[]` | `false` | `[T("Uno .")]` (marcador oculto mientras no llegan `sources`) |
  | `"Uno [[p:alfa]]."` | `[ALFA]` | `false` | `[T("Uno "), C(ALFA), T(".")]` (marcador completo con su página en `sources`: chip aunque no esté en `done`; es el caso de CA7 b) |
  | `"Uno [[p:gamma]]."` | `S` | `true` | `[T("Uno .")]` (id fuera de `sources`: oculto) |
  | `"Uno [[p:al"` · `"Uno [[p"` · `"Uno [["` · `"Uno ["` | `[]` | `false` | `[T("Uno ")]` (marcador a medio llegar: oculto) |
  | `"Uno [[p:al"` | `[]` | `true` | `[T("Uno [[p:al")]` |
  | `"Uno [[p:al fa]]."` · `"Uno [[p:]]."` | `S` | `true` | `[T(<answer tal cual>)]` (marcador mal formado: texto literal) |
  | `"A [x] b"` | `[]` | `false` | `[T("A [x] b")]` |
  | `"SIN"` | `[]` | `true` | `[T("SIN")]` |
  | `""` | `S` | `true` | `[]` |
- [ ] CA14 · Aislamiento y herramientas. Dado el repo, cuando `tests/test_13_chat_tooling.py` lee archivos como texto o JSON, entonces:
  - `web/lib/chat.ts` no contiene ninguna línea que empiece con `import ` ni `require(`, ni `"use client"`, `localStorage`, `sessionStorage`, `document.cookie`, `console.`, `wiki/`, `logs/`, `.env`, `href`, `Pensando`; y contiene `// @13`;
  - existe `web/lib/__tests__/test_13_chat.test.ts`, contiene `from "vitest"` y `@13 CA`; no existe ningún `web/vitest.config.*` ni `web/vite.config.*` (Vitest corre con su configuración por defecto, ver R1 cerrado);
  - la receta de `make test` contiene el texto exacto `cd web && pnpm exec vitest run` y sigue conteniendo los textos de @01 CA4 (`uv run pytest -q -c pyproject.toml --rootdir=. ../tests` y `sin tests todavía`);
  - `web/package.json` tiene `devDependencies.vitest === "4.1.12"` (versión exacta, D8; cumple la regla `_EXACT_VERSION` de @02 CA1) y sus `scripts` no cambian (@02 CA3 sigue en verde);
  - `web/tsconfig.json` no cambia: sigue cumpliendo @02 CA4 y su `include` contiene `"**/*.ts"`, que cubre `web/lib/__tests__/*.test.ts` (los tests los revisa `tsc --noEmit` de `make lint`).

  Y `test_02_ca1_…` de @02 acepta `vitest` en el conjunto de `devDependencies` (ajuste etiquetado `# @13 CA14`).

### Qué NO debe ocurrir ni revelarse
- [ ] `web/lib/chat.ts` no contiene textos para el usuario: los textos que muestra son los que llegan de la API (`token`, `error.message`, `message` del `422`) o, en el plan de pantalla, los de `messages/es-CL.yaml` (incluidos el aviso de respuesta incompleta y "Pensando…"). Los valores `"FALLO"`, `"LARGO"`, `"SIN"`, `"PARCIAL"`, `"EXTRA"` solo existen en los tests.
- [ ] Ningún resultado de `streamChat` lleva código HTTP, cuerpo crudo, texto de excepción ni rutas (CA10, CA11; memoria "errores sin rutas crudas"). Un chip nunca muestra el `id` ni una ruta: solo `title`; claves extra que mande la API (p. ej. `path`) se descartan (CA2 d). El chip no es enlace ni tiene acción (D5); el `id` va en el segmento solo para la clave de React.
- [ ] Un marcador `[[p:…]]` nunca se muestra como texto mientras la respuesta no está en `done`, tampoco en una respuesta incompleta por error (CA7 a, CA13).
- [ ] Sin historial ni sesiones: no se guarda la pregunta ni la respuesta en `localStorage`, `sessionStorage` ni cookies, y un `submit` nuevo borra la respuesta anterior, incluido el texto parcial de un error (CA8, CA14).
- [ ] El navegador no decide responder / "sin respuesta" ni valida citas: muestra lo que decide la API (`coverage.decide`, @10/@11). `segmentAnswer` solo oculta o dibuja marcadores.
- [ ] Única dependencia nueva: `vitest` (devDependency de `web/`). No se agregan parser de SSE, YAML, Testing Library ni jsdom.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Pregunta cubierta por "Alfa" (`SEQ_FULL`) | estado `done`/`full`, `answer = "Uno [[p:alfa]]."`, segmentos `[T("Uno "), C(Alfa), T(".")]` |
| Pregunta sin cobertura (`SEQ_NONE`) | estado `done`/`none`, `answer` = texto `no_answer` de `messages/es-CL.yaml` que llega como `token` (en el test, `"SIN"`), sin chips |
| Cobertura parcial (`SEQ_PARTIAL`) | estado `done`/`partial`, `answer` termina con el aviso `partial_notice` que llega como `token` |
| El modelo cita una página no leída (`SEQ_VIOLATION`) | `restart` borra el texto; queda el mensaje `no_answer`, sin chips |
| Pregunta de 1001 caracteres | `checkQuestion` → `"too_long"` (no se envía); si igual llega al servidor, `streamChat` → `{kind: "too_long", message}` |
| API sin servicio armado (hoy) | `streamChat` → `{kind: "unavailable"}` |
| Se corta el stream a mitad de respuesta | `{kind: "failed"}`; el estado pasa a `error` conservando el texto parcial (`isAnswerIncomplete === true`); el aviso lo define el plan de pantalla |
| El tester cierra la pestaña mientras llega la respuesta | `streamChat` → `{kind: "aborted"}`; el lector se cancela |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`web/lib/chat.ts` (nuevo; sin `import`):
```ts
// @13
export const MAX_QUESTION_CHARS = 1000;                       // @13 CA1 (igual que @12)
export const CHAT_STREAM_PATH = "/chat/stream";               // @13 CA9
export const SSE_EVENTS = ["status", "token", "restart", "sources", "done", "error"] as const;
export const STAGES = ["retrieving", "answering"] as const;
export const COVERAGES = ["full", "partial", "none"] as const;

export type Stage = (typeof STAGES)[number];
export type Coverage = (typeof COVERAGES)[number];
export type SourcePage = { id: string; title: string };
export type ChatEvent =
  | { name: "status"; data: { stage: Stage } }
  | { name: "token"; data: { text: string } }
  | { name: "restart"; data: Record<string, never> }
  | { name: "sources"; data: { pages: SourcePage[] } }
  | { name: "done"; data: { coverage: Coverage } }
  | { name: "error"; data: { message: string } };

export function checkQuestion(raw: string): "ok" | "empty" | "too_long";  // @13 CA1

export class SseProtocolError extends Error {                             // @13 CA3
  readonly events: ChatEvent[];  // eventos válidos previos al bloque malo en el mismo push (CA11 c)
}
export function createSseParser(): {                                       // @13 CA2 CA3
  push(chunk: Uint8Array): ChatEvent[];
  end(): ChatEvent[];
};

export type ChatPhase = "idle" | "waiting" | "retrieving" | "answering" | "done" | "error";
export type ChatState = {
  phase: ChatPhase; question: string; answer: string;
  sources: SourcePage[]; coverage: Coverage | null; errorMessage: string | null;
};
export type ChatAction =
  | { type: "submit"; question: string }
  | { type: "event"; event: ChatEvent }
  | { type: "fail"; message: string };
export const initialChatState: ChatState;                                  // @13 CA4
export function chatReducer(state: ChatState, action: ChatAction): ChatState; // @13 CA4–CA8
export function isAnswerIncomplete(state: ChatState): boolean;             // @13 CA7 (D3)

export type StreamOutcome =
  | { kind: "completed" }
  | { kind: "too_long"; message: string }
  | { kind: "invalid" }
  | { kind: "unavailable" }
  | { kind: "failed" }
  | { kind: "aborted" };
export function streamChat(                                                // @13 CA9–CA12
  question: string,
  onEvent: (event: ChatEvent) => void,
  options?: { fetchImpl?: typeof fetch; signal?: AbortSignal },
): Promise<StreamOutcome>;   // nunca rechaza

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "cite"; id: string; title: string };
export function segmentAnswer(answer: string, sources: SourcePage[], final: boolean): Segment[]; // @13 CA13
```

Contrato consumido (de @12 §2, sin cambios). El parser devuelve solo las claves de la columna "`data` aceptado" (claves extra descartadas, también dentro de cada página de `sources`):

| Evento | `data` aceptado | Efecto en `chatReducer` (solo en fase `waiting`/`retrieving`/`answering`) |
| --- | --- | --- |
| `status` | `{"stage": "retrieving" \| "answering"}` | `phase = stage` |
| `token` | `{"text": string}` | `answer += text` (fase sin cambio) |
| `restart` | `{}` | `answer = ""` |
| `sources` | `{"pages": [{"id": string, "title": string}, …]}` | `sources = pages` |
| `done` | `{"coverage": "full" \| "partial" \| "none"}` | `phase = "done"`, `coverage` |
| `error` | `{"message": string}` | `phase = "error"`, `errorMessage = message`, `coverage = null`; **`answer` y `sources` se conservan** (D3) |

Acción `fail` (falla del cliente que informa la pantalla): mismo efecto que `error` con `errorMessage = message`. `isAnswerIncomplete(s) = s.phase === "error" && s.answer !== ""`.

Lectura SSE: el parser decodifica con un `TextDecoder("utf-8")` interno en modo `stream`, separa bloques por `"\n\n"` y en cada bloque exige exactamente una línea `event: <nombre>` y una línea `data: <json>` (formato exacto de `format_sse` de @12; no se aceptan `\r\n`, comentarios `:` ni `id:`/`retry:`, que @12 no emite).

Segmentos de cita: `segmentAnswer` usa la gramática de marcador de @11 §2 (ver CA13). `final` solo decide qué hacer con un marcador a medio llegar al final de `answer`; no afecta a los marcadores completos.

`streamChat`, orden fijo:
1. Si `signal?.aborted` → `aborted`, sin llamar `fetchImpl`.
2. Si hay `signal`, registra `signal.addEventListener("abort", onAbort, {once: true})`. `onAbort` cancela el lector si ya existe (`reader.cancel()`, errores ignorados) y resuelve una promesa interna de aborto. La espera de `fetchImpl` y cada `reader.read()` compiten (`Promise.race`) con esa promesa: al abortar, `streamChat` resuelve `aborted` de inmediato, sin esperar a que el `fetch` o la lectura pendiente terminen, y aunque el doble ignore `init.signal` (CA12 b, c).
3. `fetchImpl(CHAT_STREAM_PATH, {method: "POST", headers: {"Content-Type": "application/json", "Accept": "text/event-stream"}, body: JSON.stringify({question}), signal})`.
4. Si no es `200` → tabla de CA10 leyendo el cuerpo con `response.json()` (cualquier excepción → `failed`). Si es `200` sin `Content-Type` que empiece con `text/event-stream` → `response.body?.cancel()` sin leer (errores ignorados, sin esperar a que termine) y `failed`.
5. Lee el cuerpo por trozos con `getReader()` y pasa cada evento a `onEvent`. Al primer `done` o `error` → no entrega los eventos que vengan después en el mismo trozo, llama `reader.cancel()` (errores ignorados, sin esperar a que termine) y `completed` (CA9 variante). Si el parser lanza `SseProtocolError` o `onEvent` lanza → `reader.cancel()` (errores ignorados) y `failed`.
6. Fin del cuerpo sin evento final (incluye `end()` con buffer incompleto) → `failed`.

Cualquier excepción en 3–6 → `aborted` si `signal?.aborted`, si no `failed`. Al terminar por cualquier vía, `removeEventListener("abort", onAbort)`. `fetchImpl` por defecto: `globalThis.fetch`.

Uso previsto en el plan de pantalla (no se implementa aquí): `checkQuestion` antes de enviar → `dispatch({type: "submit"})` → `streamChat(q, e => dispatch({type: "event", event: e}), {signal})` → según `StreamOutcome`, `dispatch({type: "fail", message: <texto de messages/es-CL.yaml o message del 422>})`; render con `segmentAnswer(state.answer, state.sources, state.phase === "done")` (en `error`, `final = false`: los marcadores a medio llegar siguen ocultos, y los completos con su página en `sources` se ven como chip) y, si `isAnswerIncomplete(state)`, el aviso de respuesta incompleta de `messages/es-CL.yaml`. Espera (D7): un único texto "Pensando…" (clave nueva de `messages/es-CL.yaml` en el plan de pantalla) mientras no llega el primer `token`, sin distinguir `retrieving` de `answering`; la pantalla lo deriva de `state.phase ∈ {waiting, retrieving, answering}` y `state.answer === ""`. @13 solo expone la etapa en `state.phase`; no agrega estado ni texto para esto. Nota para el plan de pantalla: tras un `restart`, `answer` vuelve a `""` mientras sigue la respuesta; ese plan decide si "Pensando…" reaparece en ese caso.

`Makefile`, objetivo `test` (se agrega una línea; la de pytest no cambia):
```make
test: # @01 CA4 @13 CA14
	@if [ -d tests ] && ls tests/test_*.py >/dev/null 2>&1; then cd api && uv run pytest -q -c pyproject.toml --rootdir=. ../tests; else echo "sin tests todavía"; fi
	cd web && pnpm exec vitest run
```
Se usa `pnpm exec` (no un script `test` en `web/package.json`) para no cambiar `scripts`, que @02 CA3 fija por igualdad. CI ya corre `pnpm install --frozen-lockfile` antes de `make test` (@03), así que no cambia `.github/workflows/ci.yml`.

Vitest corre sin archivo de configuración: raíz `web/`, entorno `node` por defecto, patrón por defecto `**/*.test.ts` (encuentra `web/lib/__tests__/test_13_chat.test.ts`). El test importa `from "vitest"` y `from "../chat"` (sin extensión `.ts`, que `tsc` rechaza sin `allowImportingTsExtensions`).

Cobertura de `tsc` y `prettier` sobre los tests: `web/tsconfig.json` (sin cambios) incluye `"**/*.ts"` relativo a `web/`, así que `tsc --noEmit` de `make lint` revisa también `web/lib/__tests__/*.test.ts` (los tipos de `vitest` se resuelven desde el paquete instalado), y `prettier --check .` de `web/` también los formatea. No se usa el typecheck de Vitest.

### Archivos a crear / modificar
- `web/lib/chat.ts` (crear)
- `web/lib/__tests__/test_13_chat.test.ts` (crear; Vitest)
- `tests/test_13_chat_tooling.py` (crear; pytest, solo lee archivos)
- `Makefile` (modificar `test`)
- `web/package.json` (agregar `devDependencies.vitest` = `"4.1.12"`, D8) + `pnpm-lock.yaml` (lo regenera `pnpm install`, no se edita a mano)
- `tests/test_02_web_base.py` (ajuste de una línea: `"vitest"` en el conjunto de `devDependencies` de `test_02_ca1_…`, con `# @13 CA14`). Inevitable: sin él, `make test` queda en rojo al agregar la dependencia.

Son 5 archivos escritos a mano más el ajuste de una línea en un test existente y el lockfile generado. No se tocan `web/tsconfig.json`, `web/app/page.tsx` ni `web/app/layout.tsx`: @02 CA4 y CA5 siguen vigentes hasta el plan de pantalla.

### Dependencias
| Paquete | Dónde | Tipo | Versión | Por qué | Alternativa descartada |
| --- | --- | --- | --- | --- | --- |
| `vitest` | `web/package.json` | `devDependencies` (solo desarrollo y CI; no llega al navegador ni a la imagen de producción) | `4.1.12` exacta, sin `^` ni `~` (`saveExact: true`). D8: decisión de la persona; última de la línea 4, publicada el 2026-10-15 según la persona, por lo que cumple `minimumReleaseAge: 4320` | D2 (decisión de la persona): corredor de tests de TypeScript; @02 D6 ya lo anticipaba como corredor JS del proyecto; transforma `.ts` sin depender del borrado de tipos de Node | `node:test` (sin dependencia; descartado por D2) |

No se editan `allowBuilds`, `minimumReleaseAgeExclude`, `strictDepBuilds`, `trustPolicy` ni `blockExoticSubdeps` de `pnpm-workspace.yaml` (@02 CA2 los fija). `fetch`, `Response`, `ReadableStream`, `TextDecoder`, `TextEncoder`, `DOMException` y `AbortController` vienen con Node 24 (`engines` de @02, CI con `node-version: "24.2.0"`) y con el navegador.

### Casos borde
- Marcador partido entre dos `token` (`"Uno [[p:"` + `"alfa]]."`, como `GOOD` de @11) → el estado acumula el texto y `segmentAnswer` lo oculta mientras está incompleto (CA13).
- Varios eventos en un mismo trozo, o un evento repartido en varios trozos → CA2.
- Eventos después de `done` o `error` en el mismo trozo o en uno posterior → no se entregan; el lector se cancela (CA9 variante).
- `restart` después de texto con chips → `answer = ""`; los chips desaparecen porque `sources` aún no llega (llega una sola vez, al final).
- `error` después de `restart` → se conserva lo que haya en `answer` en ese momento (posiblemente `""`, y entonces `isAnswerIncomplete === false`).
- Diferencias entre `str.strip()` de Python y `trim()` de JS en caracteres raros de espacio → si el navegador deja pasar algo que la API considera vacío, la API responde `422 invalid_question` y `streamChat` devuelve `{kind: "invalid"}` (CA10); el plan de pantalla decide qué mostrar.
- El tester envía otra pregunta mientras llega una respuesta → `submit` se ignora (CA8); la pantalla deshabilita el envío.
- La pantalla se desmonta o el tester cierra la pestaña → la pantalla llama `abort()`; `streamChat` cancela el lector y resuelve `aborted` sin esperar (CA12) y la API registra `client_disconnected` (@12 CA8, sujeto a @12 R3).
- `pnpm install` falla al agregar Vitest `4.1.12` por las reglas de la cadena de suministro (R1) → el dev se detiene y reporta; no edita `pnpm-workspace.yaml` ni cambia de versión por su cuenta.

### Fuera de alcance de este ticket
- Pantalla, componente React, estilos, chips visibles, foco/accesibilidad, retiro de `test_02_ca5_…`, Testing Library/jsdom → `@new` "Pantalla de chat y textos".
- Claves nuevas de `messages/es-CL.yaml` (etiqueta del campo, botón, aviso de pregunta vacía, texto para `unavailable`/`failed`/`invalid`, aviso de respuesta incompleta de D3, texto de espera "Pensando…" de D7) y cómo `web/` las lee → `@new` "Pantalla de chat y textos".
- Enrutar `/chat/stream` del navegador a la API en el mismo origen vía Caddy (D4) y en desarrollo, sin buffer del SSE → `@new` "Ruta /chat/stream de web a API".
- Cambios en la API, en el contrato SSE o en `coverage`.
- Historial de preguntas, varias conversaciones, reintentos automáticos, cuentas. El historial se considerará en versiones posteriores, fuera de la Beta (D6).

### Riesgos
- R1 · Instalar Vitest `4.1.12` con las reglas de `pnpm-workspace.yaml` (`strictDepBuilds: true` con `allowBuilds: {}`, `minimumReleaseAge: 4320`, `trustPolicy: no-downgrade`, `blockExoticSubdeps: true`). La edad mínima la cubre la fecha de publicación informada por la persona (D8); sigue abierto que la cadena de dependencias de esa versión no exija scripts de instalación (p. ej., un compilador nativo) ni rompa `trustPolicy`. Mitigación: si `pnpm install` falla, el dev se detiene y la persona decide (este plan no edita `allowBuilds` ni las demás claves; solo se puede proponer el cambio).
  - Cerrado respecto de la versión anterior del plan: con Vitest ya no importa que `package.json` de la raíz ni el de `web/` declaren `"type"`. Vitest transforma los `.ts` de prueba con su propia cadena y, sin archivo de configuración (CA14), no hay `vitest.config.ts` que Node deba cargar como ESM o CJS. Si un plan futuro agrega configuración, conviene `vitest.config.mts`. No se toca `"type"` en ningún `package.json`.
- R2 · La demo no funciona solo con este plan: faltan la pantalla, la ruta web → API y los adaptadores de @12 R2 (hoy la API responde `503`).
- R3 · Cerrado: los avisos de funcionalidad experimental eran del borrado de tipos de Node con `node --test`; con Vitest no aplican. Por lo mismo no se agrega `erasableSyntaxOnly` a `web/tsconfig.json` (el archivo nunca la tuvo y no se toca, CA14).
- R4 · Cerrado por D3: ante `error` o falla del cliente se conserva el texto parcial, marcado como incompleto (CA7). Responde a @12 R1.
- R5 · Impacto sobre @02: `test_02_ca1_…` fija por igualdad el conjunto de `devDependencies`; se ajusta en una línea etiquetada `@13 CA14`. @02 D6 preveía Vitest "en el primer plan que pruebe componentes"; entra antes, solo para lógica pura y sin Testing Library ni jsdom.

## 3. Verificación
- [x] Plan revisado con `/spec-reviewer @13`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [x] `pnpm install` en verde con `vitest@4.1.12` (D8), sin tocar `pnpm-workspace.yaml` (R1); `pnpm-lock.yaml` actualizado.
- [x] `make lint` en verde (incluye `prettier --check` y `tsc --noEmit` sobre `web/lib/chat.ts` y `web/lib/__tests__/test_13_chat.test.ts`).
- [x] Tests escritos con `/test-writer @13` (al menos uno por CA, etiquetados `@13 CAx`) — `make test` en verde (pytest + `pnpm exec vitest run`), sin red, en local y en CI.
- [x] `/eval-runner @13`: **no obligatorio**; no toca navigator, coverage, answer, prompts ni gateway.
- [x] `/code-reviewer @13` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@13]`.
- [ ] Aceptación del funcional en el ambiente beta: no aplica hasta el plan de pantalla y la ruta web → API.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `web/lib/chat.ts` | `MAX_QUESTION_CHARS`, `checkQuestion()` | CA1 | hecho |
| código | `web/lib/chat.ts` | `SSE_EVENTS`, `STAGES`, `COVERAGES`, `ChatEvent`, `createSseParser()`, `SseProtocolError` | CA2 CA3 | hecho |
| código | `web/lib/chat.ts` | `ChatState`, `ChatAction`, `initialChatState`, `chatReducer()` | CA4 CA5 CA6 CA7 CA8 | hecho |
| código | `web/lib/chat.ts` | `isAnswerIncomplete()` | CA7 | hecho |
| código | `web/lib/chat.ts` | `CHAT_STREAM_PATH`, `StreamOutcome`, `streamChat()` | CA9 CA10 CA11 CA12 | hecho |
| código | `web/lib/chat.ts` | `Segment`, `segmentAnswer()` | CA7 CA13 | hecho |
| código | `web/lib/chat.ts` | sin imports ni almacenamiento ni textos (`// @13`) | CA14 | hecho |
| código | `Makefile` | objetivo `test` (`# @01 CA4 @13 CA14`), línea `cd web && pnpm exec vitest run` | CA14 | hecho |
| config | `web/package.json` | `devDependencies.vitest` = `"4.1.12"` (JSON, sin etiqueta; D8) | CA14 | hecho |
| config | `pnpm-lock.yaml` | entrada de `vitest` 4.1.12 (generada por `pnpm install`) | CA14 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca1_check_question` | CA1 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca2_sse_parser_chunking_and_extra_keys` (a–d) | CA2 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca3_sse_protocol_errors` | CA3 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca4_reducer_full` | CA4 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca5_reducer_partial_and_none` | CA5 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca6_reducer_restart` | CA6 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca7_reducer_error_keeps_partial_text` (a–d) | CA7 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca8_reducer_ignored_actions_and_purity` | CA8 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca9_stream_request_and_success` (incluye variantes v1–v3, `hang: true`) | CA9 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca10_non_200_outcomes` (una por fila) | CA10 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca11_failures_resolve_failed` (a–e) | CA11 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca12_abort` (a–d) | CA12 | hecho |
| test | `web/lib/__tests__/test_13_chat.test.ts` | `test_13_ca13_segment_answer` (una por fila) | CA13 | hecho |
| test | `tests/test_13_chat_tooling.py` | `test_13_ca14_isolation_make_test_vitest` | CA14 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca1_…`: `"vitest"` en el conjunto de `devDependencies` (`# @13 CA14`) | CA14 | hecho |

Notas: no hay prompts, claves de `messages/` ni preguntas de eval en este plan. En Vitest cada CA va en `describe("@13 CAx …")` con `it("test_13_caX_…")` y el comentario `// @13 CAx`.

## 5. Decisiones y preguntas abiertas
Decisiones informadas por la persona (respuestas a las propuestas D1–D6 de la versión anterior, a la pregunta de `status` y a la versión de Vitest):
- D1 · Se divide en 3 planes: @13 (esta parte 1, lógica pura) + `@new` "Pantalla de chat y textos" + `@new` "Ruta /chat/stream de web a API (desarrollo y Caddy)".
- D2 · Tests con Vitest (no `node:test`), en `web/lib/__tests__/`. Vitest no estaba en `web/package.json` ni en un plan aprobado (@02 D6 solo lo anticipaba): se agrega en "Dependencias".
- D3 · Ante `error` del servidor o falla del cliente se conserva el texto parcial, marcado como incompleto (`isAnswerIncomplete`). El texto del aviso se resuelve en `messages/es-CL.yaml` dentro del plan de pantalla, no en @13.
- D4 · La web llama a `/chat/stream` en el mismo origen, vía Caddy.
- D5 · El chip muestra solo el título y no lleva a ningún lado (no es enlace ni tiene acción).
- D6 · Una pregunta a la vez y sin historial. El historial se considerará en versiones posteriores (fuera de la Beta).
- D7 · Texto para `status` (cierra @12 P5): opción B. Un único texto, "Pensando…", mientras se espera el primer `token`, sin distinguir `retrieving` de `answering`. **Traspasada** al plan `@new` "Pantalla de chat y textos": la clave va en `messages/es-CL.yaml` y se implementa allí. @13 no cambia: sigue exponiendo solo la etapa en `state.phase` (CA4, CA5) y `chat.ts` no contiene el texto (CA14).
- D8 · Versión de Vitest: `4.1.12` exacta (devDependency de `web/`, sin `^` ni `~`). Según la persona, es la última de la línea 4 y se publicó el 2026-10-15, así que cumple `minimumReleaseAge: 4320`. Cierra la pregunta abierta de la versión (fila de "Dependencias", CA14, R1).

Preguntas abiertas de @13: ninguna.
