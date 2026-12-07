# Plan: @09 · Registro de vacíos y trazas (`logs/gaps.jsonl`, `logs/traces.jsonl`)
<!-- Archivo: docs/plans/09-gap-and-trace-log.md · Plantilla v1.3 -->
Spec: @09 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: el objetivo de la Beta exige que, sin cobertura, la API "registre el vacío en `logs/gaps.jsonl`". @08 entrega `retrieve()` → `{coverage, pages, missing}` y dejó fuera el registro (@08 "Fuera de alcance"); @05 dejó fuera las trazas de proveedor y latencia (`@new` sugerido "Trazas de llamadas al gateway"). Hoy no existe `api/gaplog.py` ni nada que escriba en `logs/`. Infraestructura: no sale de una pregunta de eval ni de una línea de `gaps.jsonl`.
- Este plan entrega **solo el escritor** de las dos bitácoras (módulo puro con E/S de archivo, probado en `tmp_path`). Quién lo llama y cuándo (decisión responder / `no_answer`, `POST /chat/stream`, medición de latencia, obtención del `access_id`) es del plan del chat; cómo obtener el proveedor que respondió es de otro plan (ver "Fuera de alcance").
- Depende de: @04 (`Settings.logs_dir`, variable `KB_LOGS_DIR`; no se modifica). Conoce por contrato, sin importarlos: `coverage ∈ full|partial|none` (@08 `COVERAGE_VALUES`), `wiki_tools.Page.path` (@06, ruta relativa POSIX), `RetrievalResult.missing` (@08: tupla de hasta `MAX_MISSING = 5` textos de hasta `MAX_MISSING_CHARS = 200` caracteres, ya recortados y sin vacíos) y `NavigatorError.reason` (@08).
- Toca contratos fijos: **sí, el contrato "Logs"** (ampliación, no cambio de forma de los demás). Además de los metadatos de CLAUDE.md (id de acceso, pregunta, rutas de páginas, coverage, proveedor, latencia):
  - P1 (respondida): se aceptan los campos técnicos `id` (vacíos), `ts`, `error` y `gap_id` (trazas). No son contenido.
  - P2 (respondida): se registra `missing` del navegador en ambas bitácoras. **Restricción:** `missing` **no** es metadato: es texto libre generado por el modelo después de leer páginas de la wiki (@08 `_sanitize_missing`), por lo que puede parafrasear contenido de la wiki. Es la única excepción a "nunca texto de la wiki" y queda acotada por validación (CA4), por el umbral de P8 (CA9) y por R5.
  - P8 (respondida): se acepta la excepción con un umbral: si el largo total del texto de `missing` supera `MAX_MISSING_TOTAL_CHARS = 1000` caracteres, se guarda **solo la cantidad** de aspectos faltantes (`missing: null`, `missing_count: N`), sin texto (CA9, Regla 1). Por eso se agrega el campo técnico `missing_count` (entero, siempre presente) en ambas bitácoras.
  - La línea "Logs" de CLAUDE.md la actualiza una persona al aprobar (este agente no edita CLAUDE.md): agregar `id`, `ts`, `error`, `gap_id`, `missing` (con el umbral de P8) y `missing_count`.
- Alcance (regla de tamaño): solo backend, 2 archivos (`api/gaplog.py`, `tests/test_09_gaplog.py`), sin dependencias. Tamaño **chico**.

## 1. Historia de usuario (Funcional)
- **Como** especialista que mantiene la wiki de la Beta
- **Quiero** que cada pregunta que la wiki no cubre (o cubre a medias) quede anotada con lo mínimo para ubicarla y con lo que faltó, y que cada consulta deje una huella de cuánto tardó y qué páginas usó
- **Para** saber qué páginas faltan escribir y detectar problemas de la Beta, sin que esas anotaciones copien el contenido de la wiki

### Criterios de aceptación (cada uno debe poder probarse)
Todos los tests usan `tmp_path` como `logs_dir` (sin `logs/` real, sin red, sin modelos; reglas 3 y 6) y un reloj fijo `now=lambda: datetime(2026, 12, 2, 10, 0, 0, 123000, tzinfo=timezone.utc)`; salvo que el CA diga otra cosa, `new_id=lambda: "g1"`. `TS = "2026-12-02T10:00:00.123+00:00"`. "Línea esperada" significa `json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"` con las claves en el orden de "Interfaz". Los textos de `missing` en tests son sintéticos (p. ej. `"aspecto uno"`, `"x" * 200`), nunca de `wiki/` (regla 7).

- [ ] CA1 · Vacío sin cobertura. Dado `w = LogWriter(tmp_path / "logs", now=…, new_id=lambda: "g1")` con `tmp_path / "logs"` inexistente, cuando se llama `w.record_gap(access_id="t-01", question="pregunta uno", coverage="none", pages=(), missing=())`, entonces devuelve `"g1"`, se crea el directorio y `gaps.jsonl` contiene exactamente la línea esperada de `{"id": "g1", "ts": TS, "access_id": "t-01", "question": "pregunta uno", "coverage": "none", "pages": [], "missing": [], "missing_count": 0}`. Una segunda llamada (con `access_id=None`) **agrega** una segunda línea con `"access_id": null` y la primera queda idéntica.
- [ ] CA2 · Vacío parcial y rechazo de `full`. (a) Dado `coverage="partial"`, `pages=("dom-a/alfa.md", "dom-b/gamma.md")` y `missing=("aspecto uno", "aspecto dos")`, entonces la línea tiene `"coverage": "partial"`, `"pages": ["dom-a/alfa.md", "dom-b/gamma.md"]`, `"missing": ["aspecto uno", "aspecto dos"]` y `"missing_count": 2`, ambas listas en el orden recibido. (b) Dado `coverage="full"`, `None`, `"FULL"` u `"otro"` (parametrizado), entonces lanza `ValueError` y `gaps.jsonl` no se crea.
- [ ] CA3 · Traza con pregunta. Dado `w` como en CA1, cuando se llama `w.record_trace(access_id="t-01", question="pregunta uno", coverage="partial", pages=("dom-a/alfa.md",), missing=("aspecto uno",), provider="prov-a", latency_ms=1234, error=None, gap_id="g1")`, entonces devuelve `True` y `traces.jsonl` contiene exactamente la línea esperada de `{"ts": TS, "access_id": "t-01", "question": "pregunta uno", "coverage": "partial", "pages": ["dom-a/alfa.md"], "missing": ["aspecto uno"], "missing_count": 1, "provider": "prov-a", "latency_ms": 1234, "error": null, "gap_id": "g1"}` (la pregunta siempre va en la traza, P4). Una traza de error (`coverage=None`, `pages=()`, `missing=()`, `provider=None`, `latency_ms=0`, `error="gateway_unavailable"`, `gap_id=None`) también se escribe, con la pregunta, con `"missing": []`, `"missing_count": 0` y con `null` / `[]` en los demás campos. `record_trace` no toca `gaps.jsonl` y `record_gap` no toca `traces.jsonl`.
- [ ] CA4 · Validación de entradas. Para cada entrada inválida (parametrizado por método y campo), entonces lanza `ValueError` antes de escribir (el archivo no se crea ni cambia) y `str(error)` no contiene la pregunta ni el texto de `missing`. Campos por método:
  - **En ambos** (`record_gap` y `record_trace`): `question`, `access_id`, `pages`, `missing`.
  - **Solo `record_trace`**: `coverage` (los inválidos de `record_gap` están en CA2 b), `provider`, `latency_ms`, `error`, `gap_id`.

  Valores inválidos:
  - `question`: `None`, `123`, `""`, `"   "`;
  - `access_id`: `""`, `"con espacio"`, `"a" * 65`, `"ñ"`, `7`;
  - `pages`: un `str` suelto (`"dom-a/alfa.md"`), elementos no `str` (un doble local `types.SimpleNamespace(path="dom-a/alfa.md", text="texto sintético")`; el test **no** importa `wiki_tools`), `"/abs/alfa.md"`, `"../alfa.md"`, `"dom-a/../alfa.md"`, `"dom-a/alfa.txt"`, `"dom a/alfa.md"`, `"a/" * 100 + "x.md"` (más de `MAX_PATH_CHARS`), `MAX_PAGES_LOGGED + 1` elementos válidos;
  - `missing` con largo total ≤ `MAX_MISSING_TOTAL_CHARS` (topes por elemento y cantidad, Regla 1 paso 3): un `str` suelto (`"aspecto uno"`), elementos no `str` (`7`, `None`), `""`, `"   "`, `"x" * (MAX_MISSING_CHARS + 1)` (total 201), `MAX_MISSING_LOGGED + 1` elementos `"aspecto uno"` (total 66);
  - `missing` con largo total > `MAX_MISSING_TOTAL_CHARS` pero con forma inválida (Regla 1 paso 1, se rechaza antes de medir): `("x" * 1001, "")`, `("x" * 1001, "   ")`, `("x" * 1001, 7)`;
  - `coverage` (solo `record_trace`): `"FULL"`, `""`, `"otro"`;
  - `provider`: `""`, `"a b"`, `"p" * 65`;
  - `latency_ms`: `-1`, `1.5`, `True`, `None`;
  - `error`: `""`, `"Gateway Unavailable"`, `"x" * 41`;
  - `gap_id`: `""`, `"con espacio"`.
- [ ] CA5 · Pregunta en una sola línea. (a) Dada `question="¿Línea 1?\n\"Línea 2\""`, entonces el archivo tiene **una** línea, `json.loads` de ella devuelve la pregunta original y los caracteres no ASCII quedan literales (`¿`, `í`), no como `\u00…`. (b) Dada una pregunta de `MAX_QUESTION_CHARS + 50` caracteres (`MAX_QUESTION_CHARS == 1000`), entonces `question` en la línea tiene exactamente los primeros 1000 caracteres (sin `strip()`) y `record_gap` devuelve igual el id de `new_id` (`"g1"`). Lo mismo aplica a `record_trace` (devuelve `True`).
- [ ] CA6 · Fallas de escritura sin excepción; solo `OSError`. Parametrizado: (a) `logs_dir` es un archivo regular; (b) `gaps.jsonl` (o `traces.jsonl`) es un directorio; (c) `gaps.jsonl` (o `traces.jsonl`) es un symlink a `tmp_path / "otro.txt"` con contenido `ORIG`. Cuando se llama `record_gap` / `record_trace` con entradas válidas, entonces devuelven `None` / `False`, no lanzan excepción y, en (c), `otro.txt` sigue con `ORIG`. (d) Dado `monkeypatch.setattr(gaplog.os, "write", f)` donde `f` lanza `RuntimeError("boom")`, cuando se llama `record_gap` / `record_trace` con entradas válidas, entonces el `RuntimeError` se propaga (prueba que solo se captura `OSError`). Los `ValueError` de CA4 también se propagan.
- [ ] CA7 · Solo metadatos (más `missing`) y aislamiento. (a) Dado `api/gaplog.py`, cuando un test lo analiza con `ast`, entonces sus imports (primer componente) están dentro de {`__future__`, `collections`, `dataclasses`, `datetime`, `json`, `os`, `pathlib`, `re`, `threading`, `typing`, `uuid`}; no importa `wiki_tools`, `navigator`, `coverage`, `gateway`, `providers`, `config`, `messages`, `logging` ni librerías de red; la cabecera de imports lleva `# @09 CA7`. (b) Dada una corrida de CA1 + CA3 + CA9, el conjunto de claves de cada línea es exactamente el de "Interfaz" (sin claves extra ni faltantes; `missing_count` siempre presente). (c) Dado un `gaps.jsonl` previo con contenido arbitrario no JSON (`"basura\n"`), cuando se llama `record_gap`, entonces la primera línea se conserva y se agrega la nueva (el escritor nunca lee ni reescribe el archivo).
- [ ] CA8 · Escrituras concurrentes en un proceso. Dado un mismo `LogWriter` con el **reloj fijo** del preámbulo y `new_id` **por defecto** (`uuid4().hex`), y 4 hilos que llaman 50 veces cada uno a `record_gap` con preguntas distintas, cuando terminan, entonces `gaps.jsonl` tiene exactamente 200 líneas, cada una es JSON válido con las claves de "Interfaz" y `"ts": TS`, y los 200 `id` son distintos y calzan con `^[0-9a-f]{32}$`.
- [ ] CA9 · Umbral de texto de `missing` (P8). `MAX_MISSING_TOTAL_CHARS == 1000`; el largo total es `sum(len(m) for m in missing)` sobre los elementos tal como se reciben (sin `strip()` ni recorte). Parametrizado por método (`record_gap` con `coverage="partial"` y `record_trace` con `coverage="partial"`, resto como CA1/CA3):
  - (a) Justo en el umbral: dado `missing=("x" * 200,) * 5` (total 1000), entonces la línea tiene `"missing": ["x"*200, …]` (los 5 textos, en orden) y `"missing_count": 5`.
  - (b) Uno sobre el umbral, misma cantidad: dado `missing=("x" * 200,) * 4 + ("y" * 201,)` (total 1001), entonces no lanza excepción, `record_gap` devuelve `"g1"` / `record_trace` devuelve `True`, y la línea tiene `"missing": null` y `"missing_count": 5`.
  - (c) Uno sobre el umbral por cantidad: dado `missing=("x" * 200,) * 5 + ("z",)` (total 1001, 6 elementos), entonces `"missing": null` y `"missing_count": 6`.
  - (d) En (b) y (c), el texto crudo de la línea no contiene `"x" * 200`, `"y" * 201` ni `"z"` como valor de `missing` (se comprueba con `json.loads(line)["missing"] is None` y con `"xxxxxxxxxx" not in line`), y el conjunto de claves es el de "Interfaz".

### Qué NO debe ocurrir ni revelarse
- [ ] Nunca se escribe texto de páginas de la wiki por esta vía: `pages` solo acepta rutas relativas con el formato de `PAGE_PATH_RE` (sin espacios), y el módulo no recibe objetos `Page` ni importa `wiki_tools`.
- [ ] `missing` es el único texto libre además de la pregunta: solo se escribe como lista de hasta `MAX_MISSING_LOGGED` textos de hasta `MAX_MISSING_CHARS` caracteres y con largo total ≤ `MAX_MISSING_TOTAL_CHARS`; si el total supera 1000 caracteres, **no se escribe ningún texto de `missing`**, solo `missing_count` (P2, P8, R5). No se escriben respuestas del modelo, nombres de modelo, prompts, encabezados HTTP ni IP.
- [ ] El módulo no lee `.env`, no lee `logs/traces.jsonl` ni `logs/gaps.jsonl` (solo agrega), no usa `logging` ni imprime en consola, y no lanza excepciones con la pregunta ni con `missing` en el mensaje.
- [ ] No se agregan cuentas, sesiones, historial, Postgres, tokens/credenciales de acceso ni rotación/retención/dashboards de logs (fuera de la Beta; P6, P7).
- [ ] No se modifican `api/config.py`, `api/main.py`, `api/navigator.py`, `api/coverage.py`, `api/gateway.py`, `api/providers/`, `messages/es-CL.yaml`, `.gitignore` (ya ignora `logs/*`) ni `Makefile`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Caso sin cobertura: `record_gap(access_id="t-01", question="pregunta uno", coverage="none", pages=(), missing=())` | devuelve el id; una línea nueva en `gaps.jsonl` con `"coverage":"none","pages":[],"missing":[],"missing_count":0`. El mensaje `no_answer` de `messages/es-CL.yaml` lo envía el plan del chat, no este módulo |
| Cobertura parcial con `alfa` y un aspecto faltante | línea en `gaps.jsonl` con `"coverage":"partial","pages":["dom-a/alfa.md"],"missing":["aspecto uno"],"missing_count":1` |
| `record_gap(..., coverage="full")` | `ValueError`; no se escribe |
| Traza de una consulta respondida | línea en `traces.jsonl` con pregunta, proveedor, latencia, páginas, `missing`, `missing_count` y `gap_id` (`null` si no hubo vacío) |
| `pages=("dom-a/alfa.md con texto de la página",)` | `ValueError` (no calza con `PAGE_PATH_RE`) |
| `missing=("x" * 201,)` (total 201) | `ValueError` (más de `MAX_MISSING_CHARS`, bajo el umbral total) |
| `missing=("x" * 200,) * 5` (total 1000) | se escriben los 5 textos; `"missing_count":5` |
| `missing=("x" * 200,) * 4 + ("y" * 201,)` (total 1001) | `"missing":null,"missing_count":5`; sin texto de `missing` |
| `logs/gaps.jsonl` es symlink o el disco falla | `record_gap` devuelve `None`, sin excepción; el archivo apuntado no cambia |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/gaplog.py` (docstrings con `@09 CAx`; imports `# @09 CA7`)
```python
GAPS_FILENAME: str = "gaps.jsonl"
TRACES_FILENAME: str = "traces.jsonl"
GAP_COVERAGE: tuple[str, ...] = ("partial", "none")             # P3
TRACE_COVERAGE: tuple[str, ...] = ("full", "partial", "none")   # = @08 COVERAGE_VALUES, sin importarlo
MAX_QUESTION_CHARS: int = 1000                                   # P5 (ver D6)
MAX_PAGES_LOGGED: int = 20
MAX_PATH_CHARS: int = 200
MAX_MISSING_LOGGED: int = 5                                      # P2; = @08 MAX_MISSING, sin importarlo
MAX_MISSING_CHARS: int = 200                                     # P2; = @08 MAX_MISSING_CHARS, sin importarlo
MAX_MISSING_TOTAL_CHARS: int = 1000                              # P8: > umbral → solo missing_count (ver D7)
ACCESS_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")             # P6: id opaco (p. ej. hash hex)
PAGE_PATH_RE = re.compile(r"^(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*[A-Za-z0-9_-][A-Za-z0-9._-]*\.md$")
PROVIDER_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
ERROR_RE = re.compile(r"^[a-z][a-z_]{0,39}$")                    # p. ej. reasons de NavigatorError
GAP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

class LogWriter:
    def __init__(self, logs_dir: Path,
                 now: Callable[[], datetime] | None = None,     # por defecto datetime.now(timezone.utc)
                 new_id: Callable[[], str] | None = None) -> None: ...  # por defecto uuid4().hex
    def record_gap(self, *, access_id: str | None, question: str, coverage: str,
                   pages: Sequence[str], missing: Sequence[str]) -> str | None: ...
                   # @09 CA1 CA2 CA4 CA5 CA6 CA8 CA9
    def record_trace(self, *, access_id: str | None, question: str, coverage: str | None,
                     pages: Sequence[str], missing: Sequence[str], provider: str | None,
                     latency_ms: int, error: str | None, gap_id: str | None) -> bool: ...
                     # @09 CA3 CA4 CA5 CA6 CA9
```

Líneas JSONL (orden exacto de claves; `json.dumps(..., ensure_ascii=False, separators=(",", ":"))` + `"\n"`):
- `gaps.jsonl`: `{"id", "ts", "access_id", "question", "coverage", "pages", "missing", "missing_count"}`
- `traces.jsonl`: `{"ts", "access_id", "question", "coverage", "pages", "missing", "missing_count", "provider", "latency_ms", "error", "gap_id"}`
- `missing` es `list[str]` (posiblemente vacía) o `null` (solo cuando se superó el umbral de P8); `missing_count` es siempre `int >= 0` e igual a `len(missing)` recibido.

Reglas:
1. Validación (antes de tocar el disco; `ValueError` con mensaje fijo por campo, p. ej. `"invalid question"`, `"invalid pages"`, `"invalid missing"`, sin el valor recibido):
   - `question`: `str` y no vacía tras `strip()`; se guarda tal cual, cortada a `MAX_QUESTION_CHARS`. Es parámetro obligatorio de ambos métodos, así que toda traza la incluye siempre (P4: "si la traza no la trae, se incorpora" queda garantizado por la firma, sin rama condicional).
   - `access_id`, `provider`, `error`, `gap_id`: `None` o `str` que calza con su regex.
   - `pages`: secuencia que no sea `str`/`bytes`, de hasta `MAX_PAGES_LOGGED` elementos `str`, cada uno con `len <= MAX_PATH_CHARS`, que calza con `PAGE_PATH_RE` y sin segmentos `.` ni `..`; se guarda como lista en el orden recibido.
   - `missing` (P2, P8), en este orden:
     1. Forma: secuencia que no sea `str`/`bytes`, con elementos `str` no vacíos tras `strip()`; si no → `ValueError`.
     2. Umbral: `total = sum(len(m) for m in missing)` (caracteres Unicode según `len` de Python, sobre los elementos tal como se reciben, sin `strip()` ni recorte). Si `total > MAX_MISSING_TOTAL_CHARS` → se guarda `"missing": null` y `"missing_count": len(missing)`, sin aplicar los topes del paso 3 y sin excepción (CA9 b, c).
     3. Topes (solo si `total <= MAX_MISSING_TOTAL_CHARS`): hasta `MAX_MISSING_LOGGED` elementos, cada uno con `len <= MAX_MISSING_CHARS`; si no → `ValueError` (CA4). Si pasa, se guarda como lista en el orden recibido, sin recortar, y `"missing_count": len(missing)` (CA9 a).
     - Nota: el umbral se evalúa **antes** de los topes por elemento y cantidad porque, con los topes actuales (5 × 200 = 1000), un `missing` que los cumpla nunca supera 1000 caracteres; si el umbral se midiera después, la regla de P8 sería inalcanzable. Ver D7 y P9.
   - `coverage`: en `GAP_COVERAGE` (`record_gap`) o `None` / en `TRACE_COVERAGE` (`record_trace`).
   - `latency_ms`: `int` (no `bool`) `>= 0`.
2. `ts = now().astimezone(timezone.utc).isoformat(timespec="milliseconds")`.
3. Escritura: bajo un `threading.Lock` de la instancia; `logs_dir.mkdir(parents=True, exist_ok=True)`; `os.open(path, O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW, 0o600)`; la línea codificada en UTF-8 se escribe completa con `os.write` (repitiendo si es parcial) y se cierra el descriptor. Solo `OSError` en este paso → `record_gap` devuelve `None`, `record_trace` devuelve `False` (CA6 a–c); cualquier otra excepción se propaga (CA6 d). El módulo nunca abre los archivos para leer.
4. `record_gap` devuelve el `id` generado; el plan del chat lo pasa como `gap_id` a `record_trace` para unir ambas líneas.

Uso previsto (lo implementa el plan del chat, no este): `LogWriter(load_settings().logs_dir)`; `pages=[p.path for p in result["pages"]]`; `missing=result["missing"]`; `record_gap` cuando `coverage` esté en `GAP_COVERAGE` (P3: `partial` y `none`); `record_trace` una vez por consulta, también ante `NavigatorError` con `error=error.reason`, `coverage=None`, `pages=()`, `missing=()`.

### Archivos a crear / modificar
- `api/gaplog.py` (crear)
- `tests/test_09_gaplog.py` (crear)
- `messages/es-CL.yaml`: **no** se modifica (sin textos al usuario).
- `eval/questions.jsonl`: no aplica (el registro no cambia respuestas).
- `CLAUDE.md` (línea "Logs"): no la toca este plan; la actualiza una persona al aprobar (P1, P2, P8), incluyendo `missing_count` y el umbral de 1000 caracteres.

### Dependencias
Ninguna. Solo biblioteca estándar.

### Casos borde
- `logs_dir` inexistente → se crea (CA1); `logs_dir` es archivo → `None`/`False` (CA6).
- Archivo previo con líneas corruptas → no importa, solo se agrega (CA7 c).
- Pregunta o `missing` con saltos de línea, comillas o emojis → una sola línea JSON válida (CA5).
- `pages=()` con `coverage="partial"` → se acepta (la consistencia `partial` ⇒ páginas la garantiza @08, no este módulo).
- `missing=()` con `coverage="none"` → se acepta, `"missing":[]`, `"missing_count":0` (@08 devuelve `missing` vacío cuando no seleccionó páginas).
- `missing` con total exactamente 1000 → se escribe el texto (CA9 a); 1001 → solo cantidad (CA9 b, c). El largo se mide con `len` (puntos de código), no en bytes UTF-8: un emoji cuenta 1.
- `missing` con total > 1000 y un elemento vacío o no `str` → `ValueError` (la forma se valida antes del umbral; CA4).
- `missing` con total ≤ 1000 pero 6 elementos o un elemento de 201 → `ValueError`, no solo cantidad (CA4; ver P9).
- `now()` devuelve un `datetime` sin zona → `astimezone` lo interpreta como hora local; el reloj por defecto siempre es UTC.
- Varios procesos (workers de uvicorn) escribiendo a la vez → el lock es por proceso; `O_APPEND` con una sola escritura mantiene las líneas enteras en Linux para tamaños habituales, pero no está garantizado para líneas muy largas (R1).
- Disco lleno a mitad de la línea → puede quedar una línea truncada; quien lea el archivo debe saltar líneas inválidas (R1).

### Riesgos
- R1 · Atomicidad entre procesos no garantizada para líneas largas; mitigado por `MAX_QUESTION_CHARS`, `MAX_PAGES_LOGGED`, los topes de `missing` y `MAX_MISSING_TOTAL_CHARS` (el texto de `missing` por línea nunca supera 1000 caracteres). Si la Beta corre con varios workers, revisar en pruebas funcionales.
- R2 · La pregunta del tester se guarda tal cual en ambas bitácoras (P4): puede contener datos personales que el tester escriba. Lo permite el contrato de CLAUDE.md; la retención queda para etapas posteriores (P7).
- R3 · El proveedor que respondió no lo expone hoy `Gateway.call` (devuelve `str`); hasta que exista ese plan, el chat registrará `provider=None` (ver "Fuera de alcance").
- R4 · Una falla de escritura solo se refleja en el valor devuelto; si el chat no lo revisa, el vacío se pierde en silencio.
- R5 · `missing` es texto generado por el modelo tras leer páginas de la wiki y puede parafrasear su contenido (restricción de P2). Topes: 5 × 200 caracteres y umbral total de 1000 (P8: por encima, solo cantidad). El escritor no puede verificar que no sea texto de la wiki; queda como excepción declarada al contrato "Logs" (P8). Además `missing` se duplica en `gaps.jsonl` y `traces.jsonl`. **Efecto práctico del umbral:** con la salida actual de @08 (`MAX_MISSING = 5`, `MAX_MISSING_CHARS = 200`, ya recortada) el total nunca pasa de 1000, así que hoy el umbral no se activa con datos reales; solo actúa como resguardo si @08 cambia sus topes o si otro llamador pasa `missing` más largo (P9).

### Fuera de alcance de este ticket
- Llamar a `LogWriter` desde `POST /chat/stream`, medir la latencia y decidir responder / `no_answer` → **plan del chat** (`@new` sugerido en @08: "Respuesta citada y /chat/stream").
- Exponer qué proveedor respondió y los intentos de respaldo sin cambiar `call(tier, messages, tools=None, stream=False)` → **`@new` sugerido: "Proveedor que respondió y respaldos en trazas"** (toca `api/gateway.py`; eval obligatoria allí).
- Origen y cálculo del `access_id` (P6): en la Beta es un id opaco (p. ej. un hash); este módulo solo valida su forma y no lo calcula. De dónde lo saca la API → plan del chat. Tokens o credenciales para identificar testers/clientes → etapas posteriores (MVP en adelante), fuera de la Beta.
- Rotación, retención y borrado de `logs/` (P7: se discutirán en etapas posteriores); lectura o resumen de vacíos para especialistas (lo hace la skill `wiki-authoring-beta`); dashboards (fuera de la Beta).
- Editar la línea "Logs" de CLAUDE.md (lo hace una persona).
- Cambiar los topes de `missing` en @08 (`api/navigator.py`); si P9 lo pide, va en otro plan.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @09`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @09` (al menos uno por CA, etiquetados `@09 CAx`) — `make test` en verde, sin red.
- [ ] `/eval-runner @09`: **no obligatorio** (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @09` sin hallazgos bloqueantes (regla 8 del revisor: logs sin contenido; `missing` como excepción declarada con umbral de P8, R5).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@09]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible hasta el plan del chat); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/gaplog.py` | constantes (`GAPS_FILENAME`, `TRACES_FILENAME`, `GAP_COVERAGE`, `TRACE_COVERAGE`, `MAX_QUESTION_CHARS`, `MAX_PAGES_LOGGED`, `MAX_PATH_CHARS`, `MAX_MISSING_LOGGED`, `MAX_MISSING_CHARS`, `*_RE`) | CA2, CA4, CA5 | hecho |
| código | `api/gaplog.py` | constante `MAX_MISSING_TOTAL_CHARS` (P8) | CA9 | hecho |
| código | `api/gaplog.py` | `LogWriter.__init__()` (reloj e id inyectables, lock) | CA1, CA8 | hecho |
| código | `api/gaplog.py` | `LogWriter.record_gap()` (incluye `missing_count`) | CA1, CA2, CA4, CA5, CA6, CA8, CA9 | hecho |
| código | `api/gaplog.py` | `LogWriter.record_trace()` (incluye `missing_count`) | CA3, CA4, CA5, CA6, CA9 | hecho |
| código | `api/gaplog.py` | validación y escritura comunes (`_validate_*`, `_append_line()`) | CA4, CA5, CA6, CA7 | hecho |
| código | `api/gaplog.py` | validación de `missing` con umbral (`_validate_missing()` → `(lista \| None, cantidad)`) | CA4, CA9 | hecho |
| código | `api/gaplog.py` | imports del módulo (`# @09 CA7`) | CA7 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca1_gap_none_appended` | CA1 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca2_gap_partial_and_full_rejected` (parametrizado) | CA2 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca3_trace_line_and_error_trace` | CA3 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca4_invalid_inputs_nothing_written` (parametrizado por método y campo; incluye `missing` de forma inválida sobre el umbral) | CA4 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca5_question_single_line_and_truncated` | CA5 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca6_write_failures_return_falsy` (parametrizado a–c) | CA6 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca6_non_oserror_propagates` (d) | CA6 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca7_metadata_only_and_isolation` | CA7 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca8_concurrent_appends` | CA8 | hecho |
| test | `tests/test_09_gaplog.py` | `test_09_ca9_missing_total_threshold` (parametrizado por método y casos a–c: 1000 / 1001 / 1001 con 6 elementos) | CA9 | hecho |

Notas: sin prompts, sin claves de `messages/es-CL.yaml` y sin preguntas de eval en este plan. `tests/test_07_eval_harness.py` (líneas ~1099, ~1150, ~1153) contiene el texto `@09` solo como ejemplo de subconjunto de eval dentro de los tests de @07; **no** es entregable de @09 y aparecerá en `grep -rn "@09"`.

## 5. Preguntas abiertas y decisiones
### Preguntas respondidas
- P1 · ¿Se aceptan los campos técnicos `id`, `ts`, `error` y `gap_id`? → **Respondida:** "se aceptan". Aplicado en Interfaz y §0.
- P2 · ¿Se registran los `missing` del navegador? → **Respondida:** "registrar ambos". Interpretación: en `gaps.jsonl` y en `traces.jsonl`. Verificado en `api/navigator.py` (@08): `missing` no son metadatos sino texto libre del modelo (hasta 5 × 200 caracteres); queda como restricción (R5, P8) y acotado por validación (CA4) y umbral (CA9).
- P3 · ¿`partial` también es vacío? → **Respondida:** "registrar ambas". `GAP_COVERAGE = ("partial", "none")` (CA1, CA2).
- P4 · ¿Las trazas incluyen la pregunta? → **Respondida:** "si no existe dentro de la traza incorporar vía flujos condicionales, pseudocódigo: if(!pregunta){incorporar pregunta al log}". Interpretación: la traza siempre lleva la pregunta; como `question` es obligatoria en `record_trace`, siempre se incorpora (CA3, Regla 1).
- P5 · ¿`MAX_QUESTION_CHARS = 1000`? → **Respondida:** "documentar selección y aplicar". Ver D6.
- P6 · ¿Qué es el id de acceso? → **Respondida:** "sería un identificador para potencial uso de identificación de usuarios durante procesos de QA y evaluación por parte de clientes. De momento un id opaco (hash) es más que suficiente; luego se atribuirán tokens o credenciales similares para tal propósito en etapas posteriores (MVP en adelante)." Aplicado: `ACCESS_ID_RE` acepta un id opaco (un hash hex de hasta 64 caracteres calza); sin cuentas ni sesiones; tokens fuera de alcance.
- P7 · ¿Retención o borrado de `logs/`? → **Respondida:** "reglas de borrado serán discutidas en etapas posteriores". Fuera de alcance (R2).
- P8 · ¿Se confirma la excepción de `missing` (topes 5 × 200, R5) al contrato "Logs", o se registra solo la cantidad? → **Respondida:** "aceptar guardar solo cantidad en textos de más de 1000 caracteres." Interpretación: se acepta guardar el texto de `missing` en ambas bitácoras con los topes `MAX_MISSING_LOGGED = 5` y `MAX_MISSING_CHARS = 200`; si el largo total (suma de `len` de los elementos) supera `MAX_MISSING_TOTAL_CHARS = 1000`, se guarda solo `missing_count` y `missing: null`. Aplicado en §0, Interfaz (Regla 1), CA1–CA3 (campo `missing_count`), CA4, CA7 b, CA9 nuevo, "Qué NO debe ocurrir", R1, R5 y D7. La actualización de la línea "Logs" de CLAUDE.md la hace una persona.
- P9 · ¿Umbral como resguardo o otra regla? → **Respondida:** "Dejar como resguardo". Se mantiene D7: > 1000 en total → solo cantidad; bajo 1000, `missing` fuera de topes → `ValueError`. La persona confirmó además que la aprobación cubre los cambios de P8.

### Preguntas abiertas
- Ninguna.

<!-- Texto original de P9, conservado como referencia:
- [PREGUNTA P9: con los topes actuales de @08 (5 × 200), el texto de `missing` nunca supera 1000 caracteres, por lo que el umbral de P8 hoy no se activa con datos reales; este plan lo aplica **antes** de los topes por elemento (D7) para que sea alcanzable y comprobable. ¿Se mantiene así (umbral como resguardo; bajo 1000, un `missing` fuera de topes sigue siendo `ValueError`), o se prefiere otra regla? Alternativas: (a) cualquier `missing` que no cumpla los topes se guarda como solo cantidad en vez de `ValueError`; (b) un umbral menor a 1000 que sí se active con la salida de @08 (el valor lo define una persona).]
-->

### Decisiones de diseño (propuestas; se confirman al aprobar)
- D1 · Un solo módulo `api/gaplog.py` (el del mapa del repo) escribe ambas bitácoras con una clase `LogWriter`; reloj e id inyectables para tests deterministas.
- D2 · Entradas tipadas y validadas por patrón: `pages` son rutas, no objetos `Page`; así es imposible pasar texto de páginas por error. `missing` se acota por cantidad, largo por elemento y largo total.
- D3 · Fallar abierto en el disco (solo `OSError` → `None`/`False`) y cerrado en los datos (`ValueError`) y en errores inesperados (se propagan): un problema de disco no debe tumbar la respuesta al tester; un dato inválido es error de programación.
- D4 · Solo agregar (`O_APPEND`), nunca leer ni reescribir; `O_NOFOLLOW` y permisos `0o600` en archivos nuevos.
- D5 · Sin `logging` ni salida a consola: el único destino es `logs/`, para no filtrar preguntas a los logs del contenedor.
- D6 · `MAX_QUESTION_CHARS = 1000` (P5): propuesto por este plan y aceptado por la persona. Motivos: (1) 1000 caracteres alcanzan para una pregunta larga de varios párrafos, más de lo que se espera en un chat de consulta, de modo que en la práctica no se corta información útil; (2) acota el tamaño de cada línea JSONL, lo que reduce el riesgo de líneas mezcladas entre procesos (R1) y el volumen de datos personales guardados (R2); (3) el corte solo afecta al registro, no a la pregunta que procesa el chat. Si el plan del chat limita el largo de entrada a un valor menor, este tope queda como resguardo.
- D7 · Umbral de `missing` (P8): `MAX_MISSING_TOTAL_CHARS = 1000`, comparación estricta (`> 1000` → solo cantidad; `== 1000` → texto), medido como `sum(len(m))` sobre los elementos tal como se reciben, después de validar la forma y **antes** de los topes por elemento y cantidad (con 5 × 200 el máximo bajo topes es exactamente 1000, así que medirlo después lo haría inalcanzable). `missing_count` va siempre en la línea (también con texto) para que todas las líneas tengan las mismas claves (CA7 b) y quien lea el archivo no dependa de si se superó el umbral. Sin recorte: este módulo no trunca `missing` (los datos fuera de topes bajo el umbral son error de programación, D3).
