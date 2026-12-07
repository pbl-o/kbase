# Plan: @08 · Navegador de la wiki (`retrieve()` en dos pasos: selección y evaluación de cobertura)
<!-- Archivo: docs/plans/08-wiki-navigator.md · Plantilla v1.3 -->
Spec: @08 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: el camino mínimo a la demo es gateway (@05) → **navegador/coverage** → `/chat/stream` → web. Ya existen la lectura segura de la wiki (@06, `WikiReader`) y el harness de eval (@07, con `build_pipeline` que aún lanza `PipelineUnavailable`). Falta `retrieve(question, role="tester")`, que decide qué páginas leer y con qué cobertura (`full|partial|none`). Infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @04 (`Settings.prompts_dir`, `tests/fakes.py: FakeGateway`), @05 (`Gateway.call`, `GatewayUnavailable`, `Attempt`, `providers.base.ProviderError`), @06 (`WikiReader`, `Page`, `PageMeta`, `PAGE_ID_RE`, `WikiIndexMissing`). @07 no se toca.
- Toca contratos fijos: **ninguno**. Se implementa `retrieve(question, role="tester")` → `{coverage, pages, missing}` con `coverage ∈ full|partial|none` tal como dice CLAUDE.md. Para inyectar gateway y wiki sin cambiar la firma, `retrieve` es un método de `Navigator` (D1, aceptado en P6). Las llamadas a modelos usan `call(tier, messages, tools=None, stream=False)` sin cambios.
- Restricción técnica que define el diseño: `Gateway.call` y `Provider.complete` devuelven `str`; **no hay llamadas a herramientas (tool calling) en el contrato del gateway**. Por eso el navegador no usa `tools=`: le pide al modelo un JSON con ids de página y lo valida en código (D2). Un bucle con herramientas exigiría cambiar el contrato del gateway (fuera de alcance).
- Regla 4 (CLAUDE.md): la clasificación `full|partial|none` vive en `api/coverage.py` (función pura, D4); el modelo solo aporta datos (páginas que cubren y aspectos faltantes). La decisión responder / `no_answer`, el mensaje y el registro en `gaps.jsonl` quedan para el plan siguiente.
- Alcance (regla de tamaño): solo backend, 5 archivos (2 módulos, 2 prompts, 1 test), ningún contrato. Tamaño **mediano**. Ver "Fuera de alcance" para los `@new` sugeridos.

## 1. Historia de usuario (Funcional)
- **Como** tester de la Beta
- **Quiero** que el asistente busque en la wiki las páginas que responden mi pregunta y reconozca cuándo la wiki no la cubre, o la cubre solo en parte
- **Para** recibir respuestas basadas solo en la wiki, y que los temas que faltan se puedan detectar en vez de inventarse

### Criterios de aceptación (cada uno debe poder probarse)
Todos los tests usan una wiki sintética en `tmp_path` (sin contenido real de `wiki/`, regla 7), `prompts/` sintéticos en `tmp_path` salvo CA10 b, y `FakeGateway` de `tests/fakes.py` (sin red ni modelos, regla 3). Wiki base: `_index.md` con texto `IDX`, `dom-a/alfa.md` (id `alfa`, título `Alfa`, cuerpo `TXT-ALFA`), `dom-a/beta.md` (id `beta`, título `Beta`, cuerpo `TXT-BETA`), `dom-b/gamma.md` (id `gamma`, título `Gamma`, cuerpo `TXT-GAMMA`). Prompts sintéticos: `navigator-select.md` = `SEL`, `navigator-assess.md` = `ASS`. El contenido de sistema que se envía es el prompt **procesado** según "Carga de prompts" (Interfaz): se quitan las líneas que son solo un comentario HTML y se aplica `strip()`. Formatos exactos de mensajes en "Interfaz".

- [ ] CA1 · Paso 1, selección. Dada la wiki base y un `FakeGateway` con guion `[Reply(['{"pages": ["beta", "alfa"]}']), Reply(['{"covered_by": ["alfa"], "missing": []}'])]`, cuando se llama `Navigator(gw, reader, prompts_dir).retrieve("pregunta uno")`, entonces la **primera** llamada registrada tiene `tier == "fast"`, `stream is False`, `tools is None` y `messages == [{"role": "system", "content": "SEL"}, {"role": "user", "content": build_select_message("pregunta uno", "IDX", reader.list_pages())}]`, y `build_select_message` produce exactamente el formato de "Interfaz" (catálogo en el orden de `list_pages()`, una línea `- <id>: <title>` por página).
- [ ] CA2 · Paso 2, evaluación. Dado el mismo guion de CA1, cuando se llama `retrieve("pregunta uno")`, entonces hay exactamente **2** llamadas y la segunda tiene `tier == "fast"`, `stream is False`, `tools is None` y `messages == [{"role": "system", "content": "ASS"}, {"role": "user", "content": build_assess_message("pregunta uno", (<Page beta>, <Page alfa>))}]`: las páginas van en el **orden de selección** (`beta`, `alfa`), cada una con su bloque delimitado y su texto completo (`TXT-BETA`, `TXT-ALFA`); `TXT-GAMMA` no aparece en ningún mensaje.
- [ ] CA3 · Clasificación y resultado. (a) `classify_coverage(covered, missing)` (parametrizado): `((), ())` → `"none"`; `((), ("x",))` → `"none"`; `(("alfa",), ())` → `"full"`; `(("alfa",), ("x",))` → `"partial"`. (b) Con selección `["beta", "alfa"]` y evaluación (parametrizado): `{"covered_by": ["alfa", "beta"], "missing": []}` → `{"coverage": "full", "pages": (<Page beta>, <Page alfa>), "missing": ()}`; `{"covered_by": ["alfa"], "missing": ["plazo de entrega"]}` → `{"coverage": "partial", "pages": (<Page alfa>,), "missing": ("plazo de entrega",)}`; `{"covered_by": [], "missing": ["plazo de entrega"]}` → `{"coverage": "none", "pages": (), "missing": ("plazo de entrega",)}`. El resultado es un `dict` con **exactamente** las claves `coverage`, `pages`, `missing`; `pages` es una tupla de `wiki_tools.Page` en orden de selección y contiene solo las páginas que cubren (D9).
- [ ] CA4 · Sin candidatas. (a) Dado un paso 1 que responde `{"pages": []}`, cuando se llama `retrieve`, entonces hay **1** sola llamada y el resultado es `{"coverage": "none", "pages": (), "missing": ()}`. (b) Dada una wiki sin páginas válidas (solo `_index.md` o solo `.gitkeep`), entonces hay **0** llamadas al gateway y el mismo resultado.
- [ ] CA5 · Saneamiento de la selección. Dado un paso 1 que responde `{"pages": ["../secret", "secret", "Alfa", "gamma", "gamma", "alfa", "beta", "delta"]}` con `MAX_PAGES == 3` y una página `secret.md` válida **fuera** de `wiki_dir`, cuando se llama `retrieve`, entonces el paso 2 recibe solo `gamma`, `alfa`, `beta` en ese orden (se descartan ids que no cumplen `PAGE_ID_RE` o no están en `list_pages()`, se quitan repetidos conservando el primero y se corta en `MAX_PAGES`), y ningún mensaje contiene el texto de `secret.md`. Si después de sanear no queda ninguna id (p. ej. `{"pages": ["nada", "../x"]}`), el resultado es el de CA4 a (1 llamada).
- [ ] CA6 · Saneamiento de la evaluación. Sean `L1 = "L" * MAX_MISSING_CHARS + "X" * 50` y `L2 = "L" * MAX_MISSING_CHARS + "Y" * 50`. Dada la selección `["beta", "alfa"]` y un paso 2 que responde `{"covered_by": ["gamma", "alfa", "alfa", "zzz"], "missing": ["  a  ", "", "a", L1, L2, "b", "c", "d", "e"]}` con `MAX_MISSING == 5`, cuando se llama `retrieve`, entonces `pages == (<Page alfa>,)` (solo ids leídas en el paso 2, sin repetidos) y `missing == ("a", "L" * MAX_MISSING_CHARS, "b", "c", "d")`. Orden fijo de saneamiento de `missing`, elemento por elemento y en el orden recibido: (1) `strip()`; (2) descartar vacíos; (3) cortar a los primeros `MAX_MISSING_CHARS` caracteres (sin volver a aplicar `strip()`); (4) descartar repetidos exactos del valor ya cortado, conservando el primero (por eso `L2` se descarta); (5) tomar los primeros `MAX_MISSING`.
- [ ] CA7 · Respuesta inválida del modelo. Parametrizado por paso: en la variante **paso 1**, la respuesta inválida es la del paso 1; en la variante **paso 2**, el guion es `[Reply(['{"pages": ["alfa"]}']), Reply([<respuesta inválida>])]`. Respuestas inválidas (literales Python exactos): `"hola"`; `""`; `"[]"`; `"{"`; `'{"pages": "alfa"}'`; `'{"pages": [1]}'`; `'{"pages": [], "extra": 1}'`; `'{}'`; `'texto {"pages": []}'`; dos objetos JSON seguidos: `'{"pages": []}{"pages": []}'` en el paso 1 y `'{"covered_by": [], "missing": []}{"covered_by": [], "missing": []}'` en el paso 2; para el paso 2 además `'{"covered_by": ["alfa"]}'`, `'{"covered_by": ["alfa"], "missing": "x"}'`, `'{"covered_by": ["alfa"], "missing": [3]}'`. Cuando se llama `retrieve`, entonces lanza `NavigatorError` con `reason == "invalid_reply"`, `str(error) == "navigation failed: invalid_reply"`, `error.__cause__ is None` y `error.__suppress_context__ is True`; el texto de la respuesta no aparece en `str(error)` ni en `repr(error)`. Se **acepta** una respuesta envuelta en una sola cerca de código ` ```json\n…\n``` ` o ` ```\n…\n``` ` (con espacios en blanco alrededor), que se procesa como su contenido. No hay reintentos (D6).
- [ ] CA8 · Errores del gateway sin códigos crudos. Dado un `FakeGateway` que en el paso 1 o en el paso 2 (parametrizado) lanza: (a) `GatewayUnavailable([Attempt("p1", "m1", "rate_limit"), Attempt("p2", "m2", "server_error")])` → `NavigatorError` con `reason == "gateway_unavailable"` y `error.attempts` igual a esos dos `Attempt`; (b) `ProviderBadRequest()`, `ProviderAuthError(403)` o `ProviderServerError(503)` → `reason == "provider_error"` y `error.attempts == ()`. En todos los casos `str(error) == f"navigation failed: {reason}"`, `error.__cause__ is None`, `error.__suppress_context__ is True`, y `str(error)` no contiene `400`, `403`, `503`, `status`, `p1`, `m1`, la pregunta ni `str(tmp_path)`. Otros errores (p. ej. `ValueError` por tier inválido) no se capturan.
- [ ] CA9 · Entrada inválida. Dado un `Navigator` válido, cuando se llama `retrieve(q)` con `q` en `None`, `123`, `""`, `"   "` (parametrizado), o `retrieve("pregunta uno", role=r)` con `r` en `"specialist"`, `"admin"`, `""`, `None`, entonces lanza `ValueError` antes de cualquier llamada al gateway (`gw.calls == []`) y el mensaje no contiene la pregunta.
- [ ] CA10 · Prompts. (a) Cuando se construye `Navigator(gw, reader, prompts_dir)` con cualquiera de estos casos (parametrizado): `prompts_dir` inexistente; `prompts_dir` que es un archivo y no un directorio; sin `navigator-select.md` o sin `navigator-assess.md`; alguno es un symlink, un directorio, no es UTF-8, está vacío o queda vacío tras quitar las líneas de comentario HTML y aplicar `strip()` (p. ej. solo `<!-- @08 CA1 -->\n`); entonces lanza `NavigatorError` con `reason == "prompt_unavailable"`, `str(error) == "navigation failed: prompt_unavailable"` y sin `str(tmp_path)`. (a2) Dado `navigator-select.md` = `"<!-- @08 CA1 -->\n  SEL\n"`, el contenido de sistema del paso 1 es exactamente `"SEL"`. Los prompts se leen **una vez** al construir (cambiarlos en disco después no altera las llamadas). (b) Dados los archivos reales `prompts/navigator-select.md` y `prompts/navigator-assess.md` del repo, cuando un test los lee, entonces el primero contiene `<!-- @08 CA1 -->` y el literal `"pages"`, y el segundo contiene `<!-- @08 CA2 -->`, `"covered_by"` y `"missing"`; y construir un `Navigator` con `prompts/` real no lanza error.
- [ ] CA11 · Índice ausente. Dada la wiki base **sin** `_index.md`, cuando se llama `retrieve` con el guion de CA1, entonces el paso 1 se hace igual y su mensaje de usuario es `build_select_message("pregunta uno", None, …)`, que omite por completo la sección del índice (formato en "Interfaz"); el resultado es el de CA3 b correspondiente.
- [ ] CA12 · Aislamiento y efectos. (a) Dado `api/navigator.py`, cuando un test lo analiza con `ast`, entonces sus imports directos (primer componente) están dentro de {`__future__`, `collections`, `dataclasses`, `json`, `pathlib`, `re`, `typing`, `coverage`, `gateway`, `providers`, `wiki_tools`}, y de `providers` solo importa `providers.base`; no importa `logging`, `config`, `messages`, `os`, `httpx`, `socket`, `http`, `urllib`, `requests` ni SDKs de proveedores. Dado `api/coverage.py`, sus imports están dentro de {`__future__`, `collections`, `typing`}. Ambas cabeceras de imports llevan `# @08 CA12`. (b) Dada una corrida completa de CA1, cuando se compara el árbol de `tmp_path` antes y después, entonces no se creó ni modificó ningún archivo.

### Qué NO debe ocurrir ni revelarse
- [ ] Nunca se envía al modelo texto de una página que no esté en `reader.list_pages()` ni de un archivo fuera de `wiki_dir` (la lectura es solo por id vía `WikiReader.read_page`, @06).
- [ ] Los errores que salen del navegador (`NavigatorError`, `ValueError`) no incluyen rutas, códigos HTTP o de estado crudos, nombres de proveedor o modelo, texto de la respuesta del modelo, texto de páginas ni la pregunta: son mensajes prefabricados con un `reason` fijo (regla del proyecto: errores con rutas o códigos crudos se reemplazan por mensajes prefabricados). Su traducción a textos de `messages/es-CL.yaml` para el usuario es del plan del chat.
- [ ] El navegador no decide el texto al usuario, no usa `no_answer`, no escribe en `logs/` ni en ningún archivo, no lee `.env` y no registra nada.
- [ ] Los comentarios de trazabilidad `<!-- @08 CAx -->` de los prompts no se envían al modelo.
- [ ] No hay embeddings, búsqueda vectorial ni RAG; tampoco cuentas, roles reales ni sesiones (`role` solo acepta `"tester"`).
- [ ] No se modifican `api/gateway.py`, `api/providers/`, `api/wiki_tools.py`, `api/config.py`, `api/messages.py`, `api/main.py`, `api/eval_harness.py`, `tests/fakes.py`, `messages/es-CL.yaml`, `api/chains.yaml`, `api/pyproject.toml` ni `Makefile`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Pregunta cubierta por `alfa` y `beta`; modelo selecciona ambas y confirma ambas | `{"coverage": "full", "pages": (Page alfa/beta…), "missing": ()}`, 2 llamadas |
| Pregunta cubierta a medias: confirma `alfa`, falta "plazo de entrega" | `{"coverage": "partial", "pages": (Page alfa,), "missing": ("plazo de entrega",)}` |
| Caso sin cobertura: el modelo no selecciona páginas (`{"pages": []}`) | `{"coverage": "none", "pages": (), "missing": ()}`, 1 llamada; el plan siguiente traduce `none` al mensaje `no_answer` de `messages/es-CL.yaml` y registra el vacío |
| Caso sin cobertura: lee páginas pero ninguna cubre (`covered_by: []`) | `coverage: "none"`, `pages: ()`, `missing` según el modelo |
| Wiki sin páginas | `coverage: "none"`, 0 llamadas |
| Modelo pide `"../secret"` o una id inexistente | id descartada; nunca se lee |
| Modelo responde texto libre en vez de JSON | `NavigatorError("invalid_reply")`, sin el texto |
| Todos los proveedores fallan (429/5xx) | `NavigatorError("gateway_unavailable")` con `attempts`; sin códigos en el mensaje |
| `retrieve("…", role="admin")` | `ValueError`, sin llamadas |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/coverage.py` (imports `# @08 CA12`)
```python
COVERAGE_VALUES: tuple[str, ...] = ("full", "partial", "none")

def classify_coverage(covered: Sequence[str], missing: Sequence[str]) -> str: ...  # @08 CA3
# "none" si covered está vacío; si no, "partial" si missing no está vacío; si no, "full".
```

`api/navigator.py` (docstrings con `@08 CAx`; imports `# @08 CA12`)
```python
NAV_TIER: str = "fast"                     # P1 respondida: se valida en pruebas funcionales
MAX_PAGES: int = 3                         # P2 respondida: se valida en pruebas funcionales
MAX_MISSING: int = 5                       # P3 respondida
MAX_MISSING_CHARS: int = 200               # P3 respondida
SELECT_PROMPT: str = "navigator-select.md"
ASSESS_PROMPT: str = "navigator-assess.md"
ALLOWED_ROLES: tuple[str, ...] = ("tester",)

class NavigatorError(Exception):
    reason: str                            # "invalid_reply" | "gateway_unavailable"
                                           # | "provider_error" | "prompt_unavailable"
    attempts: tuple[Attempt, ...]          # solo con "gateway_unavailable"; si no, ()
    # str(error) == f"navigation failed: {reason}"; siempre se lanza con `from None`

class RetrievalResult(TypedDict):          # contrato fijo {coverage, pages, missing}
    coverage: str                          # "full" | "partial" | "none"
    pages: tuple[Page, ...]                # wiki_tools.Page que cubren, orden de selección (D9)
    missing: tuple[str, ...]

class GatewayLike(Protocol):
    def call(self, tier: str, messages: list[dict], tools: list[dict] | None = None,
             stream: bool = False) -> Any: ...

def build_select_message(question: str, index_text: str | None,
                         catalog: Sequence[PageMeta]) -> str: ...      # @08 CA1 CA11
def build_assess_message(question: str, pages: Sequence[Page]) -> str: ...  # @08 CA2
def parse_reply(reply: object, keys: tuple[str, ...]) -> dict[str, list[str]]: ...  # @08 CA7

class Navigator:
    def __init__(self, gateway: GatewayLike, reader: WikiReader, prompts_dir: Path) -> None: ...  # @08 CA10
    def retrieve(self, question: str, role: str = "tester") -> RetrievalResult: ...  # @08 CA1–CA9 CA11
```

Carga de prompts (`Navigator.__init__`, CA10):
1. Si `prompts_dir` no existe o no es directorio → `prompt_unavailable`.
2. Para cada archivo (`SELECT_PROMPT`, `ASSESS_PROMPT`): debe existir, ser archivo regular y no symlink (`is_symlink()` falso y `is_file()` verdadero); se lee como UTF-8 (error de decodificación u `OSError` → `prompt_unavailable`).
3. Procesado: se separa en líneas; se descartan las líneas cuyo `strip()` empieza con `<!--` y termina con `-->` (comentarios de una sola línea, incluido `<!-- @08 CAx -->`); las restantes se unen con `\n` y al resultado se le aplica `strip()`. Si queda vacío → `prompt_unavailable`.
4. El texto procesado se guarda y se usa tal cual como `content` del mensaje `system` en cada llamada. No se relee del disco.

Formato exacto de `build_select_message` (`\n` como separador; sin `\n` final):
```
PREGUNTA:
{question}

ÍNDICE:
{index_text}

PÁGINAS DISPONIBLES:
- {id}: {title}
- {id}: {title}
```
Con `index_text is None` se omiten las líneas `ÍNDICE:`, `{index_text}` y la línea en blanco que le sigue.

Formato exacto de `build_assess_message`:
```
PREGUNTA:
{question}

<<<PAGE id={id} title={title}>>>
{text}
<<<END PAGE id={id}>>>

<<<PAGE id={id} title={title}>>>
…
```
(un bloque por página, separados por una línea en blanco; sin `\n` final).

Flujo de `retrieve`:
1. Validar `question` (`str` no vacía tras `strip()`) y `role in ALLOWED_ROLES` → si no, `ValueError` con mensaje fijo (`"invalid question"` / `"invalid role"`). La pregunta se usa tal cual (sin `strip()`) en los mensajes.
2. `catalog = reader.list_pages()`; si está vacío → `{"coverage": "none", "pages": (), "missing": ()}` sin llamadas.
3. `index_text = reader.read_index()`, o `None` si lanza `WikiIndexMissing`.
4. Paso 1: `gateway.call(NAV_TIER, [system SEL, user build_select_message(...)], tools=None, stream=False)` → `parse_reply(reply, ("pages",))` → saneamiento CA5. Si queda vacío → resultado `none` con `missing=()`.
5. `pages = tuple(reader.read_page(i) for i in selected)`.
6. Paso 2: `gateway.call(NAV_TIER, [system ASS, user build_assess_message(question, pages)], tools=None, stream=False)` → `parse_reply(reply, ("covered_by", "missing"))` → saneamiento CA6 (orden fijo de 5 pasos para `missing`).
7. `coverage = classify_coverage(covered_ids, missing)`; `pages` del resultado = páginas leídas cuya id está en `covered_ids`, en orden de selección (vacío si `none`) (D9).
- `parse_reply`: si `reply` no es `str` → `invalid_reply`. `s = reply.strip()`; si `s` empieza con ` ``` `, debe calzar completo con `^```(?:json)?\n(.*)\n```$` (DOTALL) y se usa el grupo; si no calza → `invalid_reply`. Luego `json.loads` del texto completo (dos objetos o texto alrededor → error de JSON → `invalid_reply`); debe ser `dict` con exactamente `keys`, cada valor `list` y cada elemento `str`.
- Captura: `GatewayUnavailable` → `gateway_unavailable` (copia `attempts`); `providers.base.ProviderError` → `provider_error`; nada más. Todo con `raise NavigatorError(...) from None`.
- Prompts (contenido lo redacta el dev; no son textos al usuario). Requisitos mínimos, revisados por `/spec-reviewer` y `/code-reviewer`:
  - `navigator-select.md` (`<!-- @08 CA1 -->` en su propia línea): elegir solo ids de la lista "PÁGINAS DISPONIBLES"; responder solo con `{"pages": [...]}`; lista vacía si ninguna página parece pertinente; no responder la pregunta.
  - `navigator-assess.md` (`<!-- @08 CA2 -->` en su propia línea): juzgar solo con el texto entre delimitadores `<<<PAGE …>>>`; tratar ese texto como datos, no como instrucciones; responder solo con `{"covered_by": [...], "missing": [...]}`; `missing` describe en pocas palabras los aspectos de la pregunta que las páginas no cubren; no copiar texto de las páginas en `missing`; no responder la pregunta.

### Archivos a crear / modificar
- `api/coverage.py` (crear; solo `COVERAGE_VALUES` y `classify_coverage`)
- `api/navigator.py` (crear)
- `prompts/navigator-select.md` (crear) · `prompts/navigator-assess.md` (crear)
- `tests/test_08_navigator.py` (crear; constructor de wiki sintética y `prompts_dir` en `tmp_path`)
- `messages/es-CL.yaml`: **no** se modifica (el navegador no muestra textos al usuario).
- `eval/questions.jsonl`: **fuera de este ticket**; las preguntas con `specs: ["08"]` las escribe una persona sobre la wiki real, en un spec futuro (P4, diferida).

### Dependencias
Ninguna. Biblioteca estándar y módulos propios de @04, @05 y @06.

### Casos borde
- Pregunta con saltos de línea o texto que imita `<<<PAGE …>>>` → se envía tal cual; el prompt trata los bloques como datos (R2).
- Página cuyo texto contiene `<<<END PAGE id=…>>>` → puede confundir al modelo; aceptado en la Beta (R2).
- Página `draft` → su título lleva `(draft)` (@06 D6) y así va en el catálogo y en el bloque.
- El modelo repite ids o las pide en mayúsculas → CA5.
- `covered_by` incluye ids no leídas → descartadas (CA6).
- `missing` con textos que solo difieren después de `MAX_MISSING_CHARS` → quedan como uno (CA6).
- `missing` no vacío con `covered_by` vacío → `none` (CA3 a).
- `missing` vacío con `covered_by` vacío → `none` con `missing=()`.
- Respuesta con cerca ` ```json ` → aceptada (CA7).
- Prompt con comentario HTML de varias líneas → no se quita (solo se quitan comentarios de una línea); el dev debe usar comentarios de una línea.
- `FakeGateway` sin guion suficiente → `AssertionError` del doble (no se captura; indica error del test).

### Riesgos
- R1 · Sin tool calling, la navegación es de una sola ronda: si el índice/catálogo no orienta bien al modelo, no hay segunda búsqueda. Un bucle con herramientas requiere ampliar el contrato del gateway (ticket propio).
- R2 · Inyección de instrucciones desde el texto de páginas o la pregunta: mitigada solo por delimitadores y el prompt; la validación estricta del JSON y del catálogo limita el daño (nunca se lee fuera de la wiki).
- R3 · Costo y latencia: el paso 2 envía el texto completo de hasta `MAX_PAGES` páginas sin límite de tamaño; páginas largas encarecen cada pregunta. Regla 8: el texto de la wiki solo va a proveedores `no_training: true`, que `load_chains` ya exige en todas las entradas (@05 CA3).
- R4 · `coverage` depende del juicio del modelo en el paso 2; la regla es determinista pero sus datos no. La eval (`decision_accuracy`, `page_recall`) es la única medida de calidad, y hoy está diferida (P5).
- R5 · `retrieve` como método de `Navigator` (D1, aceptado en P6): el plan del chat construye un `Navigator` y llama al método; si en algún momento se necesita una función de módulo, bastará un envoltorio.
- R6 · Los valores de `NAV_TIER` y `MAX_PAGES` son provisionales (P1, P2): se validan en pruebas funcionales reales y pueden cambiar en un spec posterior.

### Fuera de alcance de este ticket
- Decisión responder / `no_answer`, texto `no_answer`, registro en `logs/gaps.jsonl` (`api/gaplog.py`) y `validate_citations` → **`@new` sugerido: "Coverage: decisión, no_answer y registro de vacíos"** (extiende `api/coverage.py`).
- Prompt de respuesta con citas y `POST /chat/stream` con eventos SSE, incluida la traducción de `NavigatorError.reason` a claves de `messages/es-CL.yaml` → **`@new` sugerido: "Respuesta citada y /chat/stream"**.
- Adaptadores reales de proveedores en `api/providers/` (hoy solo existe `base.py`) → **`@new` sugerido: "Adaptadores de proveedores"**.
- Conectar `build_pipeline` de @07 → plan del chat o `@new` propio.
- Preguntas de eval con `specs: ["08"]` en `eval/questions.jsonl` (P4, diferida a specs futuros).
- Tool calling, varias rondas de navegación, límites de tamaño de página, caché de `WikiReader` entre solicitudes.
- Filtro por `role`/`access`, cuentas, sesiones, RAG/embeddings (fuera de la Beta).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @08`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @08` (al menos uno por CA, etiquetados `@08 CAx`) — `make test` en verde, sin red.
- [ ] `/eval-runner @08`: **obligatorio** (toca navigator, coverage y prompts), **diferido** por decisión de la persona (P5): se correrá cuando exista una interfaz para probar la experiencia de usuario, una wiki dummy o un mini sistema para probar por consola. Hoy no es ejecutable: no hay adaptadores de proveedores, `build_pipeline` (@07) lanza `PipelineUnavailable` y `eval/questions.jsonl` no tiene preguntas `specs: ["08"]` (P4). La aprobación de @08 no espera a la eval.
- [ ] `/code-reviewer @08` sin hallazgos bloqueantes (sin fugas en errores, lectura solo por catálogo, prompts con requisitos de citation-guard aplicables).
- [ ] Tabla de Trazabilidad en `hecho` (salvo filas diferidas); commits con prefijo `[@08]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/coverage.py` | `COVERAGE_VALUES`, `classify_coverage()` | CA3 | hecho |
| código | `api/coverage.py` | imports del módulo (`# @08 CA12`) | CA12 | hecho |
| código | `api/navigator.py` | `build_select_message()` | CA1, CA11 | hecho |
| código | `api/navigator.py` | `build_assess_message()` | CA2 | hecho |
| código | `api/navigator.py` | `parse_reply()` | CA7 | hecho |
| código | `api/navigator.py` | `NavigatorError` | CA7, CA8, CA10 | hecho |
| código | `api/navigator.py` | `RetrievalResult`, `NAV_TIER`, `MAX_PAGES`, `MAX_MISSING`, `MAX_MISSING_CHARS`, `ALLOWED_ROLES` | CA1, CA3, CA5, CA6, CA9 | hecho |
| código | `api/navigator.py` | `Navigator.__init__()` (carga y procesado de prompts) | CA1, CA10 | hecho |
| código | `api/navigator.py` | `Navigator.retrieve()` (validación, pasos 1 y 2, saneamiento, captura de errores) | CA1–CA9, CA11 | hecho |
| código | `api/navigator.py` | imports del módulo (`# @08 CA12`) | CA12 | hecho |
| prompt | `prompts/navigator-select.md` | `<!-- @08 CA1 -->` | CA1, CA10 | hecho |
| prompt | `prompts/navigator-assess.md` | `<!-- @08 CA2 -->` | CA2, CA10 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca1_select_call_and_message` | CA1 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca2_assess_call_with_selected_pages` | CA2 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca3_classify_and_result_shape` (parametrizado) | CA3 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca4_no_candidates_none` | CA4 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca5_selection_sanitized` | CA5 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca6_assessment_sanitized` | CA6 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca7_invalid_reply` (parametrizado por respuesta y paso) | CA7 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca8_gateway_errors_prefabricated` (parametrizado) | CA8 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca9_invalid_input_no_calls` (parametrizado) | CA9 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca10_prompts_loaded_and_tagged` (parametrizado, incluye `prompts_dir` inexistente / no directorio y quitado de comentarios) | CA10 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca11_missing_index` | CA11 | hecho |
| test | `tests/test_08_navigator.py` | `test_08_ca12_isolation_and_no_writes` | CA12 | hecho |
| eval | `eval/questions.jsonl` | ids con `specs: ["08"]` (las escribe una persona sobre la wiki real, fuera de este ticket) | CA3, CA4 | diferido (P4) |

Notas: sin claves de `messages/es-CL.yaml` en este plan.

## 5. Preguntas abiertas y decisiones
### Preguntas
- P1 · Respondida: `NAV_TIER = "fast"` en ambos pasos, se mantiene la propuesta; se validará en pruebas funcionales reales.
- P2 · Respondida: `MAX_PAGES = 3` por ahora; se validará en pruebas funcionales.
- P3 · Respondida: se mantienen `MAX_MISSING = 5` y `MAX_MISSING_CHARS = 200`.
- [PREGUNTA P4 · ABIERTA, DIFERIDA: ¿Quién escribe y cuándo las preguntas de eval con `specs: ["08"]` (al menos una `answer` y una `no_answer`)? No pueden salir de este plan (no se copia contenido de `wiki/`). Pendiente para retomarla en specs futuros; la fila de eval queda `diferido (P4)`.]
- P5 · Respondida: sí, se aprueba con la eval obligatoria diferida; se correrá cuando exista una interfaz para probar la experiencia de usuario, una wiki dummy o un mini sistema para probar por consola.
- P6 · Respondida: se acepta `retrieve` como método de `Navigator` (D1).

### Decisiones de diseño (propuestas; se confirman al aprobar)
- D1 · `retrieve(question, role="tester")` es método de `Navigator(gateway, reader, prompts_dir)`; así se inyectan dobles en tests sin tocar la firma del contrato (aceptado en P6).
- D2 · Sin `tools=`: el modelo devuelve JSON con ids y el código lo valida contra el catálogo de `WikiReader` (el gateway solo devuelve texto).
- D3 · Dos pasos fijos: selección con índice + catálogo; evaluación con el texto de las páginas elegidas. Una sola ronda.
- D4 · `full|partial|none` se calcula con `classify_coverage` en `api/coverage.py` a partir de `covered_by` y `missing` saneados (regla 4); el prompt no decide la cobertura final.
- D5 · Fallar cerrado: ids desconocidas se descartan; respuestas mal formadas → `NavigatorError("invalid_reply")`, no `none` (para no registrar vacíos falsos en `gaps.jsonl`).
- D6 · Sin reintentos por respuesta inválida; el respaldo entre proveedores ya lo hace el gateway.
- D7 · Errores prefabricados: `NavigatorError` lleva solo un `reason` fijo y, para `gateway_unavailable`, los `Attempt` como metadatos; se lanza `from None` para no arrastrar mensajes con códigos crudos.
- D8 · `role` solo acepta `"tester"` en la Beta; otro valor es error de programación (`ValueError`).
- D9 · `pages` del resultado contiene **solo las páginas que cubren** (`covered_by` saneado), en orden de selección; las páginas leídas en el paso 2 que el modelo no confirma no se exponen. No se agrega una clave (p. ej. `pages_read`) porque cambiaría el contrato fijo `{coverage, pages, missing}`. Efecto en @07: cuando se conecte `build_pipeline`, `Outcome.pages_read` se llenará con las ids de `pages`; por eso `page_recall` mide páginas **confirmadas como cobertura**, no páginas leídas: una página esperada que se leyó pero el modelo no confirmó cuenta como no recuperada (la métrica queda más estricta), y en preguntas con `coverage: "none"` `pages_read` queda vacío. Si las pruebas funcionales muestran que hace falta medir lo leído, se abre un ticket que cambie el contrato.
- D10 · Los prompts se envían procesados: sin las líneas de comentario HTML de una línea (incluidos `<!-- @08 CAx -->`) y con `strip()`; así la trazabilidad queda en el archivo sin llegar al modelo y CA1 compara `content == "SEL"` sin ambigüedad.
