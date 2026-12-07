# Plan: @12 · Endpoint POST /chat/stream (SSE)
<!-- Archivo: docs/plans/12-chat-stream-endpoint.md · Plantilla v1.3 -->
Spec: @12 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: el camino mínimo a la demo es gateway (@05) → navegador (@08) / decisión (@10) / respuesta citada (@11) → **`POST /chat/stream`** → web. Las piezas existen como módulos puros, pero nadie las une: `api/main.py` no tiene rutas (@01 CA3 exige hoy `404`) y nadie llama a `LogWriter` (@09). Infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @01, @04, @06, @08, @09, @10, @11 · Toca contratos fijos: **ninguno se modifica**. Este plan **implementa** el contrato SSE (`status`, `token`, `restart`, `sources`, `done`, `error`) y fija el JSON de cada evento (no existía). Usa `retrieve(question, role="tester")` y `coverage ∈ full|partial|none` tal cual. Logs: solo metadatos vía `LogWriter` de @09.
- Alcance (regla de tamaño): el pedido sugerido en @11 ("une retrieve → decide → Answerer → LogWriter, emite SSE, conecta `eval_harness.build_pipeline` y escribe las preguntas de eval") supera ~5 archivos y depende de adaptadores de proveedor que aún no existen (`api/providers/` solo tiene `base.py`). **División aprobada por la persona (P6)**; los planes `@new` quedan registrados aquí y no se crean en este paso:
  - **@12 (este plan)**: orquestación pura `api/chat.py` + ruta en `api/main.py` + claves `chat_error` y `question_too_long` + tests. Solo backend.
  - `@new` aprobado **"Adaptadores de proveedor y armado de la app"**: proveedores reales en `api/providers/`, construir `Gateway` desde `chains.yaml`, pasar el `ChatService` real a `create_app` y definir `access_id` (requiere elegir modelos; ver memoria de modelos referenciales).
  - `@new` aprobado **"Pipeline de eval y preguntas de @10/@11/@12"**: `eval_harness.build_pipeline` sobre `ChatService` y preguntas con `specs: ["10"]`, `["11"]`, `["12"]`.
  - `@new` aprobado **"Chat web con chips de cita"** (ya sugerido en @11): `web/` consume este SSE.
- Retira @01 CA3 (`POST /chat/stream` → `404`), tal como pide el plan @01.
- Puntos marcados **(provisorio)**: decisiones tomadas para destrabar el plan a partir de hallazgos menores del spec-reviewer; se revisan en las pasadas de `/eval-runner` y `/code-reviewer` una vez implementado el chat.

## 1. Historia de usuario (Funcional)
- **Como** tester de la Beta
- **Quiero** escribir una pregunta y ver la respuesta aparecer de a poco, con las páginas que la respaldan, o el aviso de que la base no la cubre
- **Para** probar si la base de conocimiento responde bien, sin esperar la respuesta completa ni ver errores técnicos

### Convenciones para los criterios
- `svc = ChatService(retriever, answerer, catalog, log_writer, clock)`; `evs = list(svc.events(q))`; cada elemento es `ChatEvent(name, data)`. Notación: `status(retrieving)` = `ChatEvent("status", {"stage": "retrieving"})`; `token("x")` = `ChatEvent("token", {"text": "x"})`; `restart` = `ChatEvent("restart", {})`; `sources([...])` = `ChatEvent("sources", {"pages": [...]})`; `done(c)` = `ChatEvent("done", {"coverage": c})`; `error` = `ChatEvent("error", {"message": <texto de chat_error>})`.
- Dobles (en el test, sin red): `StubRetriever` devuelve un `RetrievalResult` fijo o lanza una excepción y cuenta llamadas; `StubAnswerer.stream(q, result, decision)` devuelve un iterable con atributo `outcome` y método `close()` (cuenta llamadas) que entrega `AnswerEvent`s guionados y luego fija `outcome` (o lanza una excepción en el punto guionado); `catalog` es un `MessageCatalog` de @04 cargado desde un YAML sintético en `tmp_path` con `no_answer: "SIN"`, `partial_notice: "PARCIAL"`, `chat_error: "FALLO"`, `question_too_long: "LARGO"`; `log_writer = LogWriter(tmp_path / "logs", now=..., new_id=lambda: "g1")`; `clock` devuelve `10.0` y luego `10.25` (latencia 250 ms).
- Páginas sintéticas: `Page(id="alfa", title="Alfa", path="a/alfa.md", text="TEXTO-ALFA")`, `Page(id="beta", title="Beta", path="b/beta.md", text="TEXTO-BETA")`.

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Entrada inválida y pregunta demasiado larga. Dada la app `create_app(svc)` con `TestClient`, cuando se hace `POST /chat/stream` con:
  - (a) cuerpo que no es JSON, (b) JSON que no es objeto, (c) sin `question`, (d) `question` no `str`, (e) `question` vacía o solo espacios → responde `422` con cuerpo exacto `{"error": "invalid_question"}`;
  - (f) `question` con `len(question) > MAX_QUESTION_CHARS` (= 1000), medido sobre el texto recibido sin recortar, y que no cae en (e) → responde `422` con cuerpo exacto `{"error": "question_too_long", "message": "LARGO"}` (el texto de la clave `question_too_long` del catálogo del servicio);
  
  y en todos los casos el retriever no se llama y no se crea ningún archivo en `logs/`. Claves extra en el objeto se ignoran. Orden de validación: tipo/forma (a–d) → vacía (e) → largo (f); una cadena de 1001 espacios es `invalid_question`. Una pregunta de exactamente 1000 caracteres es válida. El orden frente a la ausencia de servicio lo fija CA9b.
- [ ] CA2 · Respuesta con cobertura completa. Dado un retriever que devuelve `{coverage: "full", pages: (alfa, beta), missing: ()}` y un answerer que emite `token("Uno [[p:alfa]].")` y termina con `outcome = AnswerOutcome("answered", None, ("alfa",), ())`, cuando se consume `svc.events("q")`, entonces `evs == [status(retrieving), status(answering), token("Uno [[p:alfa]]."), sources([{"id": "alfa", "title": "Alfa"}]), done("full")]`. Por HTTP, el mismo caso responde `200`, `Content-Type` empieza con `text/event-stream`, `Cache-Control: no-cache`, y el cuerpo es la concatenación de `format_sse(e)` de esos eventos, donde `format_sse(ChatEvent(n, d)) == f"event: {n}\ndata: {json.dumps(d, ensure_ascii=False, separators=(',', ':'))}\n\n"`.
- [ ] CA3 · Cobertura parcial. Dado `coverage: "partial"`, `pages: (alfa,)`, `missing: ("tema x",)` y un answerer que emite `token("Uno [[p:alfa]].")`, `token("\n\nPARCIAL")` y `outcome` `answered` con `cited=("alfa",)`, cuando se consume, entonces `evs == [status(retrieving), status(answering), token("Uno [[p:alfa]]."), token("\n\nPARCIAL"), sources([{"id": "alfa", "title": "Alfa"}]), done("partial")]`; `gaps.jsonl` tiene exactamente 1 línea con `coverage == "partial"`, `pages == ["a/alfa.md"]`, `missing == ["tema x"]`, `id == "g1"`; y la línea de `traces.jsonl` tiene `gap_id == "g1"`.
- [ ] CA4 · Sin cobertura. Dado `coverage: "none"`, `pages: ()`, `missing: ("tema y",)` y un answerer que emite `token("SIN")` con `outcome` `no_answer`, cuando se consume, entonces `evs == [status(retrieving), token("SIN"), sources([]), done("none")]` (sin `status(answering)`); el answerer recibe una `CoverageDecision` con `decision == "no_answer"` (obtenida con `coverage.decide`, no en `chat.py`); `gaps.jsonl` tiene 1 línea con `coverage == "none"`, `pages == []`, `missing == ["tema y"]`.
- [ ] CA5 · Reinicio y violación de citas. Dado `coverage: "full"`, `pages: (alfa,)` y un answerer que emite `token("Uno [[p:gamma]].")`, `restart`, `token("SIN")` con `outcome = AnswerOutcome("citation_violation", "unknown_page", (), ("gamma",))`, cuando se consume, entonces `evs == [status(retrieving), status(answering), token("Uno [[p:gamma]]."), restart, token("SIN"), sources([]), done("full")]`; la traza tiene `error == "citation_violation"` y `gap_id is None`; `gaps.jsonl` no existe (una violación de citas no registra vacío, P3). Variante: un `restart` del answerer en medio de una respuesta válida se reenvía como `restart` en la misma posición.
- [ ] CA6 · Errores. Dado cada caso de la tabla, cuando se consume, entonces el último evento es exactamente `error` (`{"message": "FALLO"}`), no hay `sources` ni `done`, los eventos previos a la falla se conservan tal cual (sin `restart` agregado), no se escribe en `gaps.jsonl` y la traza tiene `error` igual al código de la tabla:

  | Falla | Dónde | `error` en la traza | `coverage` en la traza |
  | --- | --- | --- | --- |
  | `NavigatorError(r)` | `retrieve` | `"retrieve_" + r` | `None` |
  | `ValueError` | `retrieve` o `decide` | `"invalid_result"` | `None` |
  | `EmptyMessageError` (o subclase) | `decide` | `"message_unavailable"` | `None` |
  | `AnswerError(r)` al crear o a mitad del stream | answerer | `"answer_" + r` | `decision.coverage` |
  | cualquier otra `Exception` | cualquiera | `"internal_error"` | `decision.coverage` si ya hubo decisión; si no, `None` |

  Si el código resultante no calza con `gaplog.ERROR_RE`, se usa `"internal_error"`. Si la falla ocurre a mitad del stream del answerer, se llama `close()` sobre ese stream (si lo tiene) antes de emitir `error`.
- [ ] CA7 · Traza. Dado cualquier flujo de CA2–CA6 y CA8, cuando el iterador termina o se cierra, entonces `traces.jsonl` tiene exactamente 1 línea nueva con `access_id is None` (P2), `question == "q"`, `coverage` = `decision.coverage` (o `None` si no hubo decisión), `pages` = rutas `path` de `result["pages"]` en orden (o `[]`), `missing` = `result["missing"]` (o `[]`), `provider is None`, `latency_ms == 250`, `error` según CA5/CA6/CA8 (o `None`), `gap_id` según CA3/CA4 (o `None`). La línea se escribe antes de emitir el evento final (`done` o `error`). Si `record_gap`/`record_trace` lanza cualquier excepción o devuelve `False`/`None`, la secuencia de eventos es idéntica a la del caso sin falla de log (con `gap_id=None` en la traza si falló `record_gap`).
- [ ] CA8 · Cliente que se desconecta **(provisorio)**. Regla: el vacío (`gaps.jsonl`) solo se registra cuando el flujo llega a su fin normal (paso 7 sin excepción, igual que CA6); una desconexión nunca registra vacío, aunque `decide` ya haya dicho `log_gap=True`. Casos:
  - (a) Dado el caso de CA2, cuando se toma solo el primer evento de `svc.events("q")` y se llama `close()` al generador, entonces el retriever y el answerer no se llaman, `traces.jsonl` tiene 1 línea con `error == "client_disconnected"`, `coverage is None`, `pages == []`, `gap_id is None`, y no se lanza excepción.
  - (b) Dado el caso de CA3 (`partial`, `log_gap=True`), cuando se consume hasta el primer `token` y se llama `close()` al generador, entonces el `close()` del stream del answerer se llama exactamente 1 vez, el answerer no entrega más eventos, `gaps.jsonl` no existe, y la traza tiene `error == "client_disconnected"`, `coverage == "partial"`, `pages == ["a/alfa.md"]`, `gap_id is None`; no se lanza excepción.
  - Solo se prueba a nivel unitario sobre `ChatService.events` (ver R3).
- [ ] CA9 · Arranque.
  - (a) `ChatService(...)` resuelve `chat_error` y `question_too_long` del catálogo al construirse: si una de ellas está vacía o solo espacios lanza `EmptyMessageError`; si una de ellas no existe en el catálogo, la `MissingMessageError` de @04 se propaga sin envolver. En ambos casos no se crea ningún archivo en `logs/`.
  - (b) `create_app()` sin servicio: `POST /chat/stream` con **cualquier** cuerpo (pregunta válida, inválida o demasiado larga) responde `503` con cuerpo exacto `{"error": "chat_unavailable"}` y no crea archivos en `logs/`. La ausencia de servicio se comprueba antes de leer el cuerpo **(provisorio)**.
  - (c) `api.main.app` existe a nivel de módulo y `POST /chat/stream` ya no responde `404` (reemplaza `test_01_ca3_chat_stream_not_implemented`).
  - (d) `messages/es-CL.yaml` contiene la clave `chat_error` con el comentario `# @12 CA6 CA9` y la clave `question_too_long` con el comentario `# @12 CA1 CA9`, ambas con texto no vacío (valores en §2 "Textos").
- [ ] CA10 · Nada se filtra. Dados los casos de CA1–CA6 y CA9b con `missing == ("SECRETO-MISSING",)`, `NavigatorError` y `AnswerError` con `attempts` cuyo proveedor es `"SECRETO-PROV"` y una `RuntimeError("SECRETO-EXC /ruta/abs 403")`, cuando se serializan todos los eventos con `format_sse` (y los cuerpos HTTP de CA1 y CA9b), entonces ningún texto contiene `TEXTO-ALFA`, `TEXTO-BETA`, `a/alfa.md`, `b/beta.md`, `SECRETO-MISSING`, `SECRETO-PROV`, `SECRETO-EXC`, `/ruta/abs`, ni ninguna de estas cadenas **(provisorio: lista cerrada, revisar si @08/@11 agregan razones)**:
  - cada valor de `coverage.CITATION_REASONS` (`empty_answer`, `malformed_marker`, `unknown_page`, `uncited_paragraph`);
  - razones de `NavigatorError` (@08) y `AnswerError` (@11): `gateway_unavailable`, `provider_error`, `prompt_unavailable`, `invalid_reply`;
  - códigos de traza de este plan: `citation_violation`, `client_disconnected`, `internal_error`, `invalid_result`, `message_unavailable`, `retrieve_`, `answer_`.

  `ChatEvent.name` siempre está en `SSE_EVENTS`. (Los códigos `invalid_question`, `question_too_long` y `chat_unavailable` sí aparecen, solo en los cuerpos HTTP de CA1/CA9b.)
- [ ] CA11 · Aislamiento. `api/chat.py` y `api/main.py` no importan SDKs de proveedores ni clientes HTTP (`openai`, `anthropic`, `groq`, `httpx`, `requests`) ni `providers.*` salvo `providers.base`; `api/chat.py` no importa `fastapi` ni `starlette` (verificado con `ast` sobre el código fuente).

### Qué NO debe ocurrir ni revelarse
- [ ] Ningún evento ni cuerpo HTTP lleva texto de páginas de la wiki fuera de lo que el modelo escribió en `token`, ni rutas de archivo, `missing`, razones de error, proveedores, intentos ni mensajes de excepción (CA10; ver memoria "errores sin rutas crudas").
- [ ] `chat.py` no decide responder / "sin respuesta": eso lo hace `coverage.decide` (regla 4 de CLAUDE.md).
- [ ] No hay cuentas, sesiones, historial ni memoria entre preguntas: cada `POST` es independiente.
- [ ] No se escribe en `logs/` fuera de `LogWriter` ni se imprime la pregunta en consola.
- [ ] No se agregan dependencias (se usa `StreamingResponse` de FastAPI/Starlette, ya instalado).
- [ ] Textos al usuario solo desde `messages/es-CL.yaml` (nunca literales en `chat.py` ni `main.py`).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Pregunta cubierta por "Alfa" | `status(retrieving)`, `status(answering)`, tokens con `[[p:alfa]]`, `sources([{id: alfa, title: Alfa}])`, `done(full)` |
| Pregunta sin cobertura | `status(retrieving)`, `token(<mensaje no_answer de messages/es-CL.yaml>)`, `sources([])`, `done(none)` + línea en `gaps.jsonl` |
| Pregunta en blanco | `422 {"error": "invalid_question"}`, sin logs |
| Pregunta de 1001 caracteres | `422 {"error": "question_too_long", "message": <texto de question_too_long>}`, sin logs |
| Los proveedores no responden | eventos previos + `error({"message": <chat_error>})`; traza `retrieve_gateway_unavailable` o `answer_gateway_unavailable` |
| El tester cierra la pestaña a mitad de la respuesta | sin más eventos; traza `client_disconnected`; sin línea en `gaps.jsonl` |
| App sin servicio armado (hoy, sin adaptadores) | `503 {"error": "chat_unavailable"}` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/chat.py` (nuevo, sin FastAPI):
```python
SSE_EVENTS: tuple[str, ...] = ("status", "token", "restart", "sources", "done", "error")
STAGES: tuple[str, ...] = ("retrieving", "answering")
CHAT_ERROR_KEY: str = "chat_error"
QUESTION_TOO_LONG_KEY: str = "question_too_long"
MAX_QUESTION_CHARS: int = gaplog.MAX_QUESTION_CHARS  # 1000

class ChatEvent(NamedTuple):
    name: str     # en SSE_EVENTS
    data: dict    # JSON exacto por evento, ver tabla

class InvalidQuestion(ValueError):
    code: str     # "invalid_question" | "question_too_long"

class Retriever(Protocol):
    def retrieve(self, question: str, role: str = "tester") -> RetrievalResult: ...

class AnswererLike(Protocol):
    def stream(self, question: str, result: RetrievalResult,
               decision: CoverageDecision) -> Iterable[AnswerEvent]: ...  # con .outcome; .close() opcional

def validate_question(question: object) -> str: ...  # devuelve la str o lanza InvalidQuestion (CA1)
def format_sse(event: ChatEvent) -> str: ...          # CA2

class ChatService:
    def __init__(self, retriever: Retriever, answerer: AnswererLike,
                 catalog: MessageLookup, log_writer: LogWriter,
                 clock: Callable[[], float] = time.monotonic) -> None: ...  # CA9a
    too_long_message: str   # texto de question_too_long, resuelto en __init__ (CA1 f)
    def events(self, question: str, access_id: str | None = None) -> Iterator[ChatEvent]: ...
```

| Evento | `data` exacto | Cuándo |
| --- | --- | --- |
| `status` | `{"stage": "retrieving"}` / `{"stage": "answering"}` | al inicio / solo si `decision == "answer"`, antes del primer token. Solo código de etapa, sin texto visible (P5) |
| `token` | `{"text": str}` | cada `AnswerEvent("token", t)` |
| `restart` | `{}` | cada `AnswerEvent("restart", None)` |
| `sources` | `{"pages": [{"id": str, "title": str}, …]}` | una vez, tras el último token; páginas de `result["pages"]` cuyo `id` está en `outcome.cited`, en el orden de `result["pages"]`, sin repetir; `[]` si `outcome.status != "answered"` |
| `done` | `{"coverage": "full" \| "partial" \| "none"}` | último evento si no hubo error (`decision.coverage`) |
| `error` | `{"message": <chat_error resuelto en __init__>}` | último evento si hubo error (CA6) |

Algoritmo de `events` (generador; `try/except/finally` para CA6 y CA8):
1. `t0 = clock()`; emite `status(retrieving)`.
2. `result = retriever.retrieve(question, role="tester")`.
3. `decision = coverage.decide(result, catalog)`.
4. Si `decision.decision == "answer"`, emite `status(answering)`.
5. `stream = answerer.stream(question, result, decision)`; reenvía cada `AnswerEvent` como `token`/`restart`.
6. `outcome = stream.outcome`; calcula `sources`; emite `sources`.
7. Logs (paso único, nunca lanza): si `decision.log_gap` → `record_gap(access_id, question, decision.coverage, paths, missing)`; luego `record_trace(...)` con `latency_ms = int((clock() - t0) * 1000)`, `provider=None`, `error = "citation_violation"` si `outcome.status == "citation_violation"`. `access_id` es siempre `None` en este plan (P2).
8. Emite `done(decision.coverage)`.
- Cualquier `Exception` en 2–6 → `close()` del stream si existe y lo tiene → paso 7 **sin gap** y con el código de CA6 → emite `error`.
- `GeneratorExit` antes del paso 7 (cliente se fue) → `close()` del stream si existe y lo tiene → paso 7 **sin gap** con `error="client_disconnected"` → retorna sin emitir nada (CA8, provisorio).
- `citation_violation` nunca registra gap (P3).

`api/main.py`:
```python
def create_app(service: ChatService | None = None) -> FastAPI: ...
app = create_app()   # @12 CA9: sin servicio real hasta el plan de adaptadores
```
- `POST /chat/stream`, orden fijo **(provisorio)**: (1) si `service is None` → `503 {"error": "chat_unavailable"}` sin leer el cuerpo; (2) cuerpo `{"question": str}` leído a mano (`await request.json()`, sin modelo Pydantic, para controlar el `422`) y `validate_question`; `InvalidQuestion("invalid_question")` → `422 {"error": "invalid_question"}`; `InvalidQuestion("question_too_long")` → `422 {"error": "question_too_long", "message": service.too_long_message}`; (3) válida → `StreamingResponse((format_sse(e) for e in service.events(q)), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})`. `access_id` siempre `None` en este plan (P2).

### Textos (`messages/es-CL.yaml`)
| Clave | Comentario | Valor (dado por la persona) |
| --- | --- | --- |
| `chat_error` | `# @12 CA6 CA9` | `"hubo un error durante tu experiencia"` (provisorio, "de momento"; P1) |
| `question_too_long` | `# @12 CA1 CA9` | `"tope de caracteres superado"` (P4) |

Los tests no fijan el valor exacto de estas claves en `messages/es-CL.yaml` (solo que existen, llevan su comentario y no están vacías), para que el texto pueda cambiar sin tocar tests.

### Archivos a crear / modificar
- `api/chat.py` (nuevo) · `api/main.py` (modificar)
- `messages/es-CL.yaml` (claves `chat_error` y `question_too_long`)
- `tests/test_12_chat_stream.py` (nuevo) · `tests/test_01_api_base.py` (retirar `test_01_ca3_…`)
- `docs/plans/01-api-tooling-base.md` (marcar la fila de @01 CA3 como retirada por @12)

Son 6 archivos, pero dos son ediciones de una línea/fila (`test_01`, plan @01); se mantiene en un solo plan.

### Dependencias
ninguna.

### Casos borde
- `result["pages"]` no vacío pero `coverage == "none"` o al revés → lo corrige/valida `decide` (@10 CA4/CA5); `chat.py` no repite la lógica.
- `outcome` es `None` al terminar el stream sin excepción (doble mal hecho) → `internal_error` (CA6, última fila).
- `cited` con un id que no está en `result["pages"]` → se omite de `sources` (no puede pasar con @11, pero no se confía).
- Pregunta de exactamente 1000 caracteres → válida; 1001 → `422 question_too_long`; 1001 espacios → `422 invalid_question`.
- Error a mitad del stream tras tokens con texto → se emite `error` sin `restart`; el plan web decide cómo mostrarlo (R1).
- Stream del answerer sin método `close()` → se omite la llamada, sin error.

### Fuera de alcance de este ticket
- Adaptadores de proveedor reales, armar `Gateway` desde `chains.yaml`, pasar el servicio real a `create_app` y definir `access_id` → `@new` "Adaptadores de proveedor y armado de la app".
- `eval_harness.build_pipeline` y preguntas de eval `specs: ["10"]`, `["11"]`, `["12"]` → `@new` "Pipeline de eval y preguntas de @10/@11/@12".
- Saber qué proveedor respondió (`provider` en la traza queda `None`) → plan de adaptadores o ticket del gateway.
- Consumir el SSE en `web/`, chips de cita, textos de estado visibles para `status` (P5) → `@new` "Chat web con chips de cita".
- Límite de tasa, CORS, autenticación.

### Riesgos
- R1 · Tokens ya enviados antes de un `error` quedan en el cliente; depende de que el chat web los descarte o los marque.
- R2 · `app = create_app()` responde `503` hasta el plan de adaptadores: la demo no funciona solo con este plan.
- R3 · `StreamingResponse` con un generador **síncrono** se itera en un hilo; al desconectarse el cliente Starlette puede no llamar `close()` sobre el generador, y entonces CA8 no se cumple en HTTP real (no habría traza `client_disconnected` ni `close()` del answerer). CA8 solo se prueba a nivel unitario sobre `ChatService.events`; el comportamiento real se revisa en `/code-reviewer @12` y en la pasada con `/eval-runner` (provisorio).
- R4 · Regla de gaps en desconexión/errores (CA6, CA8): un vacío detectado por `decide` se pierde si el flujo no termina normal. Se eligió por consistencia; la alternativa (registrar el gap siempre que `decide` diga `log_gap`) queda para la revisión general con eval (provisorio).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @12`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @12` (al menos uno por CA, etiquetados `@12 CAx`) — `make test` en verde.
- [ ] `/eval-runner @12`: **no aplica en este plan**. No modifica navigator, coverage, answer, prompts ni gateway, y la eval real no puede correr sin adaptadores ni `build_pipeline` (planes `@new` aprobados). Queda anotado para la revisión general con eval, junto con los puntos provisorios (CA8, CA9b, CA10, R3, R4).
- [ ] `/code-reviewer @12` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; fila de @01 CA3 marcada como retirada en `docs/plans/01-api-tooling-base.md`; commits con prefijo `[@12]`.
- [ ] Aceptación del funcional en el ambiente beta (tras el plan de adaptadores).

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/chat.py` | `SSE_EVENTS`, `STAGES`, `ChatEvent` | CA2 CA10 | planificado |
| código | `api/chat.py` | `validate_question()`, `InvalidQuestion`, `MAX_QUESTION_CHARS` | CA1 | planificado |
| código | `api/chat.py` | `format_sse()` | CA2 | planificado |
| código | `api/chat.py` | `ChatService.__init__()`, `CHAT_ERROR_KEY`, `QUESTION_TOO_LONG_KEY`, `too_long_message` | CA1 CA9 | planificado |
| código | `api/chat.py` | `ChatService.events()` | CA2 CA3 CA4 CA5 CA6 CA7 CA8 CA10 | planificado |
| código | `api/chat.py` | `_error_code()` | CA6 | planificado |
| código | `api/chat.py` | `_write_logs()` | CA3 CA4 CA7 CA8 | planificado |
| código | `api/chat.py` | imports | CA11 | planificado |
| código | `api/main.py` | `create_app()`, `app` | CA9 | planificado |
| endpoint | `api/main.py` | `POST /chat/stream` | CA1 CA2 CA9 CA10 | planificado |
| mensaje | `messages/es-CL.yaml` | `chat_error` | CA6 CA9 | planificado |
| mensaje | `messages/es-CL.yaml` | `question_too_long` | CA1 CA9 | planificado |
| plan | `docs/plans/01-api-tooling-base.md` | fila @01 CA3 → retirada por @12 | CA9 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca1_invalid_question_422` (a–e) | CA1 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca1_question_too_long_message` (f, 1000/1001, 1001 espacios) | CA1 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca2_full_answer_events_and_http` | CA2 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca3_partial_records_gap` | CA3 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca4_no_coverage_no_answer` | CA4 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca5_restart_and_citation_violation` | CA5 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca6_errors_end_with_error_event` (una por fila) | CA6 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca7_single_trace_and_log_failures` | CA7 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca8_client_disconnect_trace` (a, b) | CA8 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca9_startup_and_unconfigured_app` (a–d) | CA9 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca10_nothing_leaks` | CA10 | planificado |
| test | `tests/test_12_chat_stream.py` | `test_12_ca11_import_isolation` | CA11 | planificado |
| test | `tests/test_01_api_base.py` | `test_01_ca3_chat_stream_not_implemented` → retirar | CA9 | planificado |

## 5. Preguntas abiertas
Cerradas (respuestas de la persona, 2026-12-02):
- P1 · Texto de `chat_error`: **"hubo un error durante tu experiencia"** (provisorio, "de momento"). Ver §2 "Textos".
- P2 · `access_id`: **`None` en este plan**; se define en el plan `@new` de adaptadores y armado.
- P3 · `citation_violation`: **no registra vacío** en `gaps.jsonl`; solo se marca en la traza (CA5).
- P4 · Largo máximo: **1000 caracteres**, con mensaje al usuario **"tope de caracteres superado"** (clave `question_too_long`, llega en el cuerpo del `422`; CA1 f).
- P5 · `status`: **solo el código `stage`, sin texto visible** de momento; queda para revisión posterior (plan web).
- P6 · División: **aprobada**. Planes `@new` registrados en §0 (no creados aún).

Abiertas: ninguna. Puntos provisorios a revisar tras implementar (eval-runner / code-reviewer): CA8 y R4 (gaps en desconexión), CA9b (orden 503 antes de validar), CA10 (lista cerrada de razones), R3 (`close()` con generador síncrono).
