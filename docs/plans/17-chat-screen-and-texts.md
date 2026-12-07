# Plan: @17 · Pantalla de chat y textos
<!-- Archivo: docs/plans/17-chat-screen-and-texts.md · Plantilla v1.3 -->
Spec: @17 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-03

## 0. Contexto
- Problema: con @15 y @16, `POST /chat/stream` entrega el SSE de @12 sobre la wiki demo (`KB_WIKI_DIR=demo/wiki`, cadena `beta_free`), y `web/lib/chat.ts` (@13) ya sabe leerlo. Pero `web/app/page.tsx` sigue siendo la carcasa de @02 (`<main />`): el funcional abre `http://localhost:3000` y ve una página en blanco. Este plan es el `@new` "Pantalla de chat y textos" que dejó registrado @13 (§0, D1). Infraestructura del camino a la demo: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @02 (base web, `make lint`; este plan retira `test_02_ca5_app_shell_is_empty`, reemplaza `web/app/page.tsx` y ajusta `test_02_ca1_…`, ver @02 Casos borde), @04 (`messages/es-CL.yaml`), @10 (`no_answer_placeholder`, `partial_notice`), @12 (eventos SSE, `422`, `503`, claves `chat_error` y `question_too_long`), @13 (`web/lib/chat.ts`: `checkQuestion`, `chatReducer`, `streamChat`, `segmentAnswer`, `isAnswerIncomplete`; D3, D5, D6, D7 y "Uso previsto en el plan de pantalla"), @15 (`rewrites` de `/chat/stream`, `compress: false`, convención Vitest `web/**/__tests__/`), @16 (wiki demo y prueba manual).
- Toca contratos fijos: **ninguno**. Consume el contrato SSE (`status`, `token`, `restart`, `sources`, `done`, `error`) y `coverage ∈ full|partial|none` sin cambios. No toca la API, `web/lib/chat.ts` (su contrato y @13 CA14 siguen vigentes) ni `web/next.config.ts`. `web/app/layout.tsx` solo suma `import "./globals.css";` (P-b).
- Tamaño: **mediano** (4 archivos de código web + 4 de configuración de estilos (Tailwind, P-b) + `messages/es-CL.yaml` + 2 archivos de test + ajustes en `tests/test_02_web_base.py`). Todo es frontend; la API no cambia. Se mantiene en un solo plan porque la prioridad es que el funcional vea la demo (memoria "prioridad Beta").
- Decisiones y respuestas de la persona: sección 5 (2026-12-03).

## 1. Historia de usuario (Funcional)
- **Como** funcional que prueba la Beta
- **Quiero** abrir el chat en el navegador, escribir una pregunta, ver la respuesta aparecer de a poco y ver las páginas que la respaldan como etiquetas con su nombre
- **Para** revisar cómo responde la base de conocimiento, cuándo dice que no tiene la respuesta y qué pasa si algo falla, sin ver códigos ni mensajes técnicos

### Convenciones para los criterios
- Vitest: `web/lib/__tests__/test_17_chat_screen.test.ts`, con `describe("@17 CAx …")` e `it("test_17_caX_…")` (convención de @13). Pytest (solo lee archivos): `tests/test_17_chat_screen.py`.
- Se reutiliza la notación de @13 (`status(…)`, `token("x")`, `restart`, `sources([…])`, `done(c)`, `error("m")`, `sse(e)`, `ALFA`, `BETA`, `S`, `T(x)`, `C(p)`, `SEQ_FULL`, `SEQ_PARTIAL`, `SEQ_NONE`, `SEQ_VIOLATION`) y sus dobles de red (`body(chunks, {hang})`, `fakeFetch`, `fakeFetchReject`, `fakeFetchPending`). El test de @17 define sus propias copias de esos dobles (no importa desde el test de @13 ni lo modifica).
- `TX` = textos centinela para los tests: `{questionLabel: "T-LABEL", sendButton: "T-SEND", thinking: "T-THINK", incompleteNotice: "T-INC", questionEmpty: "T-EMPTY", questionTooLong: "T-LONG", questionInvalid: "T-INV", unavailable: "T-UNAV", failed: "T-FAIL"}`.
- `st(seq, n?)` = estado que resulta de `chatReducer` aplicado a `submit("q")` y luego a los primeros `n` eventos de `seq` (todos si se omite `n`); `seq` puede ser una de las secuencias nombradas o una lista literal de eventos.
- `rec()` = doble de `dispatch` que guarda cada acción en `actions` y mantiene `state = chatReducer(state, action)` desde `initialChatState`; `notices` = lista de valores recibidos por `onNotice`.
- En las tablas de CA1, `↵` es un salto de línea (`\n`) dentro del texto de entrada; el resto se escribe tal como queda en el archivo.

### Criterios de aceptación (cada uno debe poder probarse)
- [x] CA1 · Lector mínimo de `messages/es-CL.yaml` (P-a). Dado `parseMessagesYaml(text)`, cuando se llama con cada entrada, entonces devuelve exactamente la salida:

  | `text` | Resultado |
  | --- | --- |
  | `# c↵↵k: "a"↵z: ''↵` | `{k: "a", z: ""}` (comentarios y líneas en blanco se ignoran) |
  | `k: "di \"hola\" y \\ fin"↵` | `{k: "di \"hola\" y \\ fin"}` en notación JS, es decir el valor `di "hola" y \ fin` (escapes `\"` y `\\`) |
  | `k: 'it''s'↵` | `{k: "it's"}` |
  | `k: "Pensando…"` (sin salto final) | `{k: "Pensando…"}` |

  y, con cada una de estas entradas, lanza `MessagesFormatError` cuyo `line` (base 1) es la línea que falla; si una clave se repite, la de su segunda aparición:

  | `text` | `line` esperado |
  | --- | --- |
  | `k: plano↵` (sin comillas) | 1 |
  | `a: "x"↵k: "sin cierre↵` | 2 |
  | `k: "a" # nota↵` (algo después de la comilla de cierre) | 1 |
  | `# c↵  k: "a"↵` (indentada) | 2 |
  | `K: "a"↵` (clave con mayúscula) | 1 |
  | `k:↵  - x↵` (sin valor en la línea) | 1 |
  | `k: "a\nb"↵` (escape distinto de `\"` y `\\`; en el archivo hay una barra y una `n`) | 1 |
  | `k: "a"↵z: "b"↵k: "c"↵` (clave repetida) | 3 |
  | `k: "a"↵x: SECRETO↵` | 2, y además `message` no contiene `SECRETO` (el mensaje no copia el texto de la línea) |
- [x] CA2 · Textos de la pantalla. Dado `loadUiTexts(text)`, cuando:
  - (a) `text` tiene todas las claves de `UI_TEXT_KEYS` con valor no vacío, más claves extra (incluida `no_answer: ''`), entonces devuelve un objeto cuyas claves son exactamente las de `UI_TEXT_KEYS` y cada valor es el de la clave YAML correspondiente;
  - (b) falta una clave de `UI_TEXT_KEYS` o su valor es vacío o solo espacios, entonces lanza `MessagesFormatError` con `line === null`;
  - (c) `text` es el contenido real de `messages/es-CL.yaml` (leído con `fs` relativo al archivo de test), entonces no lanza y cada valor tiene `trim() !== ""`.
- [x] CA3 · Claves en `messages/es-CL.yaml`. Dado el archivo, cuando `tests/test_17_chat_screen.py` lo lee como texto y con PyYAML, entonces:
  - contiene las claves nuevas `chat_question_label`, `chat_send_button`, `chat_thinking`, `chat_incomplete_notice`, `chat_question_empty`, `chat_question_invalid`, `chat_service_unavailable`, `chat_connection_failed`, cada una con valor `str` no vacío y con la línea inmediatamente anterior que empieza con `# @17 CA3` (puede sumar otros CA, p. ej. `# @17 CA3 CA4`); `question_too_long` (@12) sigue existiendo, no vacía, y se reutiliza sin cambiar su etiqueta;
  - cada línea que no está en blanco ni empieza con `#` calza con `^[a-z][a-z0-9_]*: ("([^"\\]|\\["\\])*"|'([^']|'')*')$` (el subconjunto que entiende CA1; protege a la web si alguien edita el archivo con YAML más complejo);
  - los tests no fijan el valor exacto de las claves (el texto puede cambiar sin tocar tests, igual que @12).
- [x] CA4 · Vista derivada (D-1, D-2, P-d). Dado `deriveView(state, notice, TX)`, cuando se llama con cada caso, entonces devuelve exactamente (`ChatView` = `{busy, thinking, segments, incompleteNotice, errorText, notice}`):

  | `state` | `notice` | Resultado |
  | --- | --- | --- |
  | `initialChatState` | `null` | `{busy: false, thinking: null, segments: [], incompleteNotice: null, errorText: null, notice: null}` |
  | `st(SEQ_FULL, 0)` (`waiting`), `st(SEQ_FULL, 1)` (`retrieving`), `st(SEQ_FULL, 2)` (`answering`) | `null` | los tres iguales: `{busy: true, thinking: "T-THINK", segments: [], incompleteNotice: null, errorText: null, notice: null}` (la etapa no cambia lo que se ve, P-d) |
  | `st([status(retrieving), status(answering), token("Uno [[p:al")])` | `null` | `busy: true`, `thinking: null`, `segments: [T("Uno ")]` |
  | `st([status(retrieving), status(answering), token("[[p:al")])` | `null` | `busy: true`, `thinking: "T-THINK"`, `segments: []` ("Pensando…" sigue mientras no hay nada visible) |
  | `st(SEQ_VIOLATION, 4)` (justo después de `restart`) | `null` | `busy: true`, `thinking: "T-THINK"`, `segments: []` ("Pensando…" reaparece tras `restart`, D-1) |
  | `st(SEQ_FULL)` | `null` | `{busy: false, thinking: null, segments: [T("Uno "), C(ALFA), T(".")], incompleteNotice: null, errorText: null, notice: null}` |
  | `st(SEQ_PARTIAL)` | `null` | `segments: [T("Uno "), C(ALFA), T(".\n\nPARCIAL")]`, `incompleteNotice: null`, `errorText: null`; `"PARCIAL"` aparece exactamente una vez en `JSON.stringify(vista)` (la pantalla no agrega aviso propio para `partial`: el de la API llega como `token`, D-2) |
  | `st(SEQ_NONE)` | `null` | `segments: [T("SIN")]`, sin chips ni avisos (el texto "sin respuesta" de la API llega como `token`) |
  | `st([status(retrieving), status(answering), token("Uno [[p:al"), error("FALLO")])` (estado de @13 CA7 a) | `null` | `{busy: false, thinking: null, segments: [T("Uno ")], incompleteNotice: "T-INC", errorText: "FALLO", notice: null}` |
  | `st([status(retrieving), error("FALLO")])` (sin texto) | `null` | `{busy: false, thinking: null, segments: [], incompleteNotice: null, errorText: "FALLO", notice: null}` |
  | `initialChatState` y `st(SEQ_FULL)` | `"empty"` y `"too_long"` | 4 casos (cada estado con cada aviso): `notice` es `"T-EMPTY"` o `"T-LONG"` según el aviso, y el resto de la vista es igual a la del mismo estado con `notice = null` |

  Reglas: `busy` ⇔ `phase ∈ {waiting, retrieving, answering}`; `segments = segmentAnswer(answer, sources, phase === "done")`; `thinking = busy && segments.length === 0 ? texts.thinking : null`; `incompleteNotice = isAnswerIncomplete(state) ? texts.incompleteNotice : null`; `errorText = phase === "error" ? errorMessage : null`.
- [x] CA5 · Texto para cada resultado del envío. Dado `outcomeMessage(outcome, TX)`, entonces: `{kind: "completed"}` → `null`; `{kind: "aborted"}` → `null`; `{kind: "too_long", message: "LARGO"}` → `"LARGO"`; `{kind: "invalid"}` → `"T-INV"`; `{kind: "unavailable"}` → `"T-UNAV"`; `{kind: "failed"}` → `"T-FAIL"`.
- [x] CA6 · Envío exitoso. Dado `createChatSession({dispatch: rec(), onNotice, texts: TX, fetchImpl: fakeFetch(200, SSE, body(<sse de SEQ_FULL>))})`, cuando se espera `send("  hola  ")`, entonces resuelve `"completed"`; `fetchImpl` se llamó 1 vez con `body === JSON.stringify({question: "  hola  "})` (sin recortar); `notices` es `[null]`; `actions` es `[{type: "submit", question: "  hola  "}, …un {type: "event"} por evento de SEQ_FULL, en orden]` (sin `fail`); y `state` final es el de @13 CA4 con `question: "  hola  "`.
- [x] CA7 · Validación local antes de enviar. Dada una sesión con `fetchImpl` que registra llamadas, cuando se espera `send(q)` con `q ∈ {"", "   ", " ".repeat(1001)}`, entonces resuelve `"empty"` y `notices` termina en `"empty"`; con `q = "a".repeat(1001)` resuelve `"too_long"` y `notices` termina en `"too_long"`. En todos los casos `fetchImpl` no se llama y `actions` está vacío.
- [x] CA8 · Errores sin códigos ni rutas. Dada una sesión con `texts: TX`, cuando se espera `send("q")` con cada `fetchImpl` de la tabla, entonces resuelve el `kind` indicado, `actions` es `[submit("q"), …eventos, fail(<texto>)]` y `deriveView(state, null, TX).errorText` es el texto indicado:

  | `fetchImpl` | `kind` | Eventos antes de `fail` | Texto |
  | --- | --- | --- | --- |
  | `422 {"error": "question_too_long", "message": "LARGO"}` | `too_long` | ninguno | `"LARGO"` |
  | `422 {"error": "invalid_question"}` | `invalid` | ninguno | `"T-INV"` |
  | `503 {"error": "chat_unavailable"}` | `unavailable` | ninguno | `"T-UNAV"` |
  | `500` · `404` · `fakeFetchReject(new TypeError("SECRETO-RED /ruta/abs"))` | `failed` | ninguno | `"T-FAIL"` |
  | `200` SSE con `status(retrieving)`, `token("Uno")` y fin del cuerpo sin `done` | `failed` | los 2 eventos | `"T-FAIL"` (y `incompleteNotice: "T-INC"`) |
  | `200` SSE con `status(retrieving)`, `error("FALLO")` | `completed` | los 2 eventos, **sin** `fail` | `"FALLO"` (texto `chat_error` que manda la API) |

  Además, en todos los casos, `JSON.stringify(actions)` y `JSON.stringify(deriveView(state, null, TX))` no contienen `422`, `503`, `500`, `404`, `invalid_question`, `question_too_long`, `chat_unavailable`, `/chat/stream`, `SECRETO-RED`, `/ruta/abs` ni `TypeError`.
- [x] CA9 · Una pregunta a la vez (D6 de @13). Dada una sesión cuyo `fetchImpl` devuelve en la primera llamada `fakeFetch(200, SSE, body([sse(status(retrieving))], {hang: true}))`, cuando se llama `p1 = send("q1")` y, sin esperarla, `send("q2")`, entonces `send("q2")` resuelve `"busy"`, `fetchImpl` se llamó 1 vez y `actions` no contiene `submit("q2")`; también `send("")` mientras `p1` sigue pendiente resuelve `"busy"` sin tocar `notices`. El test termina con `dispose()` (para que `p1` resuelva `"aborted"` y no quede pendiente). Variante: con un cuerpo que termina (`SEQ_FULL`), después de esperar `p1` un nuevo `send("q2")` sí llama a `fetchImpl` (2 llamadas en total).
- [x] CA10 · Cierre de la pantalla (aborto). Dada una sesión con `fakeFetch(200, SSE, body([sse(status(retrieving))], {hang: true}))`, cuando se llama `p = send("q")`, se espera a que `actions` tenga el evento `status(retrieving)` y se llama `dispose()`, entonces `p` resuelve `"aborted"`, el lector se cancela (`cancelled === true`), `actions` no recibe nada después de `dispose()` (ni `fail` ni eventos) y un `send("otra")` posterior resuelve `"aborted"` sin llamar a `fetchImpl`. `dispose()` sin envío en curso no lanza y es idempotente.
- [x] CA11 · Componente de pantalla. Dado `web/app/ChatScreen.tsx`, cuando `tests/test_17_chat_screen.py` lo lee como texto, entonces:
  - la primera línea es `"use client";` y contiene `// @17`;
  - contiene `useReducer(chatReducer, initialChatState)`, `useRef(`, `useEffect(`, `createChatSession(`, `.dispose()`, `preventDefault(`, `deriveView(`, `disabled={view.busy}`, `texts.questionLabel`, `texts.sendButton`, `aria-live="polite"`, `className=` y `whitespace-pre-wrap` (estilos con clases de Tailwind, P-b);
  - no contiene `style={`, `fetch(`, `"/chat/stream"`, `[[p:`, `localStorage`, `sessionStorage`, `document.cookie`, `console.`, `href`, `<a `, `onClick`, `dangerouslySetInnerHTML`, `process.env`, `wiki/`, `logs/`, `node:`, ni atributos con texto literal `placeholder="`, `aria-label="`, `title="`, `alt="`;
  - ninguna línea calza con `>[ \t]*[A-Za-zÀ-ÿ¿¡][^<>{}\n]*</` (sin texto JSX literal: todo texto visible sale de `texts` o del estado).
- [x] CA12 · Página, aislamiento y retiro de @02 CA5. Dado el repo, cuando `tests/test_17_chat_screen.py` lee archivos como texto, entonces:
  - `web/app/page.tsx` contiene `// @17`, `loadUiTexts(`, `es-CL.yaml` y `<ChatScreen texts=`; no contiene `@02 CA5`, `"use client"`, `fetch(`, `/chat/stream`, `wiki`, `logs` ni `process.env`;
  - `web/app/layout.tsx` sigue con `<html lang="es-CL">` y `{children}`, sin `metadata`, y contiene la línea `import "./globals.css";` (las comprobaciones de layout que hacía `test_02_ca5_…` pasan aquí; la importación es el único cambio permitido, P-b);
  - `web/lib/uiTexts.ts`, `web/lib/chatSession.ts`, `web/app/ChatScreen.tsx` y `web/app/page.tsx` contienen solo caracteres ASCII (ningún texto en español escrito en el código, tampoco en comentarios) y los dos de `web/lib/` contienen `// @17` y no contienen `"use client"`, `localStorage`, `sessionStorage`, `document.cookie`, `console.` ni `fetch(`;
  - `tests/test_02_web_base.py` ya no define `test_02_ca5_app_shell_is_empty` y conserva `test_02_ca1_…`–`test_02_ca4_…`, `test_02_ca6_…` y `test_02_ca7_…`.
- [x] CA13 · Tailwind v4 (P-b). Dado el repo, cuando `tests/test_17_chat_screen.py` lee archivos como texto o JSON, entonces:
  - `web/package.json` tiene `devDependencies.tailwindcss === "4.3.5"` y `devDependencies["@tailwindcss/postcss"] === "4.3.5"` (versión exacta, sin `^` ni `~`), y sus `scripts` no cambian (@02 CA3);
  - `web/postcss.config.mjs` existe y contiene `"@tailwindcss/postcss"`;
  - `web/app/globals.css` existe y contiene la línea `@import "tailwindcss";`;
  - `web/types/css.d.ts` existe y contiene `declare module "*.css";`;
  - no existe `web/tailwind.config.*` (v4 no lo necesita), ni `web/vitest.config.*`, ni `web/vite.config.*`;
  - `test_02_ca1_…` de `tests/test_02_web_base.py` acepta `tailwindcss` y `@tailwindcss/postcss` en el conjunto de `devDependencies`, en líneas etiquetadas `# @17 CA13`. Ese test (igualdad del conjunto de dependencias) y @13 CA14 resguardan que no entre ninguna otra dependencia.

### Qué NO debe ocurrir ni revelarse
- [x] La pantalla nunca muestra códigos HTTP (`422`, `503`, …), códigos de error de la API (`invalid_question`, `question_too_long`, `chat_unavailable`), rutas, texto de excepciones ni nombres de proveedor: cada falla se traduce a un texto de `messages/es-CL.yaml` (CA5, CA8; memoria "errores sin rutas crudas").
- [x] Un chip muestra solo el `title` de la página: nunca el `id`, una ruta ni un enlace, y no tiene acción (D5 de @13; CA4, CA11). Un marcador `[[p:…]]` nunca aparece como texto mientras la respuesta no está en `done` (CA4, vía `segmentAnswer`).
- [x] Ningún texto para el usuario escrito en el código (`chat.ts`, `chatSession.ts`, `uiTexts.ts`, `ChatScreen.tsx`, `page.tsx`): todo viene de `messages/es-CL.yaml` o de la API (CA11, CA12). `web/lib/chat.ts` no cambia.
- [x] El aviso `partial_notice` no se duplica: la pantalla no agrega nada propio para `partial` ni para `none` (CA4).
- [x] Sin historial ni almacenamiento: nada en `localStorage`, `sessionStorage` ni cookies; una pregunta nueva borra la respuesta anterior (CA11, @13 CA8).
- [x] La web no lee `wiki/`, `logs/` ni `.env`; solo lee `messages/es-CL.yaml` en el servidor de Next (CA12).
- [x] Únicas dependencias nuevas: `tailwindcss` y `@tailwindcss/postcss` (devDependencies, P-b). Ni parser YAML, ni Testing Library, ni jsdom, ni otras librerías de estilos (CA13). No se editan `pnpm-workspace.yaml`, `allowBuilds`, `minimumReleaseAgeExclude` ni `exclude-newer-package`.

### Ejemplos (entrada → salida esperada)
Las preguntas son las de la prueba manual de @16 (sección 1, "Ejemplos"), sobre `demo/wiki`.

| Entrada | Salida esperada |
| --- | --- |
| Pregunta full de @16 (colores del Border Collie) | "Pensando…" → texto que crece de a poco → chip "Border Collie" donde iba la cita; botón habilitado al terminar |
| Pregunta partial de @16 (Beagle, colores y peso) | respuesta con chip "Beagle" y, al final, el texto `partial_notice` que manda la API (una sola vez) |
| Pregunta sin cobertura de @16 (clave del wifi) | el texto "sin respuesta" que manda la API, sin chips. Hoy es el de `no_answer_placeholder`, porque `no_answer` está vacío (@10 CA9) |
| Campo vacío o solo espacios + Enviar | aviso `chat_question_empty`; no se llama a la API |
| Pregunta de 1001 caracteres | aviso `question_too_long`; no se llama a la API |
| API sin `GEMINI_API_KEY` (responde `503`) | texto `chat_service_unavailable`; no aparece "503" |
| API apagada (Next responde error en el `rewrite`) | texto `chat_connection_failed` |
| La API manda `error` a mitad de respuesta | texto parcial (sin marcadores a medio llegar) + aviso `chat_incomplete_notice` + texto `chat_error` de la API |
| Se recarga la página mientras llega la respuesta | la petición se aborta; la API registra `client_disconnected` (@12 CA8, sujeto a @12 R3) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`web/lib/uiTexts.ts` (nuevo; puro, sin `import`; comentarios en inglés y solo ASCII, CA12):
```ts
// @17
export class MessagesFormatError extends Error {             // @17 CA1 CA2
  readonly line: number | null;  // 1-based failing line; null when a key is missing or blank
}
export function parseMessagesYaml(text: string): Record<string, string>; // @17 CA1
export const UI_TEXT_KEYS = {                                   // @17 CA2 CA3
  questionLabel: "chat_question_label",
  sendButton: "chat_send_button",
  thinking: "chat_thinking",
  incompleteNotice: "chat_incomplete_notice",
  questionEmpty: "chat_question_empty",
  questionTooLong: "question_too_long",      // existing @12 key, reused
  questionInvalid: "chat_question_invalid",
  unavailable: "chat_service_unavailable",
  failed: "chat_connection_failed",
} as const;
export type UiTexts = { [K in keyof typeof UI_TEXT_KEYS]: string };
export function loadUiTexts(text: string): UiTexts;            // @17 CA2
```
Subconjunto YAML aceptado (CA1, CA3): líneas separadas por `\n`; se ignoran las vacías (o solo espacios) y las que empiezan con `#`; el resto debe ser `clave: valor` en la columna 0, con `clave` = `[a-z][a-z0-9_]*` y `valor` = cadena entre comillas dobles (escapes solo `\"` y `\\`) o simples (`''` = `'`), sin nada después de la comilla de cierre. Cualquier otra cosa → `MessagesFormatError(line)` con la línea que falla; una clave repetida → `MessagesFormatError` con la línea de su segunda aparición. El `message` del error no copia el texto de la línea.

`web/lib/chatSession.ts` (nuevo; puro; importa solo desde `./chat` y tipos desde `./uiTexts`; comentarios en inglés y solo ASCII):
```ts
// @17
export type LocalNotice = "empty" | "too_long" | null;
export type ChatView = {
  busy: boolean;                    // send is disabled
  thinking: string | null;          // waiting text, or null
  segments: Segment[];              // from segmentAnswer (@13)
  incompleteNotice: string | null;  // incomplete answer notice (@13 D3)
  errorText: string | null;         // state.errorMessage when phase is "error"
  notice: string | null;            // local validation notice
};
export function deriveView(state: ChatState, notice: LocalNotice, texts: UiTexts): ChatView; // @17 CA4
export function outcomeMessage(outcome: StreamOutcome, texts: UiTexts): string | null;      // @17 CA5
export type SendResult = "empty" | "too_long" | "busy" | StreamOutcome["kind"];
export type ChatSession = { send(raw: string): Promise<SendResult>; dispose(): void };
export function createChatSession(deps: {                                                    // @17 CA6-CA10
  dispatch: (action: ChatAction) => void;
  onNotice: (notice: LocalNotice) => void;
  texts: UiTexts;
  fetchImpl?: typeof fetch;   // tests only; the screen does not pass it
}): ChatSession;
```
`send(raw)`, orden fijo:
1. Si la sesión fue cerrada (`dispose`) → `"aborted"` (sin `fetch`, sin `dispatch`, sin `onNotice`).
2. Si hay un envío en curso → `"busy"` (nada más).
3. `checkQuestion(raw)`; si no es `"ok"` → `onNotice(resultado)` y devuelve `"empty"` o `"too_long"`.
4. Marca el envío en curso (antes de cualquier `await`), crea un `AbortController`, `onNotice(null)`, `dispatch({type: "submit", question: raw})`.
5. `outcome = await streamChat(raw, e => { if (!cerrada) dispatch({type: "event", event: e}) }, {fetchImpl, signal})`.
6. `msg = outcomeMessage(outcome, texts)`; si `msg !== null` y la sesión no está cerrada → `dispatch({type: "fail", message: msg})`.
7. Libera el envío en curso y devuelve `outcome.kind`.

`dispose()`: marca la sesión como cerrada y llama `abort()` del controlador en curso, si hay.

`web/app/ChatScreen.tsx` (nuevo; componente cliente; comentarios en inglés y solo ASCII):
- Props: `{ texts: UiTexts }` (solo los textos de la pantalla; no el catálogo completo).
- `const [state, dispatch] = useReducer(chatReducer, initialChatState)`; `notice` con `useState<LocalNotice>(null)`.
- Sesión: `const sessionRef = useRef<ChatSession | null>(null)`. La sesión se crea **dentro** de `useEffect` y se asigna a `sessionRef.current`; la limpieza llama `dispose()` y deja `sessionRef.current = null`. Si se envía antes del montaje (o tras la limpieza), `sessionRef.current` es `null` y no pasa nada. Así el doble montaje de React en desarrollo (`StrictMode`) deja una sesión nueva y viva.
- Formulario con `<label>` (`texts.questionLabel`) + `<textarea>` + botón `type="submit"` (`texts.sendButton`, `disabled={view.busy}`). `onSubmit` llama `event.preventDefault()` y luego `sessionRef.current?.send(valor)`. El campo conserva el texto después de enviar (D-3). Teclado (D-4): en el `textarea`, `onKeyDown` con Enter sin Shift llama `preventDefault()` y `form.requestSubmit()` (pasa por el mismo `onSubmit` y respeta el botón deshabilitado); Shift+Enter inserta un salto de línea. Respaldo (no elegido, por si falla en la prueba manual): sin `onKeyDown`, Enter solo inserta un salto de línea y se envía con el botón.
- Zona de respuesta con `aria-live="polite"` y la clase `whitespace-pre-wrap` (los `token` traen `\n\n`): `view.thinking`, luego cada segmento (`text` como texto; `cite` como `<span>` con el `title` y clases de chip, clave React = `id`, sin enlace ni `onClick`), luego `view.incompleteNotice` y `view.errorText`. `view.notice` junto al campo.
- Estilos (P-b): solo clases utilitarias de Tailwind en `className`; sin `style={`. Las clases concretas (colores, espacios, forma del chip) las elige el dev; no hay requisitos visuales más allá de que el chip se distinga del texto y el botón deshabilitado se note (prueba manual).

Configuración de Tailwind v4 (P-b; sin `tailwind.config.*`):
```js
// web/postcss.config.mjs  (@17 CA13)
export default { plugins: { "@tailwindcss/postcss": {} } };
```
```css
/* web/app/globals.css  (@17 CA13) */
@import "tailwindcss";
```
```ts
// web/types/css.d.ts  (@17 CA13) lets tsc --noEmit accept side-effect CSS imports without next-env.d.ts
declare module "*.css";
```
`web/app/layout.tsx`: se agrega solo `import "./globals.css";` (con `// @17 CA13`); sigue con `<html lang="es-CL">`, `{children}` y sin `metadata`. `web/types/css.d.ts` queda cubierto por el `include` `"**/*.ts"` de `web/tsconfig.json` (sin cambios).

`web/app/page.tsx` (reemplaza por completo la carcasa de @02, incluida su etiqueta `// @02 CA5`; componente de servidor):
```tsx
// @17 CA12
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadUiTexts } from "../lib/uiTexts";
import ChatScreen from "./ChatScreen";

export default function Page() {
  const texts = loadUiTexts(
    readFileSync(path.join(process.cwd(), "..", "messages", "es-CL.yaml"), "utf8"),
  );
  return <ChatScreen texts={texts} />;
}
```
`process.cwd()` es `web/` con `pnpm --dir web dev|build` (scripts de @02). Si el archivo falta o no cumple CA1/CA2, la página falla al renderizar en el servidor: en `next build` el build falla y en `next dev` lo ve el desarrollador en la consola; el usuario final nunca ve la ruta.

Desviaciones menores al implementar (anotadas por `/code-reviewer @17`): la clave React del chip es `${id}-${índice}` (no solo `id`, que se repetiría si se cita dos veces la misma página); D-4 suma la guarda `!event.nativeEvent.isComposing` para no enviar durante la composición IME; la sesión usa `useRef(null as ChatSession | null)`. El lector separa solo por `\n`: un `messages/es-CL.yaml` guardado con CRLF falla en la línea 1 (posible `.gitattributes eol=lf` en un ticket futuro).

### Archivos a crear / modificar
- `web/lib/uiTexts.ts` (crear)
- `web/lib/chatSession.ts` (crear)
- `web/app/ChatScreen.tsx` (crear)
- `web/app/page.tsx` (reemplazar el `Page` de @02 CA5; el archivo nuevo no lleva `@02 CA5`)
- `web/app/layout.tsx` (agregar solo `import "./globals.css";`)
- `web/app/globals.css`, `web/postcss.config.mjs`, `web/types/css.d.ts` (crear)
- `web/package.json` (vía `pnpm add -D tailwindcss@4.3.5 @tailwindcss/postcss@4.3.5` desde `web/`) + `pnpm-lock.yaml` (lo regenera pnpm; no se edita a mano)
- `messages/es-CL.yaml` (8 claves nuevas con `# @17 CA3…`)
- `web/lib/__tests__/test_17_chat_screen.test.ts` (crear; Vitest, entorno `node`)
- `tests/test_17_chat_screen.py` (crear; pytest, solo lee archivos)
- `tests/test_02_web_base.py` (quitar `test_02_ca5_app_shell_is_empty`; en `test_02_ca1_…` agregar `"tailwindcss"` y `"@tailwindcss/postcss"` al conjunto de `devDependencies` con `# @17 CA13`, igual que @13 hizo con `vitest`)
- `docs/plans/02-web-tooling-base.md` (al implementar: fila de código `web/app/page.tsx` → `reemplazado por @17`; fila de `test_02_ca5_…` → `retirado por @17`)
- No cambian: `web/lib/chat.ts`, `web/lib/__tests__/test_13_chat.test.ts`, `web/next.config.ts`, `web/tsconfig.json`, `pnpm-workspace.yaml`, `Makefile`, `api/`, `prompts/`.

### Dependencias
| Paquete | Dónde | Tipo | Versión | Motivo | Alternativas descartadas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `tailwindcss` | `web/package.json` | `devDependencies` (solo build; el CSS generado es lo que llega al navegador) | `4.3.5` exacta (`saveExact`) | Estilos de la pantalla con clases utilitarias (P-b, decisión de la persona) | objetos `style` de React (recomendación previa de spec-creator); CSS plano; módulos CSS | MIT | No. Según verificó el dev (2026-12-03): sin `install`/`postinstall` en `tailwindcss`, `@tailwindcss/postcss`, `@tailwindcss/oxide` ni `lightningcss`; los binarios nativos llegan como `optionalDependencies` por plataforma, así que no debería hacer falta `allowBuilds` | 2026-11-06 (cumple `minimumReleaseAge: 4320`) |
| `@tailwindcss/postcss` | `web/package.json` | `devDependencies` | `4.3.5` exacta | Plugin de PostCSS con el que Next procesa Tailwind v4 | ídem | MIT | No (ídem) | 2026-11-06 |

`postcss` llega como dependencia transitiva (no se declara). `node:fs` y `node:path` vienen con Node 24; React y Next ya están por @02; Vitest por @13. No se editan `pnpm-workspace.yaml`, `allowBuilds`, `minimumReleaseAgeExclude`, `strictDepBuilds`, `trustPolicy` ni `blockExoticSubdeps`.

### Casos borde
- `restart` a mitad de respuesta → `answer` vuelve a `""` y "Pensando…" reaparece hasta el siguiente texto visible (CA4, D-1).
- La respuesta empieza con un marcador a medio llegar (`"[[p:al"`) → no hay nada visible: se sigue mostrando "Pensando…" (CA4).
- `error` de la API después de `restart` con `answer = ""` → solo `errorText`, sin aviso de incompleta (CA4, @13 CA7).
- Doble clic en Enviar o Enter repetido (D-4) → `requestSubmit()` no envía con el botón deshabilitado y, si igual llega un segundo envío, la sesión devuelve `"busy"` (CA9).
- Envío antes de que corra el efecto (o después de la limpieza) → `sessionRef.current` es `null`; no pasa nada.
- Pregunta que el navegador deja pasar y la API considera vacía (diferencias `trim`/`strip`) → `422 invalid_question` → `chat_question_invalid` (CA8).
- Pregunta de exactamente 1000 caracteres → se envía (`checkQuestion` de @13 CA1).
- `StrictMode` en desarrollo monta, desmonta y vuelve a montar → la primera sesión se cierra sin envíos y la segunda queda activa (ChatScreen, CA10).
- El dueño de la KB edita `messages/es-CL.yaml` con YAML fuera del subconjunto (multilínea, sin comillas) → CA3 falla en `make test` antes de llegar al navegador.
- Texto cambiado en `messages/es-CL.yaml` → en `next dev` se ve al recargar; con `next build` hay que reconstruir (la página se genera en el build).
- La respuesta del modelo trae Markdown (`**`, listas) → se muestra como texto plano con saltos de línea; el formato Markdown queda fuera de alcance.
- Clases de Tailwind armadas por concatenación dinámica → Tailwind v4 no las detecta; el dev escribe las clases completas en el código.

### Fuera de alcance de este ticket
- **@18 sugerido** (`/spec-creator @new`): `eval_harness.build_pipeline(chain)` reusando `bootstrap.build_components` + preguntas de eval full/partial/none sobre la wiki demo (antes sugerido como @17 en @16).
- Título de la pestaña (`metadata` en `layout.tsx`, @02 D3), Markdown en las respuestas, botón de copiar, foco automático, modo oscuro, tema o configuración propia de Tailwind → `@new` sugerido "Pulido de la pantalla de chat" si el funcional lo pide.
- Revisar los nombres `no_answer_placeholder`/`partial_notice` y los textos provisorios de @10, @12 y @17: siguen en "Pendientes para revisión general con eval"; este plan solo los muestra.
- Dockerfile de `web/`, Caddy, compose (ver R2 y R6).
- Cambios en la API, el contrato SSE, `web/lib/chat.ts` o `web/next.config.ts`. Historial, cuentas, sesiones.

### Riesgos
- R1 · (bajo) `tsc --noEmit` y los tipos de `node:fs`/`node:path` en `page.tsx`: `@types/node` ya está por @02 y `web/tsconfig.json` no restringe `types`, así que deberían resolverse. Si `make lint` falla por eso, el dev se detiene y reporta (no cambia `tsconfig.json` sin acordarlo).
- R2 · La página lee `../messages/es-CL.yaml` relativo a `web/`. (a) El futuro plan de Docker de la web debe copiar `messages/` al contexto del build. (b) Next/Turbopack puede mostrar un aviso al rastrear archivos por `path.join(process.cwd(), "..")` (lectura fuera de la raíz del proyecto). Un aviso no bloquea; si llega a ser un error de build, el dev se detiene y reporta antes de cambiar la forma de leer el archivo.
- R3 · CA11–CA13 son comprobaciones de texto (sin DOM): no prueban el render, el teclado (D-4) ni que los estilos se apliquen. El comportamiento queda cubierto por la lógica pura (CA4–CA10) y por la prueba manual de la sección 3.
- R4 · `pnpm install` con Tailwind 4.3.5 puede fallar por `strictDepBuilds`/`trustPolicy`/`blockExoticSubdeps` → el dev se detiene y propone el cambio; no edita `pnpm-workspace.yaml` ni cambia de versión por su cuenta.
- R5 · Vitest/Vite podría cargar `web/postcss.config.mjs` al arrancar. Los tests no importan CSS; si igual causa un problema, el dev se detiene y reporta (no agrega `vitest.config.*`, que @13 CA14 prohíbe).
- R6 · `next build` necesita las devDependencies (Tailwind): el futuro plan de Docker debe instalarlas en la etapa de build.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @17`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (P-a…P-d y D-1…D-4 respondidas el 2026-12-03, sección 5). Nota (2026-12-03): la 1.ª revisión dio "cambios requeridos" (preguntas abiertas + forma); se aplicaron los ajustes y la persona aprobó, incluido el cambio a Tailwind de P-b, sin 2.ª pasada de `/spec-reviewer`.
- [x] `pnpm install` en verde con `tailwindcss@4.3.5` y `@tailwindcss/postcss@4.3.5`, sin tocar `pnpm-workspace.yaml` (R4); `pnpm-lock.yaml` actualizado.
- [x] `make lint` en verde (incluye `prettier --check` y `tsc --noEmit` sobre los archivos nuevos, `web/types/css.d.ts` y el test Vitest).
- [x] `cd web && pnpm run build` termina con código 0 (Tailwind procesado; anotar si aparece el aviso de R2 b). Resultado (2026-12-03): build en verde, sin aviso de R2 (b); `/` prerenderizada estática.
- [x] Tests escritos con `/test-writer @17` (al menos uno por CA, etiquetados `@17 CAx`) — `make test` en verde (pytest + `pnpm exec vitest run`), sin red; `test_13_…` y `test_15_…` siguen en verde sin cambios.
- [x] `/eval-runner @17`: **no obligatorio** (no toca navigator, coverage, answer, prompts ni gateway). La eval llega en @18.
- [x] `/code-reviewer @17` sin hallazgos bloqueantes (2026-12-03: aprobar, solo menores).
- [ ] Prueba manual (la carpeta `logs/demo` la crea la persona; ver @16 §2):
  ```bash
  # terminal 1 (API); la clave la exporta el shell; KB_CHAIN ausente = beta_free
  export GEMINI_API_KEY=...
  unset KB_CHAIN
  mkdir -p logs/demo
  cd api && KB_WIKI_DIR=demo/wiki KB_LOGS_DIR=logs/demo uv run --with uvicorn uvicorn main:app --port 8000
  # terminal 2 (web)
  pnpm --dir web dev
  ```
  En `http://localhost:3000`: (1) pregunta full, partial y none de @16 → "Pensando…", texto progresivo, chips con título que se distinguen del texto, aviso parcial una sola vez; (2) campo vacío y 1001 caracteres → avisos sin llamada a la API; (3) Enter envía y Shift+Enter hace salto de línea (D-4); (4) API sin `GEMINI_API_KEY` → texto `chat_service_unavailable`; (5) API apagada → `chat_connection_failed`; (6) recargar a mitad de respuesta → sin errores en pantalla. En ningún caso aparecen códigos HTTP, rutas ni `[[p:`. Anotar si la consola de `next dev` muestra el aviso de R2 (b).
- [ ] Tabla de Trazabilidad en `hecho`; en `docs/plans/02-web-tooling-base.md`, fila de código `web/app/page.tsx` marcada `reemplazado por @17` y fila de `test_02_ca5_…` marcada `retirado por @17`; commits con prefijo `[@17]`.
- [ ] Aceptación del funcional en local con la wiki demo.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `web/lib/uiTexts.ts` | `MessagesFormatError`, `parseMessagesYaml()` | CA1 | hecho |
| código | `web/lib/uiTexts.ts` | `UI_TEXT_KEYS`, `UiTexts`, `loadUiTexts()` | CA2 CA3 | hecho |
| código | `web/lib/chatSession.ts` | `LocalNotice`, `ChatView`, `deriveView()` | CA4 | hecho |
| código | `web/lib/chatSession.ts` | `outcomeMessage()` | CA5 CA8 | hecho |
| código | `web/lib/chatSession.ts` | `SendResult`, `ChatSession`, `createChatSession()` (`send`, `dispose`) | CA6 CA7 CA8 CA9 CA10 | hecho |
| código | `web/app/ChatScreen.tsx` | `ChatScreen` (componente cliente, `useRef` + `useEffect`, Enter según D-4, clases de Tailwind) | CA11 | hecho |
| código | `web/app/page.tsx` | `Page` (reemplaza el de @02 CA5; lee `messages/es-CL.yaml`, `loadUiTexts`) | CA12 | hecho |
| código | `web/app/layout.tsx` | `import "./globals.css";` (`// @17 CA13`) | CA12 CA13 | hecho |
| config | `web/app/globals.css` | `@import "tailwindcss";` (`/* @17 CA13 */`) | CA13 | hecho |
| config | `web/postcss.config.mjs` | plugin `@tailwindcss/postcss` (`// @17 CA13`) | CA13 | hecho |
| config | `web/types/css.d.ts` | `declare module "*.css";` (`// @17 CA13`) | CA13 | hecho |
| config | `web/package.json` | `devDependencies.tailwindcss` y `devDependencies["@tailwindcss/postcss"]` = `"4.3.5"` (JSON, sin etiqueta) | CA13 | hecho |
| config | `pnpm-lock.yaml` | entradas de Tailwind 4.3.5 (generadas por `pnpm install`) | CA13 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_question_label` | CA3 CA11 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_send_button` | CA3 CA11 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_thinking` | CA3 CA4 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_incomplete_notice` | CA3 CA4 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_question_empty` | CA3 CA4 CA7 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_question_invalid` | CA3 CA5 CA8 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_service_unavailable` | CA3 CA5 CA8 | hecho |
| mensaje | `messages/es-CL.yaml` | `chat_connection_failed` | CA3 CA5 CA8 | hecho |
| mensaje | `messages/es-CL.yaml` | `question_too_long` — existente @12, reutilizada sin cambiar su etiqueta | CA2 CA4 | existente |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca1_parse_messages_yaml` (una por fila, con `line` esperado) | CA1 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca2_load_ui_texts` (a–c) | CA2 | hecho |
| test | `tests/test_17_chat_screen.py` | `test_17_ca3_messages_keys_and_yaml_subset` | CA3 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca4_derive_view` (una por fila; la última son 4 casos) | CA4 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca5_outcome_message` | CA5 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca6_session_send_success` | CA6 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca7_session_local_validation` | CA7 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca8_session_errors_without_codes` (una por fila) | CA8 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca9_session_one_question_at_a_time` (termina con `dispose()`) | CA9 | hecho |
| test | `web/lib/__tests__/test_17_chat_screen.test.ts` | `test_17_ca10_session_dispose_aborts` | CA10 | hecho |
| test | `tests/test_17_chat_screen.py` | `test_17_ca11_chat_screen_component_text` | CA11 | hecho |
| test | `tests/test_17_chat_screen.py` | `test_17_ca12_page_isolation_and_02_ca5_retired` | CA12 | hecho |
| test | `tests/test_17_chat_screen.py` | `test_17_ca13_tailwind_setup` | CA13 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca1_…`: `"tailwindcss"` y `"@tailwindcss/postcss"` en el conjunto de `devDependencies` (`# @17 CA13`) | CA13 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca5_app_shell_is_empty` → retirar | CA12 | hecho |
| plan | `docs/plans/02-web-tooling-base.md` | fila de código `web/app/page.tsx` (`// @02 CA5`) → `reemplazado por @17` | CA12 | hecho |
| plan | `docs/plans/02-web-tooling-base.md` | fila de test `test_02_ca5_…` → `retirado por @17` | CA12 | hecho |

Notas: no hay prompts ni preguntas de eval en este plan. En Vitest cada CA va en `describe("@17 CAx …")` con `it("test_17_caX_…")` y el comentario `// @17 CAx`. `web/package.json` (JSON) no lleva etiqueta: su vínculo vive en esta tabla y en CA13.

## 5. Decisiones y preguntas abiertas
Respuestas y decisiones de la persona (2026-12-03):
- P-a · Textos a la web: **lector propio desde la página de servidor** (opción 1), tal como está en CA1–CA3 y §2. Descartadas: JSON generado en el build y parser YAML como dependencia.
- P-b · Estilos: **Tailwind v4** (`tailwindcss` y `@tailwindcss/postcss` 4.3.5, devDependencies; CA11, CA13, tabla de Dependencias, R4–R6). Descartadas: objetos `style` de React (recomendación previa de spec-creator), CSS plano y módulos CSS. El riesgo de `tsc` con importaciones `.css` sin `next-env.d.ts` se cubre con `web/types/css.d.ts`.
- P-c · Textos: **confirmados "de momento"** (provisorios; los reemplaza el dueño de la KB). Se reutiliza `question_too_long` (@12) para el aviso local de largo; `chat_error` (@12) se muestra tal cual llega en el evento `error`.

  | Clave | Valor (provisorio) |
  | --- | --- |
  | `chat_question_label` | "Tu pregunta" |
  | `chat_send_button` | "Enviar" |
  | `chat_thinking` | "Pensando…" (D7 de @13) |
  | `chat_incomplete_notice` | "La respuesta quedó incompleta." |
  | `chat_question_empty` | "Escribe una pregunta antes de enviar." |
  | `chat_question_invalid` | "No pudimos leer tu pregunta. Revísala e inténtalo de nuevo." |
  | `chat_service_unavailable` | "El asistente no está disponible en este momento." |
  | `chat_connection_failed` | "Se perdió la conexión. Inténtalo de nuevo." |

- P-d · `status`: **sin texto**; solo "Pensando…", igual para `waiting`, `retrieving` y `answering` (CA4). Cierra @12 P5.
- D-1 · Aprobada: "Pensando…" se muestra mientras hay respuesta en curso y no hay nada visible (`segments` vacío): al inicio, tras un `restart` y mientras solo llegó un marcador a medio armar (CA4).
- D-2 · Aprobada: para `partial` y `none` la pantalla no agrega nada; el aviso `partial_notice` y el texto "sin respuesta" ya llegan como `token` desde la API (CA4).
- D-3 · Aprobada: el campo conserva el texto después de enviar y la pantalla no repite la pregunta encima de la respuesta. Sin historial (D6 de @13).
- D-4 · Aprobada: Enter envía y Shift+Enter inserta un salto de línea (`onKeyDown` + `requestSubmit()`); `onSubmit` llama `preventDefault()` (CA11). Respaldo, solo si falla en la prueba manual: Enter solo inserta un salto de línea.

Preguntas abiertas: ninguna. Los textos de P-c quedan en "Pendientes para revisión general con eval" junto a los de @10 y @12.
