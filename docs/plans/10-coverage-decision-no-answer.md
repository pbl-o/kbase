# Plan: @10 · Decisión de cobertura y mensaje "sin respuesta"
<!-- Archivo: docs/plans/10-coverage-decision-no-answer.md · Plantilla v1.3 -->
Spec: @10 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: @08 entrega `retrieve()` → `{coverage, pages, missing}` y la clasificación `classify_coverage` en `api/coverage.py`, pero dejó fuera la decisión de responder o mostrar "sin respuesta" (@08 "Fuera de alcance", `@new` sugerido "Coverage: decisión, no_answer y registro de vacíos"). @09 entrega el escritor de `logs/gaps.jsonl` (`LogWriter.record_gap`, `GAP_COVERAGE = ("partial", "none")`), pero no decide cuándo se llama. Falta una función, en un solo lugar y sin modelo (regla 4 de CLAUDE.md), que traduzca la cobertura en tres cosas: si se responde o no, qué texto de `messages/es-CL.yaml` se muestra ("sin respuesta" o aviso de respuesta parcial) y si hay que registrar el vacío. Es infraestructura: no sale de una pregunta de eval ni de una línea de `gaps.jsonl`.
- Depende de: @04 (`MessageCatalog.get`, `MissingMessageError`, clave `no_answer` y `test_04_ca7`, **sin cambios**), @08 (`RetrievalResult`, `COVERAGE_VALUES`, `classify_coverage`, sin cambios), @09 (`GAP_COVERAGE`, solo como referencia en un test de consistencia) y @07 (`eval_harness.DECISIONS = ("answer", "no_answer")`, solo como referencia en un test).
- Toca contratos fijos: **ninguno**. Usa `coverage ∈ full|partial|none` tal como está y no cambia `retrieve`, el gateway, los eventos SSE ni el formato de los logs.
- Decisión de la persona (P1–P3): la clave `no_answer: ''` de @04 **no se modifica**. Se agrega una clave alternativa `no_answer_placeholder` con el texto provisorio. Fusionar ambas claves en una sola queda como **refactor de una etapa posterior** (ver "Fuera de alcance").
- Alcance (regla de tamaño): solo backend y 3 archivos (`api/coverage.py` y `messages/es-CL.yaml` modificados, 1 test nuevo). Tamaño **chico**.

## 1. Historia de usuario (Funcional)
- **Como** tester de la Beta
- **Quiero** que, cuando la wiki no tenga información sobre mi pregunta, la aplicación me muestre siempre el mismo mensaje de "sin respuesta" en vez de inventar algo, y que me avise cuando la respuesta cubra solo una parte de lo que pregunté
- **Para** confiar en que todo lo que la aplicación responde viene de la wiki, y que lo que falta quede anotado para que los especialistas lo completen

### Criterios de aceptación (cada uno debe poder probarse)
Notación:
- `result` es un dict sintético con la forma de `RetrievalResult` (@08). `pages` es una tupla de objetos de prueba (bastan sentinelas `p1`, `p2`): la función solo revisa su tipo y si está vacía.
- **Catálogo base**: un doble con `get(key) -> str` que registra cada clave pedida y devuelve `{"no_answer": "texto A", "no_answer_placeholder": "texto B", "partial_notice": "texto C"}`. Si se le pide una clave que no existe, lanza `messages.MissingMessageError`. Puede reemplazarse por un `MessageCatalog` cargado desde un YAML sintético en `tmp_path` con esas mismas tres claves. Cuando un CA dice "catálogo base con X = …", solo cambia esa clave.

- [ ] CA1 · Cobertura completa. Dado `result = {"coverage": "full", "pages": (p1,), "missing": ()}` y el catálogo base, cuando se llama `decide(result, catalog)`, entonces devuelve `CoverageDecision(decision="answer", coverage="full", message=None, log_gap=False, notice=None)` y el catálogo no recibió ninguna llamada a `get`.
- [ ] CA2 · Cobertura parcial con aviso. Dado `result = {"coverage": "partial", "pages": (p1, p2), "missing": ("aspecto uno",)}` y el catálogo base, cuando se llama `decide(result, catalog)`, entonces devuelve `CoverageDecision(decision="answer", coverage="partial", message=None, log_gap=True, notice="texto C")`. El catálogo recibió exactamente una llamada, `get("partial_notice")`, y `notice` es ese valor tal cual: no se recorta, no se interpola y no incluye `missing` ni páginas.
- [ ] CA3 · Sin cobertura. (a) Dado `result = {"coverage": "none", "pages": (), "missing": ()}` y el catálogo base, cuando se llama `decide(result, catalog)`, entonces devuelve `CoverageDecision(decision="no_answer", coverage="none", message="texto A", log_gap=True, notice=None)` y el catálogo no recibió `get("no_answer_placeholder")` ni `get("partial_notice")`. (b) Con el catálogo base con `no_answer = ""`, la misma llamada devuelve `message="texto B"`. En ambos casos `message` es el valor exacto del catálogo: no se recorta, no se interpola y no incluye `missing` ni páginas.
- [ ] CA4 · Nunca responder sin páginas. Dado `coverage` en `("full", "partial")` (parametrizado) con `pages=()` (y también `pages=[]`), `missing` igual a `()` o a `("aspecto uno",)` y el catálogo base, cuando se llama `decide`, entonces devuelve `CoverageDecision(decision="no_answer", coverage="none", message="texto A", log_gap=True, notice=None)` y el catálogo no recibió `get("partial_notice")`. Así queda registrado el vacío para dar contexto a quien corrija la wiki (P6).
- [ ] CA5 · Entrada inválida. Cuando se llama `decide(result, catalog)` con el catálogo base y alguno de estos `result` (parametrizado), entonces lanza `ValueError` y `str(exc) == "invalid retrieval result"`, y el catálogo no recibió ninguna llamada:
  - `coverage` igual a `"FULL"`, `"otro"`, `""`, `None` o `1`, con `pages=(p1,)`;
  - sin la clave `coverage`, o sin la clave `pages`;
  - `pages` igual a `None`, `5`, `"p1"` o `{p1}` (cualquier valor que no sea `tuple` ni `list`), con `coverage="full"`;
  - `result` que no es un `Mapping` (por ejemplo `None` o una lista).
- [ ] CA6 · Textos vacíos en el catálogo. "Vacío" significa `""`, `"   "` o `"\n"` (parametrizado). Un YAML con `null` cuenta como `""`, porque @04 lo carga así.
  - (a) Con `no_answer` vacío y `no_answer_placeholder` vacío, `require_no_answer(catalog)` lanza `EmptyNoAnswerError`.
  - (b) Con `no_answer` vacío y `no_answer_placeholder = "texto B"`, `require_no_answer(catalog) == "texto B"`.
  - (c) Con `no_answer = "texto A"`, `require_no_answer(catalog) == "texto A"` y el catálogo recibió solo `get("no_answer")`. Un catálogo **sin** la clave `no_answer_placeholder` también funciona.
  - (d) Con el catálogo de (a), `decide` con `coverage="none"` lanza `EmptyNoAnswerError`.
  - (e) Con el catálogo de (a), `decide` con `coverage="full"` y páginas no lanza nada.
  - (f) Con `partial_notice` vacío, `decide` con `coverage="partial"` y páginas lanza `EmptyMessageError`, y `require_partial_notice(catalog)` también la lanza. Con `partial_notice = "texto C"`, `require_partial_notice(catalog) == "texto C"`.
  - (g) `issubclass(EmptyNoAnswerError, EmptyMessageError)`. Los textos de ambas excepciones no incluyen rutas de archivos ni texto del catálogo.
- [ ] CA7 · Consistencia con @07 y @09. `coverage.DECISIONS == ("answer", "no_answer") == eval_harness.DECISIONS`. Además, el conjunto de valores `c` de `COVERAGE_VALUES` para los que `decide` devuelve `log_gap=True` es igual a `set(gaplog.GAP_COVERAGE)`. Para esa comparación, `decide` recibe el catálogo base y `pages=(p1,)` cuando `c != "none"`.
- [ ] CA8 · Decisión pura. El test analiza `api/coverage.py` con `ast` y comprueba lo siguiente:
  - (a) Cada `import X` / `from X import …` tiene un módulo de primer nivel que está en `sys.stdlib_module_names`, o es `__future__`. No hay imports relativos (`level > 0`).
  - (b) No se importan `pathlib`, `os`, `io`, `shutil`, `tempfile`, `logging`, `subprocess`, `socket`, `urllib` ni `http`. Tampoco se importan `gateway`, `providers`, `navigator`, `gaplog`, `messages`, `main` ni `config`, ni SDKs de proveedores; esto ya queda cubierto por (a), pero se verifica por nombre.
  - (c) No hay ninguna llamada (`ast.Call`) a la función `open`, ni a un atributo llamado `open`, `write_text`, `write_bytes`, `mkdir` o `touch`.
  - (d) Al ejecutar CA1–CA4 con `tmp_path` como directorio de trabajo (`monkeypatch.chdir`), no se crea ningún archivo.
  - (e) `classify_coverage` y `COVERAGE_VALUES` no cambian, y los tests de @08 siguen en verde.
- [ ] CA9 · Textos reales disponibles. Dado el archivo real `messages/es-CL.yaml`, cargado con `load_messages(load_settings({}).messages_path)`:
  - (a) `require_no_answer(catalog)` devuelve un texto no vacío. Hoy es el valor de `no_answer_placeholder`, porque `no_answer` sigue en `''`.
  - (b) `require_partial_notice(catalog)` devuelve un texto no vacío.
  - (c) En el archivo crudo, la línea anterior a `no_answer_placeholder:` es exactamente `# @10 CA9`, y la anterior a `partial_notice:` es exactamente `# @10 CA2 CA9`.
  - (d) `test_04_ca7_real_catalog_has_no_answer_key` sigue en verde sin modificarlo: `no_answer` sigue vacío y con la etiqueta `# @04 CA7`.

  El test no compara el texto exacto, para que el dueño de la KB pueda reemplazar los textos provisorios sin romperlo.

### Qué NO debe ocurrir ni revelarse
- [ ] La decisión de responder o mostrar "sin respuesta" no la toma un prompt ni un modelo: `decide` no llama al gateway (regla 4).
- [ ] Con `decision="no_answer"`, el mensaje no revela qué aspectos faltan (`missing`), qué páginas se revisaron, el valor de `coverage` ni motivos internos. Es solo el texto de `no_answer` o de `no_answer_placeholder`.
- [ ] El aviso de cobertura parcial (`notice`) tampoco revela `missing`, páginas ni `coverage`. Es solo el texto de `partial_notice`.
- [ ] Nunca se devuelve `decision="answer"` con `pages` vacío.
- [ ] Ningún texto para el usuario queda escrito en `api/`: solo se usan las claves de `messages/es-CL.yaml`.
- [ ] Las excepciones no incluyen la pregunta, el valor recibido, texto del catálogo, texto de la wiki ni rutas absolutas.
- [ ] `decide` no escribe en `logs/`. Solo indica `log_gap`; quien registra es el plan del chat, con `LogWriter` (@09).
- [ ] No se modifican la clave `no_answer`, su etiqueta `# @04 CA7` ni `test_04_ca7`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `{"coverage": "full", "pages": (alfa,), "missing": ()}` | `answer`, `message=None`, `notice=None`, `log_gap=False` |
| `{"coverage": "partial", "pages": (alfa,), "missing": ("aspecto uno",)}` | `answer`, `message=None`, `notice` = texto `partial_notice`, `log_gap=True` |
| Caso sin cobertura: `{"coverage": "none", "pages": (), "missing": ()}` | `no_answer`, `message` = texto `no_answer` de `messages/es-CL.yaml` o, si está vacío, el de `no_answer_placeholder`; `log_gap=True` |
| Caso borde: `{"coverage": "full", "pages": (), "missing": ()}` | `no_answer`, `coverage="none"`, mensaje "sin respuesta", `notice=None`, `log_gap=True` |
| Caso borde: `coverage="none"` con `no_answer` y `no_answer_placeholder` vacíos | `EmptyNoAnswerError` |
| Caso borde: `coverage="FULL"` o `pages=None` | `ValueError("invalid retrieval result")` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
Se agrega a `api/coverage.py`, sin tocar `COVERAGE_VALUES` ni `classify_coverage`:

```python
DECISIONS: tuple[str, ...] = ("answer", "no_answer")   # = @07 eval_harness.DECISIONS, sin importarlo
NO_ANSWER_KEY: str = "no_answer"
NO_ANSWER_FALLBACK_KEY: str = "no_answer_placeholder"
PARTIAL_NOTICE_KEY: str = "partial_notice"
_GAP_COVERAGES: frozenset[str] = frozenset({"partial", "none"})  # = @09 GAP_COVERAGE, sin importarlo

class EmptyMessageError(Exception):
    """@10 CA6 a required user-facing message is empty or whitespace only."""

class EmptyNoAnswerError(EmptyMessageError):
    """@10 CA6 both no_answer and no_answer_placeholder are empty."""

class MessageLookup(Protocol):
    def get(self, key: str) -> str: ...

class CoverageDecision(NamedTuple):  # implementado como NamedTuple (ver nota)
    decision: str        # "answer" | "no_answer"
    coverage: str        # "full" | "partial" | "none" (ya corregido según CA4)
    message: str | None  # texto "sin respuesta" si decision == "no_answer"; None si "answer"
    log_gap: bool        # True si coverage ∈ {"partial", "none"}
    notice: str | None   # texto partial_notice si coverage == "partial"; None en otro caso

def require_no_answer(catalog: MessageLookup) -> str:
    """@10 CA6 CA9 no_answer if not blank, else no_answer_placeholder, else EmptyNoAnswerError."""

def require_partial_notice(catalog: MessageLookup) -> str:
    """@10 CA2 CA6 partial_notice if not blank, else EmptyMessageError."""

def decide(result: Mapping[str, object], catalog: MessageLookup) -> CoverageDecision:
    """@10 CA1-CA5 deterministic answer / no_answer decision (CLAUDE.md rule 4)."""
```

`decide` aplica estas reglas en orden:
1. Si `result` no es `Mapping`, si le falta `coverage` o `pages`, si `coverage` no es `str` o no está en `COVERAGE_VALUES` (comparación exacta), o si `pages` no es `tuple` ni `list` → `ValueError("invalid retrieval result")` (CA5). Esto ocurre antes de consultar el catálogo.
2. Si `coverage != "none"` y `len(pages) == 0` → se trata como `"none"` (CA4, P6).
3. `"none"` → `CoverageDecision("no_answer", "none", require_no_answer(catalog), True, None)` (CA3, CA6d).
4. `"partial"` → `CoverageDecision("answer", "partial", None, True, require_partial_notice(catalog))` (CA2, CA6f).
5. `"full"` → `CoverageDecision("answer", "full", None, False, None)`, sin consultar el catálogo (CA1).

`require_no_answer` primero lee `catalog.get("no_answer")`. Si `text.strip()` no está vacío, devuelve `text` tal cual y no consulta la alternativa. Si está vacío, lee `catalog.get("no_answer_placeholder")` con la misma regla, y si las dos claves están vacías lanza `EmptyNoAnswerError("no_answer message is empty")`. `require_partial_notice` lanza `EmptyMessageError("partial_notice message is empty")`. Si `catalog.get` lanza `MissingMessageError`, se propaga sin envolver.

`MessageLookup` es un `Protocol` para no tener que importar `messages.py` (CA8). `MessageCatalog` de @04 ya lo cumple.

Nota de implementación: `CoverageDecision` se implementó como `typing.NamedTuple` (inmutable, igualdad por valor) en vez de `@dataclass(frozen=True)`, porque `test_08_ca12` solo permite a `coverage.py` importar `__future__`, `collections` y `typing`; así se cumple CA8e sin tocar @08.

Cambio en `messages/es-CL.yaml` (se agrega después de `no_answer`; no se toca lo existente). Ambos textos son provisorios y el dueño de la KB los reemplazará. La persona definió solo el texto de `no_answer_placeholder`. El texto de `partial_notice` y los nombres de clave `no_answer_placeholder` y `partial_notice` son propuesta del spec-writer y están pendientes de validar por la persona:

```yaml
# placeholder: lo reemplaza el dueño de la KB; fusionar con no_answer en un refactor posterior
# @10 CA9
no_answer_placeholder: "No hay respuesta en la base para tu pregunta"

# placeholder: lo reemplaza el dueño de la KB
# @10 CA2 CA9
partial_notice: "La base cubre solo parte de tu pregunta; la respuesta puede estar incompleta."
```

Uso previsto (lo implementa el plan del chat, no este): `result = navigator.retrieve(q)` → `d = decide(result, catalog)`. Si `d.log_gap`, se llama `writer.record_gap(coverage=d.coverage, pages=[p.path for p in result["pages"]], missing=result["missing"], …)`. Si `d.decision == "no_answer"`, se envía `d.message` y `done` por SSE sin llamar al modelo de respuesta. Si `d.notice`, el chat lo muestra junto a la respuesta. Se recomienda que el chat llame `require_no_answer(catalog)` y `require_partial_notice(catalog)` al arrancar, para fallar temprano.

### Archivos a crear / modificar
- `api/coverage.py` (modificar: agregar lo descrito en "Interfaz")
- `messages/es-CL.yaml` (modificar: agregar `no_answer_placeholder` y `partial_notice`; `no_answer` no se toca)
- `tests/test_10_coverage_decision.py` (crear)
- `eval/questions.jsonl`: **no lo toca este plan**; las preguntas con `specs: ["10"]` quedan diferidas al plan del chat (ver "Verificación").

### Dependencias (completar o escribir "ninguna")
Ninguna.

### Casos borde
- `coverage` válido, pero `pages` vacío con `full`/`partial` → `no_answer` y se registra el vacío (CA4).
- `pages` es una lista en vez de tupla → se acepta; cualquier otro tipo → `ValueError` (CA5).
- `missing` no vacío con `coverage="full"` → no se valida aquí (lo garantiza `classify_coverage`); la decisión es `answer`.
- `no_answer` con espacios alrededor de un texto real (`"  texto A  "`) → se devuelve tal cual, sin recortar (CA3).
- `no_answer` con texto real → nunca se consulta `no_answer_placeholder` (CA6c).
- `catalog.get` lanza `MissingMessageError` (por ejemplo, un catálogo sintético sin `partial_notice`) → se propaga sin envolver.
- `result` con claves extra → se ignoran.

### Riesgos
- R1 · Mientras convivan `no_answer` (vacío, @04) y `no_answer_placeholder` (@10), hay dos fuentes del texto "sin respuesta". Si el dueño de la KB rellena `no_answer`, ese texto pasa a tener prioridad. Esto está documentado y la fusión queda para un refactor posterior.
- R2 · `_GAP_COVERAGES` y `DECISIONS` duplican constantes de @09 y @07 para no acoplar módulos. CA7 detecta cualquier desalineación.
- R3 · Se cierra `hecho` sin eval (decisión de la persona). Los tests unitarios cubren la lógica, pero la eval de punta a punta con `specs: ["10"]` recién se hará en el plan del chat.

### Fuera de alcance de este ticket
- Llamar a `decide` y a `LogWriter` desde `POST /chat/stream`, emitir `message`/`notice` por SSE y mostrarlos en `web/`, `access_id` y latencia → **`@new` sugerido: "Respuesta citada y /chat/stream"** (ya sugerido en @08 y @09). No cambia el contrato SSE.
- Fusionar `no_answer` y `no_answer_placeholder` en una sola clave y ajustar `test_04_ca7` → refactor posterior (**`@new` sugerido: "Unificar clave no_answer"**).
- Textos definitivos de `no_answer_placeholder` y `partial_notice` → los redacta el dueño de la KB.
- `validate_citations` y la guardia de citas de la respuesta → plan de respuesta citada.
- Preguntas de eval con `specs: ["10"]` y conectar `eval_harness.build_pipeline` (hoy `PipelineUnavailable`) → plan del chat.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @10`: veredicto "listo para aprobar"; el estado `aprobado` lo pone una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @10` (al menos uno por CA, etiquetados `@10 CAx`) y `make test` en verde, incluidos los de @04 (`test_04_ca7` sin cambios), @08 y @09.
- [ ] `/eval-runner @10`: **diferido por decisión de la persona.** Toca `api/coverage.py`, así que la eval corresponde, pero se hará con el chat funcionando (plan del chat). Ahí se escribirán las preguntas con `specs: ["10"]` (al menos una `no_answer` y una `partial`). **No bloquea pasar @10 a `hecho`.**
- [ ] `/code-reviewer @10` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho` (salvo la fila de eval, que queda `diferido`); commits con prefijo `[@10]`.
- [ ] Aceptación del funcional en el ambiente beta.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/coverage.py` | `DECISIONS`, `_GAP_COVERAGES` | CA7 | hecho |
| código | `api/coverage.py` | `NO_ANSWER_KEY`, `NO_ANSWER_FALLBACK_KEY`, `PARTIAL_NOTICE_KEY` | CA2 CA3 CA6 | hecho |
| código | `api/coverage.py` | `CoverageDecision` (NamedTuple, con `notice`) | CA1 CA2 CA3 CA4 | hecho |
| código | `api/coverage.py` | `decide()` | CA1 CA2 CA3 CA4 CA5 | hecho |
| código | `api/coverage.py` | `require_no_answer()`, `EmptyNoAnswerError` | CA3 CA6 CA9 | hecho |
| código | `api/coverage.py` | `require_partial_notice()`, `EmptyMessageError` | CA2 CA6 CA9 | hecho |
| código | `api/coverage.py` | imports solo stdlib, `MessageLookup` (Protocol) | CA8 | hecho |
| mensaje | `messages/es-CL.yaml` | `no_answer_placeholder` (`# @10 CA9`, provisorio) | CA3 CA9 | hecho |
| mensaje | `messages/es-CL.yaml` | `partial_notice` (`# @10 CA2 CA9`, provisorio) | CA2 CA9 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca1_full_answers_without_message` | CA1 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca2_partial_answers_with_notice_and_logs_gap` | CA2 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca3_none_returns_no_answer_text` (a, b) | CA3 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca4_no_pages_never_answers` (parametrizado) | CA4 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca5_invalid_result_raises` (parametrizado) | CA5 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca6_empty_messages` (parametrizado, a–g) | CA6 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca7_consistent_with_eval_and_gaplog` | CA7 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca8_coverage_module_is_pure` | CA8 | hecho |
| test | `tests/test_10_coverage_decision.py` | `test_10_ca9_real_messages_available` | CA9 | hecho |
| eval | `eval/questions.jsonl` | ids con `specs: ["10"]` (al menos una `no_answer` y una `partial`); las escribe el plan del chat | CA2 CA3 | diferido (no bloquea `hecho`) |

## 5. Preguntas abiertas
Ninguna. P1–P6 fueron respondidas por la persona el 2026-12-02 y quedaron incorporadas: P1 → texto de `no_answer_placeholder`; P2/P3 → clave alternativa y etiquetas separadas, sin tocar @04; P4 → `partial_notice` y `CoverageDecision.notice`; P5 → eval diferida al plan del chat; P6 → CA4.
