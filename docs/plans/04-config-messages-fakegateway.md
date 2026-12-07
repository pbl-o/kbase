# Plan: @04 · Configuración central, catálogo de mensajes y FakeGateway
<!-- Archivo: docs/plans/04-config-messages-fakegateway.md · Plantilla v1.3 -->
Spec: @04 · Estado: aprobado · Autor funcional: dev-p · Dev: dev-p · Fecha: 2026-12-01

## 0. Contexto
- Problema: los planes que vienen (gateway, navigator, coverage, gaplog, `POST /chat/stream`) necesitan tres piezas comunes que aún no existen:
  1. Un único lugar que diga dónde están `wiki/`, `logs/`, `messages/`, `prompts/` y `api/chains.yaml`.
  2. Un cargador de `messages/es-CL.yaml` para que ningún texto al usuario quede escrito en el código (CLAUDE.md, "Contratos fijos").
  3. El doble de pruebas `FakeGateway` en `tests/fakes.py`, que `/test-writer` ya exige (`.claude/agents/test-writer.md`, "Reglas") para que los tests no llamen a proveedores ni a la red (regla 3 de CLAUDE.md).
- No sale de una pregunta de eval ni de `gaps.jsonl`: es infraestructura.
- Depende de: @01 (app y herramientas del API) · Toca contratos fijos: ninguno. `FakeGateway` **imita** la firma `call(tier, messages, tools=None, stream=False)` y `tier ∈ fast|smart` sin cambiarla; no crea `api/gateway.py`.
- Impacto en otro plan: agregar `pyyaml` rompe `test_01_ca1_dependencies_and_uv_settings` (espera exactamente `{"fastapi"}`). Este plan ajusta esa expectativa; la persona lo aceptó (P4).
- Dependencias futuras (no se resuelven aquí):
  - Redirigir `wiki_dir` por defecto desde la wiki falsa (`tests/fixtures/wiki`) a la wiki real, cuando esta se implemente (P3, P5).
  - Fijar `KB_ROOT` (y las demás `KB_*`) dentro del contenedor en el plan de Docker; afecta los valores por defecto de CA1.
  - Revisar y refactorizar el manejo provisional de `KB_ROOT` relativo (P6).
- Decisiones: D1–D7 (sección 5) las propuso spec-creator y la persona las **confirmó** ("confirmo"). P1–P6 respondidas.

> **Nota sobre la ruta de la wiki falsa (P5):** `tests/fixtures/wiki` es una ruta **provisional**. La eligió Claude (spec-creator) por encargo de la persona ("inventa un nombre de ruta y coméntala en el spec"), reutilizando la carpeta que ya existe con `.gitkeep`. Se redirigirá a la wiki real en un plan futuro.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** tener en un solo lugar las rutas del proyecto, los textos que ve el usuario y un modelo de mentira para las pruebas
- **Para** que los próximos planes no repitan rutas ni textos en el código y se puedan probar sin internet ni gasto de tokens

### Criterios de aceptación (cada uno debe poder probarse)
Configuración (`api/config.py`)
- [ ] CA1 · Dado un entorno sin variables `KB_*`, cuando se llama `load_settings({})`, entonces devuelve `Settings` con `repo_root == Path(api/config.py).resolve().parents[1]`, `wiki_dir == repo_root/"tests"/"fixtures"/"wiki"` (provisional, ver nota P5), `logs_dir == repo_root/"logs"`, `messages_path == repo_root/"messages"/"es-CL.yaml"`, `prompts_dir == repo_root/"prompts"` y `chains_path == repo_root/"api"/"chains.yaml"`.
- [ ] CA2 · Variables de entorno:
  - a) Dado `env = {"KB_ROOT": str(tmp_path)}` (absoluto), cuando se llama `load_settings(env)`, entonces `repo_root == tmp_path` y las cinco rutas derivadas cuelgan de `tmp_path` con los mismos sufijos de CA1 (p. ej. `wiki_dir == tmp_path/"tests"/"fixtures"/"wiki"`).
  - b) Dado además `KB_WIKI_DIR`, `KB_LOGS_DIR` o `KB_MESSAGES_PATH`: si el valor es absoluto se usa tal cual; si es relativo se resuelve contra `repo_root`; si es `""` se trata como no definido. Solo cambia la ruta sobrescrita.
  - c) **Provisional (P6):** dado `KB_ROOT` relativo (p. ej. `"rel"`) y el directorio actual en `tmp_path` (`monkeypatch.chdir`), cuando se llama `load_settings({"KB_ROOT": "rel"})`, entonces `repo_root == (tmp_path/"rel").resolve()` (se resuelve con `Path(valor).resolve()` contra el directorio actual) y las rutas derivadas cuelgan de él. Un `KB_ROOT` `""` se trata como no definido.
- [ ] CA3 · Dado un `Settings` cualquiera, cuando se intenta asignar un atributo, entonces se lanza `dataclasses.FrozenInstanceError`; y dado `load_settings()` sin argumento, entonces lee `os.environ` (comprobable con `monkeypatch.setenv`).
- [ ] CA4 · Dado `KB_ROOT` apuntando a un directorio de `tmp_path` que contiene un archivo `.env` con `KB_WIKI_DIR=/otra/ruta`, o a una ruta que no existe, cuando se llama `load_settings({"KB_ROOT": …})`, entonces no lanza error y `wiki_dir == Path(KB_ROOT)/"tests"/"fixtures"/"wiki"` (no lee `.env` ni toca el disco).

Catálogo de mensajes (`api/messages.py`)
- [ ] CA5 · Dado un YAML sintético en `tmp_path` con `no_answer: "texto A"`, `otra_clave: ""` y `nula: null`, cuando se llama `load_messages(path)`, entonces `catalog.get("no_answer") == "texto A"`, `catalog.get("otra_clave") == ""`, `catalog.get("nula") == ""` (D7), y `catalog.get("inexistente")` lanza `MissingMessageError` (subclase de `KeyError`) cuyo mensaje incluye `"inexistente"`.
- [ ] CA6 · Dado un archivo que no existe, un YAML vacío o cuyo nivel superior no es un mapa, una clave que no es texto, un valor que no es texto ni `null` (p. ej. número o lista), un YAML sin la clave `no_answer`, o un YAML con una etiqueta `!!python/object…`, cuando se llama `load_messages(path)`, entonces lanza `MessageCatalogError`, sin construir objetos Python arbitrarios (se usa `yaml.safe_load`), y el mensaje de error incluye la ruta y, si aplica, la clave, pero nunca el valor del texto. Un valor `""` o `null` **no** es error en este plan (D7).
- [ ] CA7 · Dado el archivo real `messages/es-CL.yaml`, cuando un test llama `load_messages(load_settings({}).messages_path)`, entonces carga sin error, la clave `no_answer` existe, su valor en el YAML es `''` o `null`, `get("no_answer")` devuelve un `str` (hoy `""`), y la línea inmediatamente anterior a `no_answer:` en el archivo es `# @04 CA7`.

Doble de pruebas (`tests/fakes.py`)
- [ ] CA8 · Dado `FakeGateway(script=[Reply(["Ho", "la"])])`:
  - a) cuando se llama `call("fast", msgs, tools=t, stream=False)`, entonces devuelve `"Hola"` y `fake.calls[-1] == {"tier": "fast", "messages": msgs, "tools": t, "stream": False}`;
  - b) con un guion nuevo igual, cuando se llama `call("fast", msgs, tools=t, stream=True)`, entonces devuelve un iterador que entrega `"Ho"` y luego `"la"`, y `fake.calls[-1] == {"tier": "fast", "messages": msgs, "tools": t, "stream": True}`.
  - En a) y b), `messages` y `tools` se registran como copias profundas (mutar `msgs` o `t` después no cambia lo registrado); `tools=None` se registra como `None`.
- [ ] CA9 · Dado un `FakeGateway`, cuando se llama con `tier` distinto de `"fast"` o `"smart"`, entonces lanza `ValueError`, **no** registra la llamada y no consume el guion; y cuando el guion está agotado y `tier` es válido, entonces la llamada **sí** queda registrada en `calls` y luego se lanza `AssertionError` con un mensaje que contiene `"script exhausted"`.
- [ ] CA10 · Dado un paso `Fail(err)`, cuando se llama `call` con `stream=False` o con `stream=True`, entonces lanza `err` al llamar, antes de entregar tokens; y dado `FailMidStream(["a", "b"], err)`, cuando se llama con `stream=True`, entonces el iterador entrega `"a"`, `"b"` y luego lanza `err`; con `stream=False` lanza `err` directamente. Todas esas llamadas quedan registradas en `calls`.
- [ ] CA11 · Dados los errores de `tests/fakes.py`, cuando se instancian, entonces `FakeProviderError().status is None`, `FakeProviderError(418).status == 418`, `FakeRateLimit().status == 429`, `FakeServerError().status == 500`, `FakeServerError(503).status == 503`, `FakeServerError(599).status == 599`, `FakeServerError(499)` y `FakeServerError(600)` lanzan `ValueError` (solo 500–599 inclusive), `FakeBadRequest().status == 400`, `FakeAuthError().status == 401`, `FakeTimeout().status is None`, y todos son subclase de `FakeProviderError` (subclase de `Exception`).

Aislamiento y dependencias
- [ ] CA12 · Dados `api/config.py`, `api/messages.py` y `tests/fakes.py`, cuando un test los analiza con `ast`, entonces los módulos importados de primer nivel están dentro de estas listas: `config` ⊆ {`__future__`, `os`, `dataclasses`, `pathlib`, `collections`, `typing`}; `messages` ⊆ {`__future__`, `dataclasses`, `pathlib`, `collections`, `typing`, `yaml`}; `fakes` ⊆ {`__future__`, `copy`, `dataclasses`, `collections`, `typing`}. Es una restricción sobre cada módulo completo, sin símbolo propio; se etiqueta con `# @04 CA12` en la cabecera de imports de cada archivo.
- [ ] CA13 · Dado `api/pyproject.toml`, cuando un test lo lee con `tomllib`, entonces los nombres de `[project].dependencies` son exactamente `{"fastapi", "pyyaml"}`, y leído como texto, la línea inmediatamente anterior a `dependencies = …` es `# @04 CA13` (la línea 1, `# @01 CA1`, no se mueve). Además, en `tests/test_01_api_base.py` el assert de `test_01_ca1_dependencies_and_uv_settings` (hoy línea 63, `assert deps == {"fastapi"}`) pasa a `assert deps == {"fastapi", "pyyaml"}  # @04 CA13`; el resto de sus comprobaciones no cambia.

### Qué NO debe ocurrir ni revelarse
- [ ] `load_settings` no lee `.env`, no lee ni escribe archivos y no crea directorios.
- [ ] `load_messages` no usa `yaml.load` ni `yaml.unsafe_load`; los errores nunca incluyen el texto de un mensaje.
- [ ] Ningún texto al usuario queda escrito en `api/`: solo claves de `messages/es-CL.yaml`. Spec-creator no redacta el texto de `no_answer`.
- [ ] `tests/fakes.py` no importa SDKs de proveedores, `socket`, `http`, `urllib`, `httpx` ni nada de `api/providers/`.
- [ ] No se crea `api/gateway.py`, no se cambia `api/main.py` y no se agregan rutas.
- [ ] No se usa contenido real de `wiki/` en fixtures ni en `tests/fixtures/wiki`; este plan no agrega páginas a esa carpeta.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `load_settings({})` | rutas bajo la raíz del repo; `wiki_dir == <repo>/tests/fixtures/wiki` (provisional) |
| `load_settings({"KB_ROOT": "/srv/kb", "KB_LOGS_DIR": "/var/kb-logs"})` | `wiki_dir == /srv/kb/tests/fixtures/wiki`, `logs_dir == /var/kb-logs`, `messages_path == /srv/kb/messages/es-CL.yaml` |
| `load_settings({"KB_ROOT": "rel"})` con directorio actual `/tmp/x` | `repo_root == /tmp/x/rel` (provisional, P6) |
| `load_settings({"KB_WIKI_DIR": ""})` | igual que sin la variable |
| Caso sin cobertura (aplicado a este plan): `catalog.get("no_answer")` sobre el archivo real | `""` mientras el dueño de la KB no escriba el texto (ver riesgo R1) |
| YAML con `x: null` | `get("x") == ""` |
| `catalog.get("clave_que_no_existe")` | `MissingMessageError` |
| YAML sin `no_answer` | `MessageCatalogError` al cargar |
| `FakeGateway(script=[])` y `call("fast", [])` | llamada registrada; `AssertionError("… script exhausted …")` |
| `call("turbo", [])` | `ValueError`, sin registro |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/config.py` (`# @04 CA1…CA4`, imports `# @04 CA12`)
```python
@dataclass(frozen=True)
class Settings:
    repo_root: Path
    wiki_dir: Path
    logs_dir: Path
    messages_path: Path
    prompts_dir: Path
    chains_path: Path

def load_settings(env: Mapping[str, str] | None = None) -> Settings: ...
```
- Variables (D2 y P2, confirmadas): `KB_ROOT`, `KB_WIKI_DIR`, `KB_LOGS_DIR`, `KB_MESSAGES_PATH`. `prompts_dir` y `chains_path` solo se derivan de `repo_root`.
- `wiki_dir` por defecto: `repo_root/"tests"/"fixtures"/"wiki"`. En el código, junto a ese valor, un comentario: `# @04 CA1 · provisional: wiki falsa elegida por Claude a pedido de la persona; se redirige a la wiki real en un plan futuro`.
- `KB_ROOT` relativo: `Path(valor).resolve()` contra el directorio actual, con comentario `# @04 CA2 · provisional (P6)`.
- Sin límites numéricos en este plan (D1).

`api/messages.py` (`# @04 CA5…CA7`, imports `# @04 CA12`)
```python
REQUIRED_KEYS: tuple[str, ...] = ("no_answer",)

class MessageCatalogError(Exception): ...
class MissingMessageError(KeyError): ...

class MessageCatalog:
    def __init__(self, entries: Mapping[str, str]) -> None: ...
    def get(self, key: str) -> str: ...

def load_messages(path: Path) -> MessageCatalog: ...
```
- Valores aceptados: `str` (incluido `""`) o `null`; `null` se guarda como `""` (D7). `get` devuelve el texto tal cual, sin interpolación (D4).

`tests/fakes.py` (`# @04 CA8…CA11`, imports `# @04 CA12`; se importa en los tests como `from fakes import …`, porque pytest agrega `tests/` al `sys.path` al no haber `__init__.py`)
```python
class FakeProviderError(Exception):
    def __init__(self, status: int | None = None) -> None: ...  # status por defecto None
class FakeRateLimit(FakeProviderError): ...        # 429
class FakeServerError(FakeProviderError):
    def __init__(self, status: int = 500) -> None: ...  # 500 <= status <= 599, si no ValueError
class FakeBadRequest(FakeProviderError): ...       # 400
class FakeAuthError(FakeProviderError): ...        # 401
class FakeTimeout(FakeProviderError): ...          # status None

@dataclass(frozen=True)
class Reply:
    tokens: list[str]
@dataclass(frozen=True)
class Fail:
    error: BaseException
@dataclass(frozen=True)
class FailMidStream:
    tokens: list[str]
    error: BaseException

Step = Reply | Fail | FailMidStream

class FakeGateway:
    calls: list[dict]
    def __init__(self, script: Iterable[Step] = ()) -> None: ...
    def call(self, tier: str, messages: list[dict], tools: list[dict] | None = None,
             stream: bool = False) -> str | Iterator[str]: ...
```
- Orden en `call`: validar `tier` (→ `ValueError` sin registrar) → registrar con `copy.deepcopy` de `messages` y `tools` → tomar el siguiente paso (→ `AssertionError` si no hay).
- Síncrono (D3). Los errores son de prueba: el plan del gateway decidirá sus excepciones reales y, si difieren, adaptará `fakes.py` en su propio plan.

`messages/es-CL.yaml`: agregar `no_answer: ''` (o `null`) con `# @04 CA7` en la línea anterior, como marcador hasta que el dueño de la KB escriba el texto (P1).

`api/pyproject.toml`: dentro de `[project]`, insertar `# @04 CA13` en la línea inmediatamente anterior a `dependencies = [...]` y agregar `"pyyaml"`. `# @01 CA1` sigue en la línea 1.

### Archivos a crear / modificar
- `api/config.py` (crear)
- `api/messages.py` (crear)
- `messages/es-CL.yaml` (modificar: clave `no_answer` vacía)
- `api/pyproject.toml` (modificar) · `api/uv.lock` (regenerado con `uv lock`)
- `tests/fakes.py` (crear)
- `tests/test_04_config_messages_fakes.py` (crear)
- `tests/test_01_api_base.py` (modificar solo el assert de la línea 63, con `# @04 CA13`; aceptado en P4)
- `tests/fixtures/wiki/` se reutiliza tal cual (ya existe con `.gitkeep`); este plan no la modifica.

### Dependencias
| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `pyyaml` | la que resuelva `uv lock` (sin límite superior, como D5 de @01) | Leer `messages/es-CL.yaml` (formato fijado en CLAUDE.md) con `safe_load`; lo reutilizará `api/chains.yaml` | `ruamel.yaml` (más pesado), `strictyaml` (menos usado); stdlib no lee YAML | MIT | No (wheel binario cp312/cp313 manylinux; `no-build = true` se mantiene) | > 3 días (por `exclude-newer`) |

Si `uv lock` no encuentra wheel para la plataforma del VPS: detenerse y proponer, sin editar `no-build-package`.

### Casos borde
- Variable `KB_*` vacía → se ignora (CA2).
- `KB_ROOT` relativo → se resuelve contra el directorio actual (CA2 c, provisional).
- Valor `null` o `""` en el catálogo → `get` devuelve `""` (CA5, D7).
- YAML con claves duplicadas → `safe_load` conserva la última sin avisar; no se detecta (D5).
- YAML vacío (`None`) → `MessageCatalogError` (CA6).
- `FakeGateway` con `stream=True` y `Fail` → el error se lanza al llamar `call`, no al iterar (CA10).

Nota (no es requisito ni lleva test): un iterador de `stream=True` consumido dos veces no entrega nada la segunda vez, por ser un generador normal.

### Riesgos
- R1 · Mientras `no_answer` siga vacío, cuando no haya cobertura el usuario no vería ningún mensaje de "sin respuesta". El plan que use el mensaje (coverage/chat) debe exigir texto no vacío (D7) y no puede pasar a `hecho` hasta que el dueño de la KB lo escriba.
- R2 · `wiki_dir` por defecto apunta a `tests/fixtures/wiki` (wiki falsa, vacía): si el despliegue no define `KB_WIKI_DIR`, la app no tendría contenido real o respondería desde contenido sintético. Se cierra con la dependencia futura de redirección.
- R3 · `KB_ROOT` relativo depende del directorio desde donde se arranca el proceso (CA2 c): el mismo valor puede apuntar a lugares distintos. Es provisional (P6) y se revisará en una iteración futura (rechazarlo o resolverlo contra otra base).

### Fuera de alcance de este ticket
- `api/gateway.py`, `api/chains.yaml`, `api/providers/*`, fallback entre proveedores, `restart`.
- Límites numéricos y timeouts en `Settings` (D1).
- Usar `load_settings`/`load_messages` desde `api/main.py` → plan del chat.
- Validar que los mensajes no estén vacíos → plan que use cada mensaje (D7).
- Redirección a la wiki real, valores `KB_*` en Docker y refactor de `KB_ROOT` relativo → planes futuros.
- Contenido sintético dentro de `tests/fixtures/wiki` → lo agregan los planes que lo necesiten (navigator, coverage).
- Claves distintas de `no_answer` (p. ej. `partial_notice`) → plan de coverage.
- Interpolación de variables en mensajes (D4).
- Alternativa de tamaño: si el revisor lo considera grande, separar `tests/fakes.py` (CA8–CA11) en un `@new` "FakeGateway para tests".

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @04`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (P1–P6 y D1–D7 ya respondidas/confirmadas).
- [ ] `cd api && uv lock && uv sync --locked` sin compilar paquetes.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @04` (al menos uno por CA, etiquetados `@04 CAx`) — `make test` en verde, incluido `test_01_ca1_…` ajustado.
- [ ] `/eval-runner @04`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @04` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@04]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/config.py` | `Settings` | CA1, CA3 | hecho |
| código | `api/config.py` | `load_settings()` (incluye `wiki_dir` por defecto `tests/fixtures/wiki` y `KB_ROOT` relativo, ambos provisionales) | CA1, CA2, CA3, CA4 | hecho |
| código | `api/config.py` | imports del módulo (`# @04 CA12`) | CA12 | hecho |
| código | `api/messages.py` | `REQUIRED_KEYS`, `MessageCatalogError`, `MissingMessageError` | CA5, CA6 | hecho |
| código | `api/messages.py` | `MessageCatalog.get()` | CA5, CA7 | hecho |
| código | `api/messages.py` | `load_messages()` | CA5, CA6, CA7 | hecho |
| código | `api/messages.py` | imports del módulo (`# @04 CA12`) | CA12 | hecho |
| mensaje | `messages/es-CL.yaml` | `no_answer` vacío (`# @04 CA7`) | CA7 | hecho |
| código (test) | `tests/fakes.py` | `FakeGateway`, `Reply`, `Fail`, `FailMidStream` | CA8, CA9, CA10 | hecho |
| código (test) | `tests/fakes.py` | `FakeProviderError` y subclases | CA11 | hecho |
| código (test) | `tests/fakes.py` | imports del módulo (`# @04 CA12`) | CA12 | hecho |
| config | `api/pyproject.toml` | `[project].dependencies` += `pyyaml` (`# @04 CA13` en la línea anterior a `dependencies`) | CA13 | hecho |
| config | `api/uv.lock` | regenerado (sin etiqueta) | CA13 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca1_default_paths` | CA1 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca2_env_overrides` | CA2 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca2_relative_kb_root_resolves_against_cwd` | CA2 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca3_frozen_and_reads_os_environ` | CA3 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca4_ignores_dotenv_and_missing_dirs` | CA4 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca5_catalog_get_empty_null_and_missing_key` | CA5 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca6_invalid_catalogs_rejected` (parametrizado) | CA6 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca6_uses_safe_load_only` | CA6 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca7_real_catalog_has_no_answer_key` | CA7 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca8_reply_and_call_recording` (stream `False` y `True`) | CA8 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca9_invalid_tier_and_exhausted_script` | CA9 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca10_fail_and_fail_mid_stream` | CA10 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca11_fake_error_statuses` | CA11 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca12_allowed_imports_only` | CA12 | hecho |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca13_pyyaml_dependency_and_tag` | CA13 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca1_dependencies_and_uv_settings` (assert de la línea 63 con `# @04 CA13`) | CA13 | hecho |

Notas: sin prompts ni preguntas de eval en este plan. `tests/fixtures/wiki/` se reutiliza sin cambios; no lleva fila propia.

## 5. Preguntas abiertas
Respondidas por la persona (en sus palabras):
- P1 · Texto de `no_answer`: "definir no_answer como '' o null". → La clave existe con valor vacío como marcador hasta que el dueño de la KB escriba el texto (CA5, CA7, D7, riesgo R1).
- P2 · Nombres de variables: "confirmo". → Quedan `KB_ROOT`, `KB_WIKI_DIR`, `KB_LOGS_DIR`, `KB_MESSAGES_PATH`.
- P3 · Raíz por defecto: "de momento el fake será el root, esto se redireccionará una vez que se implemente la verdadera wiki". → La wiki por defecto apunta a una wiki falsa; la redirección es dependencia futura (§0, R2).
- P4 · Ajuste de `test_01_ca1_…` de @01: aceptado.
- P5 · Ruta de la wiki falsa: "inventa un nombre de ruta y coméntala en el spec". → Claude eligió `tests/fixtures/wiki` (provisional; ver nota en §0, CA1 y comentario en `api/config.py`).
- P6 · `KB_ROOT` relativo: "de momento se agrega a CA2, para efectos de primera pasada; se resolverá en iteraciones y refactorizado". → CA2 c: se resuelve con `Path(valor).resolve()` contra el directorio actual (provisional; R3 y dependencia futura).

Pendientes: ninguna.

Decisiones (propuestas por spec-creator; **confirmadas por la persona: "confirmo"**):
- D1 · `Settings` solo tiene rutas; los límites numéricos llegan con el plan que los usa y con valores aprobados.
- D2 · Configuración por variables de entorno con prefijo `KB_`, leídas con `os.environ`; sin `pydantic-settings` ni `.env`.
- D3 · `FakeGateway.call` es síncrono y `stream=True` devuelve un iterador síncrono. Si el plan del gateway lo define asíncrono, ese plan adapta el doble.
- D4 · `MessageCatalog.get` sin interpolación de variables.
- D5 · Claves duplicadas en YAML no se detectan.
- D6 · `REQUIRED_KEYS` parte solo con `no_answer`; cada plan que agregue claves obligatorias la suma a la tupla.
- D7 · `get()` devuelve `""` cuando el valor es `null`; el catálogo acepta valores vacíos y la validación de "texto no vacío" queda para el plan que use cada mensaje.
