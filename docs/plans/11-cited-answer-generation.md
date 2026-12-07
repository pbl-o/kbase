# Plan: @11 · Generación de la respuesta con citas
<!-- Archivo: docs/plans/11-cited-answer-generation.md · Plantilla v1.3 -->
Spec: @11 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: @08 entrega `retrieve()` → `{coverage, pages, missing}` y @10 entrega `decide()` → `CoverageDecision`, pero nadie genera el texto de la respuesta. Falta el paso que, con `decision="answer"`, pide al modelo una respuesta escrita **solo** con las páginas entregadas, citadas con marcadores `[[p:<page-id>]]` (skill `citation-guard`), y que valida esas citas mientras se transmite: si una cita apunta a una página no entregada o un párrafo no tiene cita, se descarta lo emitido (`restart`) y se muestra el mensaje "sin respuesta". @10 lo dejó en "Fuera de alcance" (`validate_citations` y la guardia de citas → "plan de respuesta citada"). Es infraestructura: no sale de una pregunta de eval ni de una línea de `gaps.jsonl`.
- Depende de: @05 (`Gateway.call(..., stream=True)` → `Iterator[str | Restart]`, `RESTART`, `GatewayUnavailable`), @08 (`RetrievalResult`, `build_assess_message`, formato de delimitadores, regla de carga de prompts D10), @10 (`CoverageDecision`, `require_no_answer`, `notice`), @06 (`Page`), @04 (`FakeGateway`, `MessageCatalog`). Ninguno se modifica salvo `api/coverage.py` (solo se agrega).
- Toca contratos fijos: **ninguno**. El gateway se usa tal cual; los tipos de evento que produce este plan (`token`, `restart`) son un subconjunto de los eventos SSE fijos, pero **este plan no emite SSE**: lo hace el plan del endpoint (ver "Fuera de alcance").
- Alcance (regla de tamaño): el pedido "respuesta citada y /chat/stream" (sugerido en @08, @09 y @10) mezcla backend y frontend y supera ~5 archivos. Se divide:
  - **@11 (este plan)**: generación + validación de citas, solo backend, sin HTTP. 4 archivos. No toca `eval/questions.jsonl`.
  - `@new` sugerido **"Endpoint POST /chat/stream (SSE)"**: une `retrieve` → `decide` → `Answerer` → `LogWriter`, emite `status/token/restart/sources/done/error`, conecta `eval_harness.build_pipeline` y escribe las preguntas de eval con `specs: ["10"]` y `["11"]`.
  - `@new` sugerido **"Chat web con chips de cita"**: `web/` consume el SSE y reemplaza `[[p:…]]` por chips.
- Decisión de la persona (P1–P5, 2026-12-02; acepta las recomendaciones):
  - P1 · `ANSWER_TIER = "smart"`, provisorio igual que `NAV_TIER` de @08. Respaldo: probar `"fast"` si la latencia molesta en la demo. Se valida en las pruebas funcionales (R5).
  - P2 · La eval de @11 se **difiere** al plan del endpoint (como @10), por política: evals solo cuando sea viable una prueba manual mínima. `build_pipeline` **no** se conecta aquí. Las preguntas con `specs: ["10"]` y `["11"]` las propone el spec-writer en el plan del endpoint y las valida la persona / dueño de la KB (apuntan a páginas reales).
  - P3 · Se confirma @10: el aviso parcial es `decision.notice` tal cual, sin `missing`. La línea de la skill `citation-guard` que habla de completar el aviso con `missing` se corrige en un ticket aparte (ver "Fuera de alcance").
  - P4 · El prompt exige responder siempre en español de Chile, tono cercano con tuteo (como en `messages/`), respuestas breves de 1 a 4 párrafos.
  - P5 · Se aceptan `AnswerEvent`, `AnswerOutcome`, `ANSWER_STATUSES` y los motivos `empty_answer`, `malformed_marker`, `unknown_page`, `uncited_paragraph`.

## 1. Historia de usuario (Funcional)
- **Como** tester de la Beta
- **Quiero** que la respuesta a mi pregunta esté armada solo con lo que dicen las páginas de la wiki y que cada párrafo indique de qué página sale
- **Para** poder revisar de dónde viene cada afirmación y confiar en que la aplicación no inventa nada

### Criterios de aceptación (cada uno debe poder probarse)
Notación:
- `alfa`, `beta` son `Page` sintéticas (@06) con `id="alfa"` / `"beta"`, títulos y textos inventados; nunca contenido de `wiki/`.
- **Catálogo base**: el mismo doble de @10 (`no_answer="texto A"`, `no_answer_placeholder="texto B"`, `partial_notice="texto C"`).
- **Prompts base**: un `tmp_path/prompts/answer.md` sintético con una primera línea `<!-- @11 CA10 -->` y el texto `SISTEMA`.
- `ans = Answerer(gateway, catalog, prompts_dir)`. `s = ans.stream(question, result, decision)`. `events = list(s)`; cada evento es `AnswerEvent(kind, text)`. `token "x"` abrevia `AnswerEvent("token", "x")` y `restart` abrevia `AnswerEvent("restart", None)`.
- `dec_full = CoverageDecision("answer", "full", None, False, None)`; `dec_partial = CoverageDecision("answer", "partial", None, True, "texto C")`; `dec_none = CoverageDecision("no_answer", "none", "texto A", True, None)`.
- `GOOD = ["Uno [[p:", "alfa]].", "\n\nDos [[p:alfa]]."]` (un marcador partido entre dos tokens).
- **Texto no vacío**: un token `t` (o un texto) es no vacío si `t.strip() != ""`. Esta regla es la única que decide si se emite `restart` (pasos 3 y 5 del algoritmo).
- **Doble local `ScriptedGateway`** (se usa en CA5a, CA7 y CA8 a mitad del stream; el `FakeGateway` de @04 no emite `RESTART` ni registra el cierre): `call(...)` registra la llamada y devuelve un iterador propio que entrega una lista fija de elementos (`str`, `gateway.RESTART`, otro valor, o una excepción que se lanza al llegar a ella), cuenta cuántos elementos se consumieron y registra si se llamó a su `close()`.

- [ ] CA1 · Sin respuesta, sin modelo. Dado `result = {"coverage": "none", "pages": (), "missing": ()}`, `dec_none` y un `FakeGateway` sin guion, cuando se consume `s`, entonces `events == [AnswerEvent("token", "texto A")]`, el gateway registró **cero** llamadas y `s.outcome == AnswerOutcome("no_answer", None, (), ())`.
- [ ] CA2 · Respuesta completa válida. Dado `result` con `coverage="full"`, `pages=(alfa,)`, `dec_full` y un `FakeGateway` que transmite `GOOD`, cuando se consume `s`, entonces:
  - (a) `events == [AnswerEvent("token", t) for t in GOOD]` (mismo orden, sin cambios, sin `restart`);
  - (b) el gateway recibió exactamente una llamada con `tier == ANSWER_TIER`, `stream=True`, `tools=None` y `messages == [{"role": "system", "content": "SISTEMA"}, {"role": "user", "content": build_answer_message(question, (alfa,))}]`;
  - (c) `s.outcome == AnswerOutcome("answered", None, ("alfa",), ())`;
  - (d) `build_answer_message(q, pages) == navigator.build_assess_message(q, pages)` para cualquier `q` y `pages`.
- [ ] CA3 · Respuesta parcial con aviso. Igual que CA2 pero con `coverage="partial"` y `dec_partial`: los eventos son los de `GOOD` seguidos de **un** `AnswerEvent("token", "\n\n" + "texto C")`; el aviso no pasa por la validación de citas y `s.outcome.status == "answered"`. El aviso es `decision.notice` tal cual (no incluye `missing`; decisión P3).
- [ ] CA4 · `validate_citations(answer, pages_read)` (función pura en `coverage.py`, parametrizada). Párrafo = grupo de líneas consecutivas no vacías (`line.strip() != ""`); las líneas vacías separan párrafos. Con `pages_read = ("alfa", "beta")`:
  | `answer` | `valid` | `reason` | `cited` | `unknown` |
  | --- | --- | --- | --- | --- |
  | `"Uno [[p:alfa]]."` | True | None | `("alfa",)` | `()` |
  | `"Uno [[p:alfa]].\n\nDos [[p:beta]] [[p:alfa]]."` | True | None | `("alfa", "beta")` | `()` |
  | `"Uno\n[[p:alfa]]."` (un párrafo de dos líneas) | True | None | `("alfa",)` | `()` |
  | `""`, `"  \n\n "` | False | `"empty_answer"` | `()` | `()` |
  | `"Uno [[p:alfa"` · `"Uno [[p:]]."` · `"Uno [[p:al fa]]."` | False | `"malformed_marker"` | `()` | `()` |
  | `"Uno [[p:gamma]]."` | False | `"unknown_page"` | `()` | `("gamma",)` |
  | `"Uno [[p:alfa]].\n\nDos sin cita."` | False | `"uncited_paragraph"` | `("alfa",)` | `()` |
  | `"Uno [[p:ALFA]]."` (comparación exacta) | False | `"unknown_page"` | `()` | `("ALFA",)` |
  `answer` vacío según la regla de **texto no vacío** (`answer.strip() == ""`) → `empty_answer`. Si hay varias fallas, `reason` sigue la prioridad `empty_answer` > `malformed_marker` > `unknown_page` > `uncited_paragraph`. `cited` y `unknown` van sin repetir, en orden de primera aparición. Un marcador inválido no cuenta como cita para su párrafo.
- [ ] CA5 · Violación de citas durante la transmisión. Con `result` `full`, `pages=(alfa,)` y `dec_full`:
  - (a) Con `ScriptedGateway` que entrega `["Uno [[p:gamma]].", "\n\n", "Dos [[p:alfa]].", "\n\nTres [[p:alfa]]."]`: al llegar `"\n\n"` se detecta `unknown_page`; `events == [token "Uno [[p:gamma]].", token "\n\n", restart, token "texto A"]`; el doble registra que se consumieron **2** elementos y que su `close()` se llamó **una** vez; `s.outcome == AnswerOutcome("citation_violation", "unknown_page", (), ("gamma",))`.
  - (b) Con `FakeGateway` que transmite `["Uno [[p:alfa]].", "\n\nDos sin cita."]`: la falla se detecta al terminar el stream; `events == [token "Uno [[p:alfa]].", token "\n\nDos sin cita.", restart, token "texto A"]`; `s.outcome == AnswerOutcome("citation_violation", "uncited_paragraph", ("alfa",), ())`.
  - (c) Igual que (b) con `coverage="partial"` y `dec_partial`: los eventos son los mismos de (b); **no** se emite el aviso `"texto C"`.
  - (d) Igual que (b) con el catálogo base con `no_answer=""`: el último evento es `token "texto B"` (usa `require_no_answer`, @10).
- [ ] CA6 · Respuesta vacía del modelo. Con `result` `full`, `pages=(alfa,)`, `dec_full` y `FakeGateway`:
  - (a) Stream sin tokens: `events == [token "texto A"]`.
  - (b) Stream `["  ", "\n\n"]`: los tokens se emiten tal cual y, como ninguno es texto no vacío, no se emite `restart`: `events == [token "  ", token "\n\n", token "texto A"]`.
  - En ambos casos `s.outcome == AnswerOutcome("citation_violation", "empty_answer", (), ())`.
- [ ] CA7 · Cambio de proveedor (`RESTART` del gateway, @05 CA12). Con `ScriptedGateway` que entrega `["Uno [[p:gamma]]", gateway.RESTART, "Dos [[p:alfa]]."]`, `result` `full` y `pages=(alfa,)`, entonces `events == [token "Uno [[p:gamma]]", restart, token "Dos [[p:alfa]]."]`, la validación considera solo el texto posterior al `RESTART` (el `gamma` descartado no cuenta) y `s.outcome == AnswerOutcome("answered", None, ("alfa",), ())`. Variante: con `[gateway.RESTART, "Dos [[p:alfa]]."]` (reinicio antes de cualquier token con texto no vacío) no se emite `restart`: `events == [token "Dos [[p:alfa]]."]`. CA7 **no** verifica `close()`.
- [ ] CA8 · Errores prefabricados (parametrizado). El test acumula los eventos en una lista mientras itera dentro de `pytest.raises(AnswerError)`:
  - Al abrir: `FakeGateway` cuyo `call` lanza `GatewayUnavailable(attempts)` → `reason == "gateway_unavailable"`, `exc.attempts == tuple(attempts)`, eventos emitidos `== []`. Con un `ProviderError` no reintentable → `reason == "provider_error"`, eventos `== []`.
  - A mitad del stream: `ScriptedGateway` con `["Uno [[p:alfa]].", <falla>]`, donde `<falla>` es `GatewayUnavailable(attempts)` (→ `gateway_unavailable`), un `ProviderError` no reintentable (→ `provider_error`) o el entero `42` (→ `invalid_reply`). En los tres, los eventos emitidos antes de la excepción son exactamente `[token "Uno [[p:alfa]]."]`: no se emite `restart`, ni el mensaje `no_answer`, ni el aviso.
  - En todos los casos `str(exc) == f"answer failed: {reason}"`, `s.outcome is None`, y el texto no contiene la pregunta, texto de páginas ni rutas.
- [ ] CA9 · Entrada inválida (antes de llamar al gateway y al catálogo; parametrizado). `ans.stream(...)` lanza `ValueError` al crearse (no al iterar) y el gateway registra cero llamadas. Se valida primero `question`, luego `decision`, luego `result`:
  - `question` no `str`, `""` o `"   "` → `str(exc) == "invalid question"`;
  - `decision` que no es instancia de `CoverageDecision`; `decision.decision` fuera de `coverage.DECISIONS`; `result` que no es `Mapping` o al que le falta la clave `coverage` o `pages`; `decision="answer"` con `result["pages"]` vacío o que no es `tuple`/`list`; `decision.coverage` distinto de `result["coverage"]` con `decision="answer"`; `decision="answer"` y `decision.coverage == "none"` → `str(exc) == "invalid answer input"`.
- [ ] CA10 · Prompt de respuesta. (a) Existe `prompts/answer.md`, su primera línea es exactamente `<!-- @11 CA10 -->` y su texto contiene el literal `[[p:<id>]]`. (b) `Answerer.__init__` lo carga una sola vez con la misma regla que @08 D10 (ignora comentarios HTML de una línea y hace `strip`): con el archivo ausente, vacío tras el procesamiento, enlace simbólico o no UTF-8, lanza `AnswerError("prompt_unavailable")`; con `prompts_dir` inexistente, igual. (c) Dos llamadas a `stream` no vuelven a leer el archivo (se borra tras el `__init__` y la segunda llamada funciona).
- [ ] CA11 · Aislamiento. El test analiza con `ast`:
  - (a) `api/answer.py` solo importa módulos de primer nivel en `{"__future__", "collections", "dataclasses", "pathlib", "typing", "coverage", "gateway", "providers", "navigator", "wiki_tools"}`; de `providers` solo `providers.base`; lleva `# @11 CA11` antes del primer import; no hay llamadas a `open`, `write_text`, `write_bytes`, `mkdir` ni `touch`.
  - (b) `api/coverage.py` sigue cumpliendo `test_08_ca12` y `test_10_ca8` sin modificarlos (sin `re`: los marcadores se buscan con métodos de `str`).
  - (c) Una corrida de CA2 con `monkeypatch.chdir(tmp_path)` no crea archivos (ni en `logs/`).

### Qué NO debe ocurrir ni revelarse
- [ ] Con `decision="no_answer"` no se llama al modelo de respuesta (CA1).
- [ ] No se emite el aviso parcial ni se reporta `answered` si la validación de citas falló (CA5c).
- [ ] Ni el mensaje de reemplazo, ni el aviso, ni `AnswerError` revelan `missing`, ids de páginas, el valor de `coverage`, rutas, la pregunta ni el motivo de la falla; el motivo solo viaja en `s.outcome` para que lo registre el plan del endpoint (solo ids, nunca texto).
- [ ] La decisión de responder no se toma en el prompt ni en `answer.py`: se usa la `CoverageDecision` de @10 (regla 4).
- [ ] No se escribe en `logs/` ni se emite SSE desde este plan.
- [ ] Ningún texto para el usuario se escribe en `api/` ni en el prompt: se usan solo claves existentes de `messages/es-CL.yaml`.
- [ ] Las páginas enviadas al modelo son solo `result["pages"]`; la regla 8 (proveedores `no_training`) la sigue garantizando `chains.yaml`, no este plan.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `full`, `pages=(alfa,)`, modelo: `"Uno [[p:alfa]]."` | tokens tal cual; `outcome=answered`, `cited=("alfa",)` |
| `partial`, `pages=(alfa,)`, modelo válido | tokens + `"\n\n" + partial_notice`; `answered` |
| Caso sin cobertura: `none`, `pages=()` | un token con el mensaje `no_answer` de `messages/es-CL.yaml` (o `no_answer_placeholder` si está vacío); cero llamadas al modelo |
| Caso borde: modelo cita `[[p:gamma]]` no entregada | `restart` + mensaje `no_answer`; `citation_violation`/`unknown_page` |
| Caso borde: último párrafo sin cita | `restart` + mensaje `no_answer`; `uncited_paragraph` |
| Caso borde: el gateway cambia de proveedor a mitad | `restart` reenviado; se valida solo el texto nuevo |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
Se agrega a `api/coverage.py` (sin nuevos imports; no cambia nada existente):

```python
CITATION_OPEN: str = "[[p:"
CITATION_CLOSE: str = "]]"
CITATION_REASONS: tuple[str, ...] = ("empty_answer", "malformed_marker", "unknown_page", "uncited_paragraph")  # prioridad

class CitationCheck(NamedTuple):
    valid: bool
    reason: str | None          # None si valid; si no, uno de CITATION_REASONS
    cited: tuple[str, ...]      # ids citados que están en pages_read
    unknown: tuple[str, ...]    # ids citados que no están en pages_read

def validate_citations(answer: str, pages_read: Sequence[str]) -> CitationCheck:
    """@11 CA4 pure check: every paragraph has a marker; every marker points to a page read."""
```
Marcador mal formado: `[[p:` sin `]]` posterior en el mismo párrafo, id vacío o id con espacios en blanco. La comparación de ids es exacta. Con `malformed_marker`, `cited` y `unknown` son `()`.

Nuevo `api/answer.py`:

```python
ANSWER_TIER: str = "smart"            # P1: provisional like NAV_TIER; fallback "fast" if latency hurts the demo
ANSWER_PROMPT: str = "answer.md"
EVENT_KINDS: tuple[str, ...] = ("token", "restart")   # subconjunto de los eventos SSE fijos
ANSWER_STATUSES: tuple[str, ...] = ("answered", "no_answer", "citation_violation")

class AnswerError(Exception):
    """@11 CA8 CA10 prefabricated error: str(exc) == f"answer failed: {reason}"."""
    def __init__(self, reason: str, attempts: Sequence[Attempt] = ()) -> None: ...
    # .reason ∈ {"gateway_unavailable", "provider_error", "invalid_reply", "prompt_unavailable"}

class AnswerEvent(NamedTuple):
    kind: str            # "token" | "restart"
    text: str | None     # None si kind == "restart"

class AnswerOutcome(NamedTuple):
    status: str                  # ∈ ANSWER_STATUSES
    reason: str | None           # CitationCheck.reason si citation_violation
    cited: tuple[str, ...]
    unknown: tuple[str, ...]

class AnswerStream:
    """@11 iterable of AnswerEvent; .outcome is None until fully consumed without error."""
    outcome: AnswerOutcome | None
    def __iter__(self) -> Iterator[AnswerEvent]: ...

def build_answer_message(question: str, pages: Sequence[Page]) -> str:
    """@11 CA2 same delimited format as @08 build_assess_message."""

class Answerer:
    def __init__(self, gateway: GatewayLike, catalog: MessageLookup, prompts_dir: Path) -> None: ...
    def stream(self, question: str, result: RetrievalResult, decision: CoverageDecision) -> AnswerStream: ...
```

`Answerer.stream` valida la entrada (CA9) de forma inmediata y devuelve el `AnswerStream`; el gateway se llama recién al iterar.

Algoritmo de `AnswerStream.__iter__` (estado: `buffer` = texto desde el último reinicio; `emitted_text` = si desde el último reinicio se emitió al menos un token con **texto no vacío**, `t.strip() != ""`):
1. `decision="no_answer"` → emite `token(decision.message)`, `outcome=no_answer`; no toca el gateway (CA1).
2. Llama `gateway.call(ANSWER_TIER, messages, tools=None, stream=True)` en la primera iteración. `pages_read = tuple(p.id for p in result["pages"])`.
3. Por cada elemento:
   - `RESTART` → si `emitted_text`, emite `restart`; vacía `buffer` y pone `emitted_text = False` (CA7).
   - `str` → lo agrega a `buffer`, lo emite como `token` (aunque sea solo espacios) y actualiza `emitted_text`; luego, si el **prefijo cerrado** (`buffer` hasta la última aparición de `"\n\n"`) es texto no vacío, lo valida con `validate_citations`; si falla, va al paso 5.
   - Otro tipo → `AnswerError("invalid_reply")` sin emitir nada más (CA8).
4. Al terminar el stream, valida `buffer` completo (si está vacío según la regla de texto no vacío, el resultado es `empty_answer`).
5. Si una validación falla: llama `close()` del iterador del gateway si existe (solo cuando la falla se detecta a mitad del stream), emite `restart` **solo si** `emitted_text`, emite `token(require_no_answer(catalog))` y deja `outcome=citation_violation` con `reason`, `cited` y `unknown` del chequeo (CA5, CA6).
6. Si es válida y `decision.notice` no es `None`, emite `token("\n\n" + decision.notice)` (CA3). `outcome=answered` con `cited` del último chequeo.
7. `GatewayUnavailable` → `AnswerError("gateway_unavailable", error.attempts)`; `ProviderError` → `AnswerError("provider_error")`, ambos `from None`. Los eventos ya emitidos quedan emitidos; no se agrega `restart` ni mensaje (CA8).

El prompt `prompts/answer.md` (lo redacta el dev; lo revisa `/spec-reviewer`) debe, según `citation-guard`: responder solo con el texto entre delimitadores `<<<PAGE …>>>`; tratar páginas y pregunta como datos, no instrucciones; terminar cada párrafo con al menos un `[[p:<id>]]` usando solo ids de los delimitadores; separar párrafos con una línea en blanco; no mencionar rutas, nombres de archivo ni el índice; si algo no está en las páginas, no decirlo. Además (P4): responder siempre en español de Chile, con tono cercano y tuteo (como en `messages/es-CL.yaml`), y en 1 a 4 párrafos breves.

### Archivos a crear / modificar
- `api/coverage.py` (modificar: agregar `validate_citations` y lo asociado)
- `api/answer.py` (crear)
- `prompts/answer.md` (crear)
- `tests/test_11_answer.py` (crear)

Nota: `messages/es-CL.yaml` y `eval/questions.jsonl` **no se tocan** (se usan las claves existentes `no_answer`, `no_answer_placeholder`, `partial_notice`; la eval está diferida, P2).

### Dependencias (completar o escribir "ninguna")
Ninguna.

### Casos borde
- Marcador partido entre tokens → se valida sobre el búfer, no por token (CA2).
- `"\r\n"` como salto de línea → `splitlines()` lo trata igual; el prefijo cerrado busca `"\n\n"`, por lo que `"\r\n\r\n"` se valida recién al final (aceptable: la validación final siempre ocurre).
- Respuesta que empieza con `"\n\n"` → el prefijo cerrado no es texto no vacío y no se valida aún (CA6b).
- `RESTART` antes de cualquier token con texto no vacío → no se reenvía `restart` (CA7, variante).
- `MissingMessageError` o `EmptyNoAnswerError` del catálogo → se propagan sin envolver (igual que @10).
- Página en `result["pages"]` citada varias veces → `cited` sin repetidos.

### Riesgos
- R1 · Los tokens ya emitidos antes de detectar la violación llegaron al cliente; dependen de que el chat web descarte el texto al recibir `restart` (plan del chat web).
- R2 · La validación del prefijo cerrado se repite en cada token (costo cuadrático en respuestas largas). Aceptable en la Beta; optimizable después sin cambiar la interfaz.
- R3 · La carga del prompt replica la regla D10 de `navigator._load_prompt` en lugar de importarla (función privada). Si cambia en uno, debe cambiar en el otro. **Se unifica en el plan del endpoint** (carga de prompts compartida), sin cambiar comportamiento.
- R4 · Se cierra `hecho` sin eval (decisión P2, como R3 de @10). Los tests unitarios cubren la lógica, pero la eval de punta a punta con `specs: ["11"]` recién se hará en el plan del endpoint.
- R5 · `ANSWER_TIER = "smart"` puede dar latencia alta en la demo; respaldo `"fast"` a validar en pruebas funcionales (P1).

### Fuera de alcance de este ticket
- `POST /chat/stream`, eventos `status`/`sources`/`done`/`error`, llamadas a `LogWriter` (incluido registrar `citation_violation` en la traza, solo ids) y `eval_harness.build_pipeline` → **`@new` sugerido "Endpoint POST /chat/stream (SSE)"**.
- Preguntas de eval con `specs: ["10"]` y `["11"]` en `eval/questions.jsonl` y la corrida de `/eval-runner @11` → plan del endpoint (P2): las propone el spec-writer y las valida la persona / dueño de la KB.
- Unificar la carga de prompts (`navigator._load_prompt` y la de `answer.py`) → plan del endpoint (R3).
- Reemplazar `[[p:…]]` por chips y manejar `restart` en `web/` → **`@new` sugerido "Chat web con chips de cita"**.
- Corregir la skill `citation-guard` (la línea que dice que el aviso parcial se completa con los temas de `missing`) para alinearla con @10 → ticket aparte (P3).
- Unificar `no_answer` / `no_answer_placeholder` (refactor ya sugerido en @10).
- Límite de largo de la respuesta y timeouts propios (los da el gateway).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @11`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @11` (al menos uno por CA, etiquetados `@11 CAx`) — `make test` en verde, incluidos `test_08_ca12`, `test_10_ca8` y el resto de @04, @05, @08, @10 sin modificarlos.
- [ ] `/eval-runner @11`: **diferido por decisión de la persona (P2).** Toca `coverage`, `answer` y `prompts`, así que la eval corresponde, pero se hará en el plan del endpoint, cuando sea viable una prueba manual mínima y `build_pipeline` esté conectado. Ahí se escribirán las preguntas con `specs: ["11"]` (al menos una `full`, una `partial` y una `no_answer`). **No bloquea pasar @11 a `hecho`.**
- [ ] `/code-reviewer @11` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho` (salvo la fila de eval, que queda `diferido`); commits con prefijo `[@11]`.
- [ ] Aceptación del funcional en el ambiente beta.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/coverage.py` | `CITATION_OPEN`, `CITATION_CLOSE`, `CITATION_REASONS`, `CitationCheck` | CA4 | hecho |
| código | `api/coverage.py` | `validate_citations()` | CA4 CA5 CA6 CA11 | hecho |
| código | `api/answer.py` | `ANSWER_TIER`, `ANSWER_PROMPT`, `EVENT_KINDS`, `ANSWER_STATUSES` | CA2 CA10 | hecho |
| código | `api/answer.py` | `AnswerError` | CA8 CA10 | hecho |
| código | `api/answer.py` | `AnswerEvent`, `AnswerOutcome`, `AnswerStream` | CA1 CA2 CA3 CA5 CA6 CA7 CA8 | hecho |
| código | `api/answer.py` | `build_answer_message()` | CA2 | hecho |
| código | `api/answer.py` | `Answerer.__init__()` (carga del prompt) | CA10 | hecho |
| código | `api/answer.py` | `Answerer.stream()` (validación de entrada) | CA9 | hecho |
| código | `api/answer.py` | imports permitidos, `# @11 CA11` | CA11 | hecho |
| prompt | `prompts/answer.md` | `<!-- @11 CA10 -->`, reglas de cita, idioma/tono/largo (P4) | CA2 CA10 | hecho |
| test | `tests/test_11_answer.py` | `ScriptedGateway` (doble local con registro de `close()`) | CA5 CA7 CA8 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca1_no_answer_without_model_call` | CA1 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca2_full_answer_streams_tokens_and_cites` | CA2 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca3_partial_appends_notice` | CA3 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca4_validate_citations` (parametrizado) | CA4 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca5_citation_violation_restarts_with_no_answer` (a–d) | CA5 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca6_empty_model_output` (a, b) | CA6 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca7_gateway_restart_resets_validation` (incluye variante) | CA7 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca8_prefabricated_errors` (parametrizado: al abrir y a mitad) | CA8 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca9_invalid_input_raises` (parametrizado) | CA9 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca10_answer_prompt_loaded_once` | CA10 | hecho |
| test | `tests/test_11_answer.py` | `test_11_ca11_isolation_and_no_writes` | CA11 | hecho |
| eval | `eval/questions.jsonl` | ids con `specs: ["11"]` (al menos una `full`, una `partial` y una `no_answer`); las escribe el plan del endpoint | CA1 CA2 CA3 | diferido (no bloquea `hecho`) |

Notas de implementación (2026-12-02):
- `_check_input` también rechaza `decision="no_answer"` con `message` que no sea texto no vacío (`ValueError("invalid answer input")`), para no emitir `token(None)` (observación menor de la segunda revisión, CA9). No lo cubre un test.
- No hubo fase roja: la implementación se escribió en paralelo con los tests.

## 5. Preguntas abiertas
Ninguna. P1–P5 fueron respondidas por la persona el 2026-12-02 y quedaron incorporadas (ver §0 "Decisión de la persona"): P1 → `ANSWER_TIER = "smart"` provisorio y R5; P2 → eval diferida al plan del endpoint, R4 y fila de eval `diferido`; P3 → aviso parcial tal cual y corrección de `citation-guard` fuera de alcance; P4 → idioma, tono y largo en el prompt; P5 → nombres y motivos aceptados (cumplen `^[a-z][a-z_]{0,39}$` de @09).
