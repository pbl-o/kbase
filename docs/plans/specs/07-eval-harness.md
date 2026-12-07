# Plan: @07 · Harness de evaluación (carga de preguntas, métricas, línea base y `make eval`)
<!-- Archivo: docs/plans/07-eval-harness.md · Plantilla v1.3 -->
Spec: @07 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: `make eval CHAIN=… SPEC=NN` hoy solo imprime "se implementa en un spec" y sale con código 2 (`Makefile`). `/eval-runner` (`.claude/agents/eval-runner.md`) necesita un formato de preguntas validado, métricas calculadas de forma determinista (decisión, recall de páginas, precisión de citas, violaciones de citas, latencia p50/p95, respaldo por proveedor), comparación con `eval/baseline.json` y un archivo `eval/results/<fecha>-NN-<cadena>.jsonl`. Infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @01 (herramientas del API y `make test`), @04 (`load_settings`, `Settings.repo_root`, `Settings.chains_path`), @05 (`load_chains`, `ChainConfigError`, `Attempt`), @06 (`PAGE_ID_RE`). El `Makefile` es compartido con @01 (destino `test`) y @01/@02 (destino `lint`); @07 **solo** toca el destino `eval` y no modifica los demás destinos ni sus etiquetas.
- Toca contratos fijos: ninguno. No cambia `call(...)`, `retrieve(...)`, eventos SSE ni logs. Solo **consume** `coverage ∈ full|partial|none` como dato del resultado de cada pregunta.
- Alcance (regla de tamaño): un módulo nuevo y determinista (`api/eval_harness.py`), su test y el destino `eval` del `Makefile`. **Tamaño en el límite** (1–2 sesiones): 3 archivos, pero 16 CA; si en la implementación se excede, partir CLI (CA11–CA14) en una segunda sesión. **No existe todavía** el camino pregunta → `retrieve` → respuesta (navegador, coverage, chat). Por eso el harness recibe el "pipeline" como una función inyectada, y el pipeline real por defecto (`build_pipeline`) en este plan **siempre** lanza `PipelineUnavailable`: `make eval` valida todo y termina con código 2 sin llamar modelos ni gastar tokens. Conectar el pipeline real queda para el plan del navegador/chat (ver "Fuera de alcance").
- Política (memoria del proyecto, P5 de @05): las evals se corren por spec recién cuando es viable una prueba manual humana mínima. Este plan solo deja lista la herramienta.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** un comando que pase el set de preguntas de evaluación por el asistente y me diga, con números comparables, si responde cuando debe, si lee y cita las páginas correctas y si empeoró frente a la versión anterior
- **Para** detectar retrocesos de calidad antes de mostrar la demo, sin revisar las respuestas una por una, y dejar cada corrida marcada para que una persona o `/eval-runner` la revise

### Criterios de aceptación (cada uno debe poder probarse)
Todos los tests usan archivos sintéticos en `tmp_path` (preguntas, línea base, `api/chains.yaml` con `KB_ROOT=tmp_path`), un pipeline falso y un reloj falso. Sin red, sin modelos, sin contenido real de `wiki/` (reglas 3 y 7). Ids de página de ejemplo: `alfa`, `beta`, `gamma`, `delta`, `epsilon`.

Preguntas (`load_questions`)
- [ ] CA1 · Dado un `questions.jsonl` con tres líneas válidas y una línea en blanco intermedia, cuando se llama `load_questions(path)`, entonces devuelve una tupla de tres `EvalQuestion` en el orden del archivo, con `expected_pages` y `specs` como tuplas; la línea en blanco se ignora. Dado un archivo vacío, devuelve `()`. Línea válida = objeto JSON con exactamente las claves `id`, `question`, `expected_pages`, `expect`, `specs`; `id` texto no vacío y único en el archivo; `question` texto no vacío; `expect ∈ {"answer", "no_answer"}`; `expected_pages` lista de textos que cumplen `PAGE_ID_RE` de `api/wiki_tools.py`, **no vacía** si `expect == "answer"` y **vacía** si `expect == "no_answer"`; `specs` lista (puede ser vacía) de textos que cumplen `^\d{2}$` (reglas estrictas aceptadas, D11).
- [ ] CA2 · Dado un archivo donde la línea N (parametrizado) tiene cada uno de estos defectos: no es JSON; no es objeto; falta una clave; tiene una clave extra; `id` vacío, no texto o repetido; `question` vacía o no texto; `expect` fuera de `answer|no_answer`; `expected_pages` no lista, con un id inválido (p. ej. `"../x"`), vacía con `expect: "answer"` o no vacía con `expect: "no_answer"`; `specs` no lista o con `"7"`, `"007"` o `7`, cuando se llama `load_questions(path)`, entonces lanza `QuestionsError` cuyo mensaje contiene `línea N` y **no** contiene el texto del campo `question` de esa línea ni `str(tmp_path)`.

Ejecución (`run_eval`)
- [ ] CA3 · Dadas cuatro preguntas `q1…q4` y un pipeline falso que registra sus argumentos, cuando se llama `run_eval(questions, run_one, clock)`, entonces `run_one` se llama una vez por pregunta, en orden, y recibe **solo** el texto de `question` (un `str`, nunca `expected_pages`, `expect` ni `id`); devuelve una tupla de `QuestionRecord` en el mismo orden; `clock` se llama justo antes y justo después de cada `run_one`, y `latency_ms` es `round((t_fin - t_inicio) * 1000)` (reloj falso con valores `0.0, 0.1, 1.0, 1.2, 2.0, 2.3, 3.0, 3.4` → `100, 200, 300, 400`).
- [ ] CA4 · Errores del pipeline. Dado un `run_one` que para una pregunta lanza `RuntimeError("secreto-x")`, cuando se llama `run_eval`, entonces la corrida continúa con las demás preguntas y el registro de esa pregunta tiene `error == "RuntimeError"`, `decision is None`, `coverage is None`, `pages_read == ()`, `citations == ()`, `citation_violation is False`, `provider is None`, `fallback_from == ()` y `latency_ms` medido igual que en CA3; la cadena `"secreto-x"` no aparece en ningún campo del registro. Dado un `run_one` que devuelve un resultado inválido (parametrizado), entonces el registro tiene `error == "invalid_outcome"`, los mismos valores vacíos y `latency_ms` medido. Resultado inválido = cualquiera de: no es instancia de `Outcome` (p. ej. `None`, `dict`, `str`); `decision` fuera de `answer|no_answer`; `coverage` fuera de `full|partial|none`; `pages_read` o `citations` no es `tuple` ni `list`, o algún elemento no es `str` o no cumple `PAGE_ID_RE` (p. ej. `"../x"`, `""`, `7`); `citation_violation` no es `bool`; `provider` no es `None` ni texto no vacío; `attempts` no es `tuple`/`list` de `Attempt`. Ningún valor del resultado inválido se copia al registro.

Métricas (`compute_metrics`)
- [ ] CA5 · Dado el conjunto de ejemplo (ver tabla "Conjunto de ejemplo"), cuando se llama `compute_metrics(records)`, entonces devuelve `Metrics` con: `n == 4`; `decision_accuracy == 0.75`; `page_recall == 0.75`; `citation_precision == pytest.approx(2/3)`; `citation_violations == 1`; `citation_violation_ids == ("q2",)`; `errors == 1`; `latency_ms_p50 == 200`; `latency_ms_p95 == 400`. Reglas: `decision_accuracy` = registros con `decision == expect` / `n` (un error cuenta como fallo); `page_recall` = promedio, sobre registros con `expect == "answer"`, de `|expected ∩ pages_read| / |expected|` (como conjuntos); `citation_precision` = promedio, sobre registros con al menos una cita, de `|citations ∩ expected| / |citations|`; percentiles por rango más cercano (`sorted[ceil(p/100·n) − 1]`) sobre los `latency_ms` de todos los registros.
- [ ] CA6 · Respaldo por proveedor. Dado el conjunto de ejemplo, cuando se llama `compute_metrics(records)`, entonces `providers == {"p1": ProviderStats(answered=1, failed=1, fallback_rate=0.5), "p2": ProviderStats(answered=1, failed=0, fallback_rate=0.0)}`: `answered` cuenta los registros cuyo `provider` es ese; `failed` cuenta las apariciones del proveedor en `fallback_from`; `fallback_rate = failed / (answered + failed)`. Registros con `provider is None` y sin `fallback_from` no aportan. (Informativo; no entra en la regla de regresión, D5.)
- [ ] CA7 · Conjuntos vacíos. Dado `records == ()`, cuando se llama `compute_metrics`, entonces `n == 0`, `errors == 0`, `citation_violations == 0`, `citation_violation_ids == ()`, `providers == {}` y `decision_accuracy`, `page_recall`, `citation_precision`, `latency_ms_p50`, `latency_ms_p95` son `None`. Dado un conjunto con solo preguntas `no_answer` sin citas, `page_recall is None` y `citation_precision is None`.

Subconjunto por spec y línea base
- [ ] CA8 · Dados registros de preguntas con `specs` `["07"]`, `["07", "05"]`, `["05"]` y `[]`, cuando se llama `select_spec(records, "07")`, entonces devuelve solo los dos primeros, en orden; con `"09"` devuelve `()`.
- [ ] CA9 · Comparación. Dada una línea base con `decision_accuracy 0.90`, `page_recall 0.80`, `citation_precision None`, `citation_violation_ids ["q2"]` y métricas actuales `decision_accuracy 0.87`, `page_recall 0.78`, `citation_precision 0.50`, `citation_violation_ids ["q2", "q9"]`, y además `latency_ms_p95` y `providers` peores que la base, cuando se llama `compare(current, baseline)`, entonces devuelve exactamente `(Regression("decision_accuracy", 0.90, 0.87), Regression("citation_violations", None, None, new_ids=("q9",)))` (la latencia y el respaldo no generan regresión, D5). Regla: es regresión si `round(baseline − current, 6) > 0.02` (0,03 sí; exactamente 0,02, como `0.80 → 0.78`, no, aunque en coma flotante dé `0.020000000000000018`); un valor `None` en la base o en lo actual no se compara; solo se comparan `decision_accuracy`, `page_recall` y `citation_precision`, más las ids de violación nuevas, en ese orden. Con `baseline is None` devuelve `()`.
- [ ] CA10 · Archivo de línea base. Dado `eval/baseline.json` ausente, cuando se llama `load_baseline(path)`, entonces devuelve `None`. Dado un archivo con el mismo formato que el campo `total` de la línea resumen (CA11), entonces devuelve `Metrics` equivalentes. Dado (parametrizado) JSON inválido; raíz que no es objeto; falta alguna clave de `Metrics`; **alguna clave extra** (validación estricta, igual que `questions.jsonl`); `n`, `citation_violations` o `errors` que no son entero ≥ 0 (un `bool` no cuenta como entero); `decision_accuracy`, `page_recall` o `citation_precision` que no son número (`int`/`float`, no `bool`) ni `null`; `latency_ms_p50`/`latency_ms_p95` que no son entero ni `null`; `citation_violation_ids` que no es lista de textos; **`providers` mal formado** (no es objeto; un valor no es objeto; un valor con claves distintas de exactamente `answered`, `failed`, `fallback_rate`; `answered`/`failed` no enteros ≥ 0; `fallback_rate` no número), entonces lanza `BaselineError` sin `str(tmp_path)` en el mensaje. El harness nunca escribe `eval/baseline.json`.

Resultados y comando
- [ ] CA11 · Archivo de resultados. Dados registros, métricas y regresiones, cuando se llama `write_results(results_dir, today=date(2026, 12, 1), spec="07", chain="dev", records=…, total=…, spec_subset=…, baseline_present=False, regressions=…)`, entonces crea `results_dir/2026-12-01-07-dev.jsonl`; si ya existe, crea `…-dev-2.jsonl`, luego `-3`, sin sobrescribir ni modificar los anteriores (D6). El archivo tiene una línea JSON por registro con `"type": "question"` y las claves `id, specs, expect, expected_pages, decision, coverage, pages_read, citations, citation_violation, provider, fallback_from, latency_ms, error`, y una última línea con `"type": "summary"` y las claves `chain, spec, date, total, spec_subset, baseline ("present" | "missing"), regressions, review`, donde `date == "2026-12-01"` y `review == "pending"`. **`write_results` es la única función que agrega `"type"` y serializa `date`** (con `today.isoformat()`); `main` no arma el resumen. Devuelve la ruta del archivo creado. El archivo **no** contiene el texto de ninguna `question` ni texto devuelto por el pipeline (verificado buscando las cadenas de las preguntas sintéticas).
- [ ] CA12 · Comando: validaciones. Dado `KB_ROOT=tmp_path` con `eval/questions.jsonl` y `api/chains.yaml` sintéticos, cuando se llama `main(argv, env, today, pipeline_factory, clock)`, entonces devuelve `2`, escribe en stderr el mensaje prefabricado de la tabla "Mensajes de error del comando", **no** crea archivos en `eval/results/` ni llama `pipeline_factory`, en cada caso (parametrizado): `--spec 7`; `--spec abc`; falta `--chain` o `--spec`; `--chain` que no existe en `chains.yaml`; `api/chains.yaml` **ausente**; `api/chains.yaml` **inválido** (YAML roto o esquema inválido según `load_chains`); `questions.jsonl` con una línea inválida; `questions.jsonl` vacío; `questions.jsonl` ausente; `baseline.json` inválido. En **todos** los casos se afirma además que stderr: no contiene `str(tmp_path)`; no contiene ninguna ruta absoluta (no hay coincidencia de la expresión `(?:^|[\s"'(=:])/\w`); y no contiene el texto de ninguna pregunta del `questions.jsonl` sintético. Regla (D9): `main` nunca reenvía el texto de excepciones de otros módulos ni del sistema (`ChainConfigError`, `OSError`, `yaml`…), que pueden incluir rutas absolutas (`ChainConfigError` las incluye, `api/gateway.py:79-80`); las reemplaza por el mensaje prefabricado del problema, sin rutas ni códigos crudos. Solo puede incluir el texto de `QuestionsError` y `BaselineError`, que este módulo construye sin rutas ni preguntas (CA2, CA10).
- [ ] CA13 · Comando: pipeline no disponible. Dado un entorno válido y `pipeline_factory` por defecto (`build_pipeline`), cuando se llama `main(["--chain", "dev", "--spec", "07"], env, …)`, entonces `build_pipeline("dev")` lanza `PipelineUnavailable`, `main` devuelve `2`, stderr contiene `pipeline no disponible`, cumple las mismas afirmaciones de rutas y preguntas de CA12 y no se crea ningún archivo de resultados.
- [ ] CA14 · Comando: corrida completa. Dado un entorno válido con las preguntas del conjunto de ejemplo (con sus `specs`), un `pipeline_factory` falso que devuelve el pipeline del conjunto de ejemplo y el reloj falso de CA3 (nuevo por cada llamada a `main`), cuando se llama `main(["--chain", "dev", "--spec", "07"], env, today=date(2026, 12, 1), pipeline_factory=…, clock=…)`, entonces `pipeline_factory` recibe `"dev"`, se escribe `eval/results/2026-12-01-07-dev.jsonl` bajo `KB_ROOT`, stdout contiene `resultados: eval/results/2026-12-01-07-dev.jsonl` (ruta relativa a `KB_ROOT`), stdout termina con la línea `revisión pendiente: eval/results/2026-12-01-07-dev.jsonl (persona o /eval-runner @07)`, el resumen tiene `total.n == 4`, `spec_subset.n == 2` y `review == "pending"`, y:
  a) sin `baseline.json` → devuelve `0`, stdout contiene `regresiones: 0` y el resumen tiene `"baseline": "missing"`;
  b) con un `baseline.json` igual al `total` de a) salvo `decision_accuracy: 1.0` → devuelve `1` (provisional, D8), stdout contiene `regresiones: 1` y el resumen tiene `"baseline": "present"`;
  c) **sin `baseline.json`** y con `--spec 09` (ninguna pregunta lo tiene) → stdout contiene `subconjunto @09 vacío`, `spec_subset.n == 0`, `total.n == 4`, se escribe `2026-12-01-09-dev.jsonl` y devuelve `0`;
  d) sin `baseline.json`, dos llamadas seguidas con los mismos argumentos → la segunda escribe `2026-12-01-07-dev-2.jsonl`, stdout de la segunda nombra ese archivo, y el primero queda byte a byte igual.
- [ ] CA15 · `Makefile`. Dado el `Makefile`, cuando un test lee su texto, entonces el destino `eval` conserva la validación de uso existente (`uso: make eval CHAIN=dev SPEC=NN`, salida 2) y su receta incluye la línea `cd api && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)`; la línea `eval:` lleva el comentario `# @07 CA15`; ya no contiene `se implementa en un spec`; las líneas `test:` y `lint:` siguen con sus etiquetas `# @01 CA4` y `# @01 CA5 @02 CA6`.
- [ ] CA16 · Aislamiento. Dado `api/eval_harness.py`, cuando un test lo analiza con `ast`, entonces sus **imports directos** (solo las sentencias `import`/`from … import` del propio archivo, primer componente del módulo; no se revisan los imports transitivos de `config`, `gateway` ni `wiki_tools`) están dentro de {`__future__`, `argparse`, `collections`, `dataclasses`, `datetime`, `json`, `math`, `pathlib`, `re`, `sys`, `time`, `typing`, `config`, `gateway`, `wiki_tools`}; no importa directamente `providers`, `messages`, `logging`, `httpx`, `socket`, `http`, `urllib`, `requests` ni SDKs de proveedores. La cabecera de imports lleva `# @07 CA16`.

### Conjunto de ejemplo (CA5, CA6, CA14)
| id | specs | expect | expected_pages | Outcome del pipeline falso | latencia (ms) |
| --- | --- | --- | --- | --- | --- |
| q1 | `["07"]` | answer | `alfa`, `beta` | `answer`, `full`, leídas `alfa`; citas `alfa`; sin violación; `provider="p1"` | 100 |
| q2 | `["07", "05"]` | answer | `gamma` | `answer`, `partial`, leídas `gamma`, `delta`; citas `gamma`, `delta`, `epsilon`; violación `True`; `provider="p2"`; `attempts=(Attempt("p1", "m1", "rate_limit"),)` | 200 |
| q3 | `["05"]` | no_answer | — | `no_answer`, `none`, sin páginas ni citas, `provider=None` | 300 |
| q4 | `[]` | no_answer | — | lanza `RuntimeError("secreto-x")` | 400 |

### Mensajes de error del comando (stderr, código 2; textos de desarrollo fijos en el código, D10)
| Caso | Mensaje (prefijo exacto) |
| --- | --- |
| `--spec` con formato inválido | `spec inválido: use dos dígitos (NN)` |
| falta `--chain` o `--spec` | uso de `argparse` (`usage: …`), sin rutas |
| `api/chains.yaml` ausente | `configuración de cadenas no disponible` |
| `api/chains.yaml` inválido (`ChainConfigError` u `OSError` al leerlo) | `configuración de cadenas inválida` |
| `--chain` desconocida | `cadena desconocida: <nombre dado>` |
| `questions.jsonl` ausente o ilegible | `preguntas de evaluación no disponibles` |
| `questions.jsonl` vacío | `sin preguntas de evaluación` |
| `questions.jsonl` con línea inválida | `preguntas de evaluación inválidas: <mensaje de QuestionsError>` |
| `baseline.json` inválido o ilegible | `línea base inválida: <mensaje de BaselineError>` (ilegible: `línea base no disponible`) |
| `PipelineUnavailable` | `pipeline no disponible` |
| `OSError` al escribir resultados | `no se pudo escribir el archivo de resultados` |

### Qué NO debe ocurrir ni revelarse
- [ ] El pipeline nunca recibe `expected_pages`, `expect` ni `id` (no se le "sopla" la respuesta).
- [ ] Los archivos de resultados no contienen texto de preguntas, de respuestas, de páginas de la wiki ni mensajes de excepción; solo ids, ids de páginas, coverage, proveedor, latencia y nombres de clase de error.
- [ ] Con el pipeline por defecto de este plan, `make eval` no llama a ningún modelo ni proveedor (no gasta tokens).
- [ ] El harness no escribe en `logs/`, no lee `.env` ni `logs/`, no escribe `eval/baseline.json` ni `eval/questions.jsonl`, y nunca sobrescribe un archivo de `eval/results/`.
- [ ] Los mensajes de error (`QuestionsError`, `BaselineError`, stderr) no incluyen rutas absolutas del servidor, códigos crudos de sistema ni el texto de las preguntas; los errores que traen rutas se reemplazan por mensajes prefabricados (D9).
- [ ] No se modifican `api/gateway.py`, `api/config.py`, `api/wiki_tools.py`, `api/main.py`, `tests/fakes.py`, `api/pyproject.toml`, `eval/questions.jsonl`, `.gitignore` ni los destinos `test` y `lint` del `Makefile`.
- [ ] No se agregan dashboards, notificaciones externas (correo, chat) ni servicios: el aviso de revisión es solo una línea en stdout y el campo `review` del resumen.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make eval CHAIN=dev SPEC=07` (pipeline aún no conectado, con preguntas válidas) | sale con 2, `pipeline no disponible`, sin archivo de resultados |
| `main([... "--spec", "07"])` con pipeline falso y sin línea base | `eval/results/<fecha>-07-dev.jsonl`, código 0, `"baseline": "missing"`, `"review": "pending"`, última línea `revisión pendiente: …` |
| Caso sin cobertura: pregunta con `expect: "no_answer"` y pipeline que devuelve `decision: "no_answer"`, `coverage: "none"` | cuenta como acierto de decisión; no aporta a `page_recall` ni a `citation_precision` (el texto `no_answer` de `messages/es-CL.yaml` no pasa por el harness) |
| Pregunta `expect: "answer"` que el pipeline responde `no_answer` | fallo de decisión; `page_recall` de esa pregunta según páginas leídas |
| `decision_accuracy` baja de 0,90 a 0,87 frente a la base | `Regression("decision_accuracy", 0.90, 0.87)`, código 1 |
| `latency_ms_p95` sube de 300 a 900 frente a la base | sin regresión; se informa en el resumen |
| `--spec 7` | código 2, sin corrida |
| `api/chains.yaml` ausente | código 2, `configuración de cadenas no disponible`, sin la ruta |
| SPEC sin preguntas etiquetadas | aviso `subconjunto @NN vacío`; corrida total igual |
| Segunda corrida el mismo día, spec y cadena | nuevo archivo con sufijo `-2`; el anterior se conserva |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/eval_harness.py` (docstrings con `@07 CAx`; imports `# @07 CA16`)
```python
SPEC_RE: re.Pattern[str]                     # ^\d{2}$
DECISIONS: tuple[str, ...] = ("answer", "no_answer")
COVERAGES: tuple[str, ...] = ("full", "partial", "none")
REGRESSION_THRESHOLD: float = 0.02           # puntos porcentuales como fracción
COMPARED_METRICS: tuple[str, ...] = ("decision_accuracy", "page_recall", "citation_precision")
ABS_PATH_RE: re.Pattern[str]                 # (?:^|[\s"'(=:])/\w — usado solo por los tests

class QuestionsError(Exception): ...         # incluye "línea N"; nunca el texto de la pregunta ni rutas
class BaselineError(Exception): ...          # nunca rutas
class PipelineUnavailable(Exception): ...

@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    expected_pages: tuple[str, ...]
    expect: str                              # "answer" | "no_answer"
    specs: tuple[str, ...]

@dataclass(frozen=True)
class Outcome:                               # lo que devuelve el pipeline por pregunta
    decision: str                            # "answer" | "no_answer"
    coverage: str                            # "full" | "partial" | "none"
    pages_read: tuple[str, ...]
    citations: tuple[str, ...]
    citation_violation: bool
    provider: str | None                     # proveedor que respondió; None si no se llamó modelo
    attempts: tuple[Attempt, ...] = ()       # gateway.Attempt de los proveedores que fallaron antes

RunOne = Callable[[str], Outcome]            # recibe solo el texto de la pregunta
PipelineFactory = Callable[[str], RunOne]    # recibe el nombre de la cadena

@dataclass(frozen=True)
class QuestionRecord:
    id: str
    specs: tuple[str, ...]
    expect: str
    expected_pages: tuple[str, ...]
    decision: str | None
    coverage: str | None
    pages_read: tuple[str, ...]
    citations: tuple[str, ...]
    citation_violation: bool
    provider: str | None
    fallback_from: tuple[str, ...]           # proveedores de Outcome.attempts, en orden
    latency_ms: int
    error: str | None                        # nombre de clase de la excepción o "invalid_outcome"

@dataclass(frozen=True)
class ProviderStats:
    answered: int
    failed: int
    fallback_rate: float

@dataclass(frozen=True)
class Metrics:
    n: int
    decision_accuracy: float | None
    page_recall: float | None
    citation_precision: float | None
    citation_violations: int
    citation_violation_ids: tuple[str, ...]  # ordenadas
    errors: int
    latency_ms_p50: int | None               # informativa (D5)
    latency_ms_p95: int | None               # informativa (D5)
    providers: Mapping[str, ProviderStats]   # informativa (D5)

@dataclass(frozen=True)
class Regression:
    metric: str
    baseline: float | None
    current: float | None
    new_ids: tuple[str, ...] = ()

def load_questions(path: Path) -> tuple[EvalQuestion, ...]: ...           # @07 CA1 CA2
def run_eval(questions: Sequence[EvalQuestion], run_one: RunOne,
             clock: Callable[[], float] = time.monotonic) -> tuple[QuestionRecord, ...]: ...  # @07 CA3 CA4
def compute_metrics(records: Sequence[QuestionRecord]) -> Metrics: ...    # @07 CA5 CA6 CA7
def select_spec(records: Sequence[QuestionRecord], spec: str) -> tuple[QuestionRecord, ...]: ...  # @07 CA8
def load_baseline(path: Path) -> Metrics | None: ...                     # @07 CA10
def compare(current: Metrics, baseline: Metrics | None) -> tuple[Regression, ...]: ...  # @07 CA9
def write_results(results_dir: Path, today: date, spec: str, chain: str,
                  records: Sequence[QuestionRecord], total: Metrics, spec_subset: Metrics,
                  baseline_present: bool, regressions: Sequence[Regression]) -> Path: ...  # @07 CA11
def build_pipeline(chain: str) -> RunOne: ...                            # @07 CA13 · siempre PipelineUnavailable en este plan
def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None,
         today: date | None = None, pipeline_factory: PipelineFactory | None = None,
         clock: Callable[[], float] | None = None) -> int: ...           # @07 CA12 CA13 CA14
if __name__ == "__main__": sys.exit(main())
```
- Cambio frente a la versión anterior del plan: `write_results` ya no recibe un `summary: dict`; recibe las piezas tipadas y arma la línea `summary` completa (`type`, `date`, `baseline`, `review`). `main` no serializa nada.
- Rutas: `settings = load_settings(env)`; preguntas `settings.repo_root / "eval" / "questions.jsonl"`; línea base `… / "eval" / "baseline.json"`; resultados `… / "eval" / "results"` (se crea si no existe); cadenas: `main` comprueba primero `settings.chains_path.is_file()` (ausente → `configuración de cadenas no disponible`) y luego `load_chains(settings.chains_path)` (cualquier `ChainConfigError` u `OSError` → `configuración de cadenas inválida`, sin reenviar el texto), solo para validar que `--chain` existe (no se construye `Gateway`).
- Orden en `main`: argumentos (`--chain`, `--spec` con `SPEC_RE`) → `load_questions` (archivo ausente o sin preguntas → 2) → cadenas y existencia de la cadena → `load_baseline` → `pipeline_factory(chain)` (`PipelineUnavailable` → 2) → `run_eval` → métricas total y subconjunto → `compare(total, baseline)` → `write_results` → stdout → código `1` si hay regresiones, si no `0`. Cualquier error de validación: mensaje prefabricado en stderr (tabla de mensajes) y `2`, antes de crear archivos.
- stdout de una corrida completa, en este orden: `resultados: <ruta relativa a KB_ROOT>`; si el subconjunto está vacío, `subconjunto @NN vacío`; `regresiones: <n>`; y como **última línea** `revisión pendiente: <ruta relativa> (persona o /eval-runner @NN)` (D12). Las rutas impresas siempre son relativas a `KB_ROOT`.
- Comparación: diferencia `round(baseline − current, 6)` frente a `REGRESSION_THRESHOLD`, con `>` estricto.
- Serialización JSON (solo en `write_results`): tuplas como listas; `Metrics.providers` como objeto `{proveedor: {answered, failed, fallback_rate}}`; `Regression` como `{metric, baseline, current, new_ids}`; `date` como `today.isoformat()` (`YYYY-MM-DD`); `review` siempre `"pending"`.
- Formato de `eval/baseline.json`: idéntico al objeto `total` de la línea `summary`, con validación estricta (CA10). Lo crea una persona copiando ese objeto (el harness no lo escribe).
- Nombre de archivo de resultados: `<YYYY-MM-DD>-<spec>-<chain>.jsonl`; si existe, `…-2.jsonl`, `…-3.jsonl`, … (primer libre). Se crea con modo exclusivo (`"x"`) para no pisar un archivo creado entre la comprobación y la escritura.

`Makefile` (solo el destino `eval`; `test` y `lint` no se tocan)
```make
eval: # @07 CA15
	@test -n "$(CHAIN)" -a -n "$(SPEC)" || (echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)
	cd api && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)
```

### Archivos a crear / modificar
- `api/eval_harness.py` (crear)
- `Makefile` (modificar solo el destino `eval`)
- `tests/test_07_eval_harness.py` (crear; incluye pipeline falso, reloj falso y constructor de `KB_ROOT` sintético con `eval/` y `api/chains.yaml`)

### Dependencias
Ninguna. Biblioteca estándar, `pyyaml` (vía `load_chains`, aprobado en @04) y módulos propios de @04, @05 y @06.

### Casos borde
- `expected_pages` con ids repetidos → se tratan como conjunto en las métricas (no es error).
- Pregunta `expect: "answer"` respondida con `no_answer` y sin páginas → fallo de decisión y recall 0 para esa pregunta.
- Citas vacías en una pregunta `answer` → no aporta a `citation_precision` (sí a la decisión).
- Un proveedor aparece dos veces en `attempts` de la misma pregunta → `failed` suma 2.
- `n == 1` → p50 y p95 son esa misma latencia.
- Pipeline devuelve listas en vez de tuplas en `pages_read`/`citations`/`attempts` → se aceptan y se convierten a tuplas (CA4).
- Archivo de resultados del mismo día, spec y cadena ya existe → sufijo `-2`, `-3`, … (D6).
- `questions.jsonl` con fin de línea `\r\n` → se acepta (`str.strip()` para detectar líneas en blanco y `json.loads` por línea).
- `OSError` al crear `eval/results/` o escribir el archivo → código 2, `no se pudo escribir el archivo de resultados`, sin ruta.

### Riesgos
- R1 · El contrato `Outcome` (decisión, páginas leídas, citas, violación, proveedor, intentos) lo tiene que poder producir el pipeline real. Si el plan del navegador/chat necesita otra forma, deberá ajustar este módulo con su propio ticket.
- R2 · `fallback_from` depende de que el pipeline real recoja los `Attempt` del gateway; hoy `Gateway.call` solo los expone en `GatewayUnavailable`, no en llamadas exitosas con respaldo. **Aceptado (P5):** `providers.failed` y `fallback_rate` quedarán en 0 hasta que exista la trazabilidad de intentos del gateway.
- R3 · `eval/questions.jsonl` está vacío: `make eval` saldrá con 2 por "sin preguntas" hasta que se escriban preguntas (fuera de este plan; no se usa contenido real de `wiki/` en tests).
- R4 · La regla de regresión (>0,02) sobre sets chicos es ruidosa: una sola pregunta cambia la exactitud varios puntos. Por eso el código de salida 1 es provisional (D8) y toda corrida queda marcada para revisión (D12).
- R5 · Las reglas estrictas de `questions.jsonl` y `baseline.json` (D11, CA10) probablemente cambien en refactorizaciones futuras; cualquier cambio de formato debe ir en su propio ticket y actualizar CA1, CA2 y CA10.
- R6 · Los textos de la CLI quedan en el código (D10); si se decide moverlos a `messages/es-CL.yaml`, CA16 debe permitir `messages` y los tests de CA12–CA14 cambian de fuente.

### Fuera de alcance de este ticket
- Conectar el pipeline real (`build_pipeline` que use `retrieve`, coverage, respuesta y un `Gateway` con adaptadores) → plan del navegador/chat (**`@new` sugerido: "Pipeline de evaluación real conectado a `retrieve` y respuesta"**, o como parte del plan del navegador).
- Exponer en el gateway los intentos fallidos en llamadas exitosas (para `fallback_from`) → `@new` sugerido "Trazas de llamadas al gateway" (ya sugerido en @05).
- Escribir preguntas en `eval/questions.jsonl` y crear `eval/baseline.json` (tarea de contenido y de una persona).
- Juez por modelo de la calidad de la respuesta, ejecución en paralelo, reintentos, dashboards, notificaciones externas (fuera de la Beta).
- Incluir latencia o tasa de respaldo en la regla de regresión (D5).
- Cambios a `.claude/agents/eval-runner.md`.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @07`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @07` (al menos uno por CA, etiquetados `@07 CAx`) — `make test` en verde, sin red.
- [ ] `/eval-runner @07`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway) y no ejecutable con modelos todavía (CA13). Se verifica a mano que `make eval CHAIN=dev SPEC=07` termina con código 2 sin llamar modelos.
- [ ] `/code-reviewer @07` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@07]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/eval_harness.py` | `EvalQuestion`, `QuestionsError`, `SPEC_RE`, `load_questions()` | CA1, CA2 | hecho |
| código | `api/eval_harness.py` | `Outcome`, `QuestionRecord`, `DECISIONS`, `COVERAGES`, `run_eval()` (validación de `Outcome`) | CA3, CA4 | hecho |
| código | `api/eval_harness.py` | `Metrics`, `ProviderStats`, `compute_metrics()` | CA5, CA6, CA7 | hecho |
| código | `api/eval_harness.py` | `select_spec()` | CA8 | hecho |
| código | `api/eval_harness.py` | `Regression`, `REGRESSION_THRESHOLD`, `COMPARED_METRICS`, `compare()` | CA9 | hecho |
| código | `api/eval_harness.py` | `BaselineError`, `load_baseline()` (validación estricta) | CA10 | hecho |
| código | `api/eval_harness.py` | `write_results()` (arma `summary`, `date`, `review`; sufijos) | CA11, CA14 | hecho |
| código | `api/eval_harness.py` | `main()` (mensajes prefabricados, sin rutas; línea `revisión pendiente`) | CA12, CA13, CA14 | hecho |
| código | `api/eval_harness.py` | `ABS_PATH_RE` | CA12, CA13 | hecho |
| código | `api/eval_harness.py` | `PipelineUnavailable`, `build_pipeline()` | CA13 | hecho |
| código | `api/eval_harness.py` | imports del módulo (`# @07 CA16`) | CA16 | hecho |
| config | `Makefile` | destino `eval` (`# @07 CA15`) | CA15 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca1_load_valid_questions` | CA1 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca2_invalid_questions_rejected` (parametrizado) | CA2 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca3_run_eval_passes_only_question_text` | CA3 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca4_pipeline_errors_recorded_without_text` (parametrizado: excepción, no-`Outcome`, decisión/coverage/ids/tipos inválidos) | CA4 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca5_metrics_example_set` | CA5 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca6_provider_fallback_stats` | CA6 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca7_empty_sets_metrics_none` | CA7 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca8_select_spec_subset` | CA8 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca9_compare_regressions` (incluye latencia y respaldo peores sin regresión) | CA9 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca10_load_baseline` (parametrizado: claves extra, tipos, `providers` mal formado) | CA10 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca11_write_results_metadata_only` | CA11 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca12_cli_validation_exit_2` (parametrizado, incluye `chains.yaml` ausente/inválido; afirma sin rutas ni preguntas en stderr) | CA12 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca13_default_pipeline_unavailable` | CA13 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca14_cli_full_run_with_fake_pipeline` (casos a–d) | CA14 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca15_makefile_eval_target` | CA15 | hecho |
| test | `tests/test_07_eval_harness.py` | `test_07_ca16_allowed_imports_only` | CA16 | hecho |

Notas: sin prompts, claves de `messages/es-CL.yaml` ni preguntas de eval en este plan.

## 5. Preguntas abiertas y decisiones
### Preguntas resueltas (respuestas de una persona, 2026-12-02)
- P1 · Código de salida con regresiones → **sí, sale con 1** (D8). Provisional: se confirmará cuando se hagan pruebas con la aplicación.
- P2 · Archivo de resultados ya existe → **no sobrescribir**; sufijo `-2`, `-3`, conservando el historial (D6). Además, cada corrida deja un aviso de revisión para una persona o un agente especializado (D12), mínimo y sin dashboards.
- P3 · Textos de la CLI → **por ahora fijos en el código** como textos de desarrollo, fuera de `messages/es-CL.yaml` (D10). [PREGUNTA: P3 sigue abierta para revisión posterior: ¿textos de la CLI en el código o en `messages/es-CL.yaml`? No bloquea este plan.]
- P4 · Latencia y tasa de respaldo → **solo informativas**, fuera de la regla de regresión (D5). Ambas son relevantes: el porcentaje de respaldo para decidir implementaciones futuras (proveedores y cadenas) y la latencia por la experiencia de uso del admin o especialista.
- P5 · `fallback_from` en 0 hasta que el gateway registre intentos → **aceptado** (R2).
- P6 · Reglas estrictas de `questions.jsonl` → **aceptadas por ahora** (D11); probablemente cambien en refactorizaciones futuras (R5).

### Decisiones de diseño (se confirman al aprobar)
- D1 · El pipeline se inyecta (`PipelineFactory`); el harness no conoce navegador, coverage ni gateway más allá de `load_chains`, `ChainConfigError` y `Attempt`.
- D2 · El pipeline recibe solo el texto de la pregunta.
- D3 · Los resultados guardan solo metadatos e ids; nunca textos de preguntas, respuestas ni excepciones.
- D4 · Métricas macro (promedio por pregunta) para recall y precisión; percentiles por rango más cercano.
- D5 · Regresión = una de `COMPARED_METRICS` baja más de 0,02 (tras redondear a 6 decimales) frente a la base, o aparece una id de violación de citas que no estaba en la base. Latencia p50/p95 y `providers` (respaldo) son informativas (P4).
- D6 · Archivos de resultados nunca se sobrescriben (sufijo numérico, creación exclusiva) (P2).
- D7 · El harness nunca escribe `eval/baseline.json`; lo actualiza una persona.
- D8 · Código de salida: `0` sin regresiones, `1` con regresiones (provisional, P1), `2` error de validación o pipeline no disponible.
- D9 · `main` no reenvía textos de excepciones ajenas (pueden traer rutas absolutas o códigos crudos); usa mensajes prefabricados por problema (tabla de mensajes). Solo reenvía `QuestionsError` y `BaselineError`, construidos sin rutas ni preguntas.
- D10 · Textos de stdout/stderr del comando: de desarrollo, fijos en el código en español (provisional, P3).
- D11 · Validación estricta de `questions.jsonl` y `baseline.json` (claves exactas, tipos) (P6).
- D12 · Aviso de revisión mínimo: la línea `summary` lleva `"review": "pending"` y la última línea de stdout es `revisión pendiente: <ruta relativa> (persona o /eval-runner @NN)`. Sin dashboards ni notificaciones externas.

### Pendientes para la etapa de refactorización (resueltos ahora, se revisarán)
- CA14 c explícito sin `baseline.json` y con reloj falso; CA11 asigna a `write_results` el armado de `summary` y la fecha; CA10 define claves extra y `providers` mal formado; CA4 define ids inválidos, tipos y no-`Outcome`; CA16 limita la regla a imports directos; dependencia del `Makefile` compartido anotada en Contexto; tamaño anotado en el límite.
