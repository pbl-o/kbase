# Plan: @05 · Gateway de LLM con cadena de respaldo (núcleo + cadena `dev`)
<!-- Archivo: docs/plans/05-gateway-fallback-chain.md · Plantilla v1.3 -->
Spec: @05 · Estado: aprobado · Autor funcional: dev-p · Dev: dev-p · Fecha: 2026-12-01

## 0. Contexto
- Problema: todo llamado a un modelo debe pasar por `api/gateway.py` (regla 2 de CLAUDE.md) y hoy ese archivo no existe. Es el primer paso del camino mínimo a la demo (gateway → navigator/coverage → `/chat/stream` → web). Infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @01 (herramientas del API), @04 (`Settings.chains_path`, `pyyaml`, patrón de `FakeGateway`).
- Toca contratos fijos: **la firma no cambia** (`call(tier, messages, tools=None, stream=False)`, `tier ∈ fast|smart`). Este plan **precisa** el tipo de retorno con `stream=True`: el iterador entrega `str` y, si hay cambio de proveedor tras tokens ya entregados, un marcador `RESTART` (D4, aceptado en P4). Es lo que permite al plan del chat emitir el evento SSE `restart`.
- Alcance de este plan (división, regla de tamaño): solo el **núcleo** del gateway (carga de `api/chains.yaml`, orden de respaldo, clasificación de errores, marcador de reinicio) y un **protocolo de proveedor** sin implementaciones reales. Los adaptadores reales (HTTP o SDK, con su dependencia) van en un `@new` sugerido (ver "Fuera de alcance").
- Coherencia con @04: `FakeGateway` (`tests/fakes.py`) sigue siendo el doble para quienes **usan** el gateway; no se modifica aquí. Los tests de este plan usan proveedores falsos definidos en `tests/test_05_gateway.py`. Los errores falsos de `tests/fakes.py` no se reutilizan porque `fakes.py` no puede importar `api/` (@04 CA12); los errores reales se definen en `api/providers/base.py` con los mismos códigos (429, 5xx, 400, 401, timeout).
- Proveedores y modelos de `api/chains.yaml` son **referenciales e instrumentales** (P1): la elección real se hace poco antes de las pruebas. Por eso ningún test depende de nombres concretos de proveedor o modelo.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** un único punto de llamada a los modelos que pruebe proveedores en un orden configurado y cambie al siguiente cuando uno está saturado, caído o lento
- **Para** que la demo siga respondiendo aunque un proveedor falle, sin mandar contenido de la wiki a proveedores que entrenan con lo que reciben

### Criterios de aceptación (cada uno debe poder probarse)
Todos los tests usan YAML sintético en `tmp_path` y proveedores falsos; sin red (regla 3). "Proveedor falso" = objeto con `complete(...)` y `stream(...)` que registra sus llamadas y sigue un guion (devolver tokens, lanzar error antes o después de N tokens). Su `stream(...)` devuelve un iterador falso (clase con `__next__` y `close()`) que registra si fue cerrado.

Cadenas (`load_chains`)
- [ ] CA1 · Dado un YAML válido con `providers: {p1: {no_training: true}, p2: {no_training: true}}` y `chains: {dev: {first_token_timeout_s: 5, fast: [{provider: p1, model: m1}, {provider: p2, model: m2}], smart: [{provider: p2, model: m3}]}}`, cuando se llama `load_chains(path)`, entonces devuelve `{"dev": Chain(...)}` con `name == "dev"`, `first_token_timeout_s == 5.0`, `tiers["fast"] == (ChainEntry("p1", "m1"), ChainEntry("p2", "m2"))` (orden del archivo) y `tiers["smart"] == (ChainEntry("p2", "m3"),)`.
- [ ] CA2 · Dado cualquiera de estos YAML, cuando se llama `load_chains(path)`, entonces lanza `ChainConfigError` cuyo mensaje incluye la ruta del archivo y, si aplica, el nombre de la cadena, nivel o proveedor: archivo inexistente; YAML vacío; nivel superior que no es mapa; falta `providers` o `chains`; `chains` vacío; cadena sin `fast` o sin `smart`; lista de nivel vacía; nivel distinto de `fast|smart`; clave desconocida en cadena, entrada o proveedor (D6); entrada sin `provider` o `model`, o con valores que no son texto no vacío; `provider` no declarado en `providers`; `no_training` ausente o no booleano; `first_token_timeout_s` ausente, booleano, no numérico o `<= 0`; etiqueta `!!python/object…` (se usa `yaml.safe_load`).
- [ ] CA3 · Dado un YAML donde una cadena usa un proveedor con `no_training: false`, cuando se llama `load_chains(path)`, entonces lanza `ChainConfigError` cuyo mensaje incluye el nombre de ese proveedor y de la cadena (D3, regla 8 de CLAUDE.md). Un proveedor con `no_training: false` declarado pero **no usado** por ninguna cadena no es error.
- [ ] CA4 · Dado el archivo real `api/chains.yaml`, cuando un test llama `load_chains(load_settings({}).chains_path)`, entonces: carga sin error; existe la cadena `dev`; `len(tiers["fast"]) >= DEV_MIN_ENTRIES_PER_TIER` y `len(tiers["smart"]) >= DEV_MIN_ENTRIES_PER_TIER`, con `DEV_MIN_ENTRIES_PER_TIER = 2` definida como constante en el test y comentada como provisional (P2); todos los proveedores usados por `dev` tienen `no_training: true`; `first_token_timeout_s > 0`; el archivo contiene al menos una línea de comentario con la palabra `referencial` (sin distinguir mayúsculas); y la línea inmediatamente anterior a `  dev:` es `  # @05 CA4`. El test **no** compara nombres de proveedor, nombres de modelo ni el valor exacto del timeout (P1): cambiar modelos no debe romperlo.

Construcción y validación de llamada
- [ ] CA5 · Dado un `Chain` cuyo proveedor `p2` no está en el registro `providers`, cuando se construye `Gateway(chain, providers)`, entonces lanza `ChainConfigError` que nombra `p2`. Dado un `Gateway` válido, cuando se llama `call("turbo", msgs)`, entonces lanza `ValueError` y ningún proveedor recibe llamadas.

Sin streaming (`stream=False`)
- [ ] CA6 · Dado `fast = [p1/m1, p2/m2]` y `p1.complete` que devuelve `"Hola"`, cuando se llama `call("fast", msgs, tools=t)`, entonces devuelve `"Hola"`, `p1` recibió exactamente una llamada con `model == "m1"`, `messages == msgs`, `tools == t` y `timeout_s == chain.first_token_timeout_s`, `p2` no recibió llamadas y `msgs` no fue modificado. Con `tier="smart"` se usa la lista `smart`.
- [ ] CA7 · Errores reintentables (D7):
  - a) `ProviderRateLimit().status == 429`, `ProviderServerError().status == 500`, `ProviderBadRequest().status == 400`, `ProviderAuthError().status == 401`, `ProviderTimeout().status is None`.
  - b) `retry_reason(e)` devuelve: `"timeout"` para `ProviderTimeout()`; `"rate_limit"` para `ProviderRateLimit()` y `ProviderError(429)`; `"server_error"` para `ProviderServerError(503)` y `ProviderError(502)`. `is_retryable(e)` es `True` para todos ellos.
  - c) Dado `p1.complete` que lanza `ProviderRateLimit()`, `ProviderServerError(503)`, `ProviderError(502)`, `ProviderError(429)` o `ProviderTimeout()` (parametrizado) y `p2.complete` que devuelve `"ok"`, cuando se llama `call("fast", msgs)`, entonces devuelve `"ok"` y `p2` recibió los mismos `messages` y `tools`.
- [ ] CA8 · Dado `p1.complete` que lanza `ProviderBadRequest()`, `ProviderAuthError()`, `ProviderAuthError(403)`, `ProviderError(404)`, `ProviderError(None)` o `RuntimeError("x")` (parametrizado), cuando se llama `call("fast", msgs)`, entonces se propaga **esa misma** excepción y `p2` no recibió llamadas (D5). `is_retryable` devuelve `False` y `retry_reason` devuelve `None` para todas ellas.
- [ ] CA9 · Dado `fast = [p1/m1, p2/m2]`, `p1.complete` que lanza `ProviderRateLimit()` y `p2.complete` que lanza `ProviderTimeout()`, cuando se llama `call("fast", msgs)`, entonces lanza `GatewayUnavailable` con `attempts == (Attempt("p1", "m1", "rate_limit"), Attempt("p2", "m2", "timeout"))` (en orden) y `str(error)` no contiene el texto de ningún mensaje de `msgs`.

Con streaming (`stream=True`)
- [ ] CA10 · Dado `p1.stream` que entrega `"Ho"`, `"la"`, cuando se llama `call("fast", msgs, stream=True)`, entonces, **antes de iterar**, `p1.stream` ya fue llamado y su primer token ya fue leído (D4: primer token anticipado); al iterar se obtiene `["Ho", "la"]` sin `RESTART`. Si `p1.stream` termina sin tokens, el iterador queda vacío y no se prueba `p2`.
- [ ] CA11 · Dado `p1.stream` que lanza un error reintentable al llamarse **o** antes de su primer token, y `p2.stream` que entrega `"ok"`, cuando se llama `call(..., stream=True)`, entonces el iterador entrega solo `["ok"]` (sin `RESTART`). Dado en cambio un error no reintentable antes del primer token, entonces `call` mismo lanza esa excepción (no el iterador) y `p2` no recibió llamadas. Si todos fallan antes del primer token, `call` lanza `GatewayUnavailable` con un `Attempt` por proveedor, en orden.
- [ ] CA12 · Fallo a mitad del stream (`RESTART` se emite solo cuando el proveedor siguiente se confirma: justo antes de su primer token, o al terminar sin tokens; D8):
  - a) `p1` entrega `"a"` y lanza `ProviderServerError()`; `p2` entrega `"b"`, `"c"` → el iterador entrega `["a", RESTART, "b", "c"]` y `p2` recibió los mismos `messages`.
  - b) `p1` entrega `"a"` y lanza `ProviderRateLimit()`; `p2` lanza `ProviderTimeout()` antes de su primer token; `p3` entrega `"z"` → `["a", RESTART, "z"]` (un solo `RESTART`, emitido después de que `p3` entregó `"z"` y no al fallar `p2`).
  - c) `p1` entrega `"a"` y lanza `ProviderBadRequest()` → el iterador entrega `"a"` y luego lanza esa excepción; sin `RESTART`; `p2` no recibió llamadas.
  - d) `fast = [p1/m1]`; `p1` entrega `"a"` y lanza `ProviderServerError()` → el iterador entrega `"a"` y luego lanza `GatewayUnavailable` con `attempts == (Attempt("p1", "m1", "server_error"),)` (incluye el fallo a mitad del stream); sin `RESTART`.
  - e) `fast = [p1/m1, p2/m2]`; `p1` entrega `"a"` y lanza `ProviderRateLimit()`; `p2` lanza `ProviderTimeout()` antes de su primer token → el iterador entrega `"a"` y luego lanza `GatewayUnavailable` con `attempts == (Attempt("p1", "m1", "rate_limit"), Attempt("p2", "m2", "timeout"))`; sin `RESTART`.
  - f) `p1` entrega `"a"` y lanza `ProviderRateLimit()`; `p2` lanza `ProviderAuthError()` antes de su primer token; existe `p3` → el iterador entrega `"a"` y luego lanza ese `ProviderAuthError`; sin `RESTART`; `p3` no recibió llamadas.
  - g) `p1` entrega `"a"` y lanza `ProviderServerError()`; `p2` termina sin tokens → el iterador entrega `["a", RESTART]` y termina sin error.
  - h) Cierre (D8): en los escenarios de CA11 y de a), b), e), f), el iterador falso de cada proveedor que falla registra `close()` antes de que se llame `stream` del proveedor siguiente; si el consumidor cierra el iterador del gateway después de recibir `"a"` (con `p1` que entregaría `"a"`, `"b"`), el iterador de `p1` registra `close()` y `p2` no recibió llamadas. Un iterador de proveedor sin método `close` no provoca error.

Aislamiento y dependencias
- [ ] CA13 · Dados `api/gateway.py`, `api/providers/base.py` y `api/providers/__init__.py`, cuando un test los analiza con `ast`, entonces sus módulos importados de primer nivel están dentro de: `gateway` ⊆ {`__future__`, `collections`, `dataclasses`, `pathlib`, `typing`, `yaml`, `providers`}; `providers.base` ⊆ {`__future__`, `collections`, `dataclasses`, `typing`}; `providers/__init__.py` no tiene ninguna sentencia (solo vacío o comentarios). Ninguno importa `httpx`, `socket`, `http`, `urllib`, `requests` ni SDKs de proveedores. Además `api/providers/.gitkeep` ya no existe. `api/pyproject.toml` sigue con `dependencies` == {`fastapi`, `pyyaml`} (lo comprueba el test existente de @04 CA13, sin cambios). Se etiqueta `# @05 CA13` en la cabecera de imports de `gateway.py` y `base.py`.

### Qué NO debe ocurrir ni revelarse
- [ ] Los mensajes de `ChainConfigError` y `GatewayUnavailable` nunca incluyen el contenido de `messages` ni de `tools`, ni claves de API.
- [ ] Los mensajes de `ChainConfigError` (que incluyen rutas de archivo) son de desarrollo: nunca llegan al usuario. El plan del chat debe traducir cualquier error del gateway a un texto de `messages/es-CL.yaml`.
- [ ] `api/chains.yaml` no contiene claves de API, URLs con credenciales ni valores secretos (las claves desconocidas se rechazan, CA2).
- [ ] Ninguna cadena puede usar un proveedor sin `no_training: true` (CA3).
- [ ] El gateway no reintenta el mismo proveedor, no espera entre intentos y no cambia de proveedor ante 400, 401, 403 u otros 4xx.
- [ ] El gateway no escribe en `logs/`, no lee `.env` y no muestra textos al usuario (no usa `messages/es-CL.yaml`).
- [ ] Ningún test compara nombres concretos de proveedor o modelo de `api/chains.yaml` (P1).
- [ ] No se modifican `api/main.py`, `api/config.py`, `tests/fakes.py` ni `api/pyproject.toml`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `call("fast", msgs)`, `p1` responde `"Hola"` | `"Hola"`; `p2` sin llamadas |
| `call("fast", msgs)`, `p1` → 429, `p2` → `"ok"` | `"ok"` |
| `call("fast", msgs)`, `p1` → 401 | `ProviderAuthError` propagado; `p2` sin llamadas |
| `call("smart", msgs)`, todos → 5xx/timeout | `GatewayUnavailable` con `attempts` en orden |
| `call("fast", msgs, stream=True)`, `p1` entrega `"a"` y cae con 500, `p2` entrega `"b"` | `"a"`, `RESTART`, `"b"` |
| `call("fast", msgs, stream=True)`, `p1` entrega `"a"` y cae con 429, `p2` timeout antes del primer token, no hay `p3` | `"a"` y luego `GatewayUnavailable` (2 intentos); sin `RESTART` |
| `call("turbo", msgs)` | `ValueError`, sin llamadas |
| Caso sin cobertura | No aplica a este plan: la decisión vive en `api/coverage.py` y con `coverage == none` el gateway no se llama (lo exige el plan de coverage) |
| `chains.yaml` con `no_training: false` en un proveedor usado | `ChainConfigError` al cargar |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/providers/base.py` (`# @05 CA7 CA8`; imports `# @05 CA13`)
```python
class ProviderError(Exception):
    def __init__(self, status: int | None = None) -> None: ...   # .status
class ProviderRateLimit(ProviderError):
    def __init__(self) -> None: ...                               # status fijo 429
class ProviderServerError(ProviderError):
    def __init__(self, status: int = 500) -> None: ...            # 500–599, si no ValueError
class ProviderBadRequest(ProviderError):
    def __init__(self) -> None: ...                               # status fijo 400
class ProviderAuthError(ProviderError):
    def __init__(self, status: int = 401) -> None: ...            # 401 o 403, si no ValueError
class ProviderTimeout(ProviderError):
    def __init__(self) -> None: ...                               # status None; reintentable por tipo

def retry_reason(error: BaseException) -> str | None: ...
# Regla única (D7), en este orden:
#   isinstance(error, ProviderTimeout)                  -> "timeout"
#   isinstance(error, ProviderError) y status == 429    -> "rate_limit"
#   isinstance(error, ProviderError) y 500 <= status <= 599 -> "server_error"
#   cualquier otro caso                                 -> None
# La razón depende del status, no de la subclase: ProviderError(429) -> "rate_limit",
# ProviderError(502) -> "server_error".

def is_retryable(error: BaseException) -> bool: ...
# retry_reason(error) is not None

class Provider(Protocol):
    def complete(self, model: str, messages: list[dict], tools: list[dict] | None,
                 timeout_s: float) -> str: ...
    def stream(self, model: str, messages: list[dict], tools: list[dict] | None,
               timeout_s: float) -> Iterator[str]: ...
```
- Obligación de cada adaptador (se prueba en su propio plan): traducir errores HTTP a `ProviderError(status)` o subclases, y lanzar `ProviderTimeout` si no llega respuesta o primer token dentro de `timeout_s`. El gateway no mide tiempo (síncrono, D1).
- `api/providers/__init__.py`: vacío (marca el paquete; reemplaza el `.gitkeep`, que se borra).

`api/gateway.py` (`# @05 CA1…CA12`; imports `# @05 CA13`)
```python
TIERS: tuple[str, ...] = ("fast", "smart")

class ChainConfigError(Exception): ...   # mensajes de desarrollo; nunca al usuario

@dataclass(frozen=True)
class ChainEntry:
    provider: str
    model: str

@dataclass(frozen=True)
class Chain:
    name: str
    tiers: Mapping[str, tuple[ChainEntry, ...]]   # claves exactamente TIERS
    first_token_timeout_s: float                  # uno por cadena (P3)

@dataclass(frozen=True)
class Attempt:
    provider: str
    model: str
    reason: str          # retry_reason(error): "rate_limit" | "server_error" | "timeout"

class GatewayUnavailable(Exception):
    attempts: tuple[Attempt, ...]

@dataclass(frozen=True)
class Restart: ...
RESTART: Restart = Restart()

def load_chains(path: Path) -> dict[str, Chain]: ...

class Gateway:
    def __init__(self, chain: Chain, providers: Mapping[str, Provider]) -> None: ...
    def call(self, tier: str, messages: list[dict], tools: list[dict] | None = None,
             stream: bool = False) -> str | Iterator[str | Restart]: ...
```
- Orden en `call`: validar `tier` (→ `ValueError`) → recorrer `chain.tiers[tier]` en orden, un intento por entrada → error reintentable: anotar `Attempt(provider, model, retry_reason(e))` y seguir → error no reintentable o excepción ajena a `ProviderError`: propagar tal cual → sin más entradas: `GatewayUnavailable(attempts)`, con todos los intentos fallidos en orden (incluidos los fallos a mitad del stream).
- `stream=True` (D4, D8): `call` llama `provider.stream(...)` y lee el primer token antes de devolver; los fallos antes del primer token se resuelven dentro de `call` (respaldo silencioso o excepción). El iterador devuelto entrega ese primer token y los siguientes. Si el proveedor falla con error reintentable después de haber entregado tokens, el gateway prueba las entradas siguientes; sus fallos antes del primer token son silenciosos. `RESTART` se entrega una sola vez por cambio, justo antes del primer token del proveedor que se confirma (o al terminar este sin tokens). Si ningún proveedor siguiente se confirma, no hay `RESTART`: se lanza `GatewayUnavailable` o la excepción no reintentable.
- Cierre (D8): al abandonar un iterador de proveedor (por fallo, por cambio o porque el consumidor cierra el iterador del gateway), el gateway llama su `close()` si existe (p. ej. `try/finally` dentro del generador del gateway).
- `messages` y `tools` se pasan sin modificar a cada intento.

`api/chains.yaml` (`# @05 CA1 CA4`) — contenido fijado; nombres y valores son **referenciales** (P1), no una elección
```yaml
# @05 CA1 CA4 · cadenas de respaldo; sin secretos (las claves van en variables de entorno del adaptador)
# VALORES REFERENCIALES: proveedores, modelos y timeout son marcadores instrumentales, no una elección.
# La elección real se hace poco antes de las pruebas, con los modelos disponibles a esa fecha;
# cada no_training: true de un proveedor real lo confirma una persona según sus términos (regla 8).
# Opción referencial no decidida: Ollama local (servicio opcional del compose).
# Mínimo de 2 entradas por nivel en dev: provisional (P2).
providers:
  ref_provider_a:
    no_training: true
  ref_provider_b:
    no_training: true
chains:
  # @05 CA4
  dev:
    first_token_timeout_s: 15   # referencial (P3)
    fast:
      - {provider: ref_provider_a, model: ref-fast-a}
      - {provider: ref_provider_b, model: ref-fast-b}
    smart:
      - {provider: ref_provider_a, model: ref-smart-a}
      - {provider: ref_provider_b, model: ref-smart-b}
```

### Archivos a crear / modificar
- `api/gateway.py` (crear)
- `api/providers/__init__.py` (crear, vacío) · `api/providers/.gitkeep` (borrar)
- `api/providers/base.py` (crear)
- `api/chains.yaml` (crear; contenido referencial de arriba)
- `tests/test_05_gateway.py` (crear; incluye el proveedor falso, el iterador falso con `close()` y `DEV_MIN_ENTRIES_PER_TIER = 2  # provisional (P2)`)

### Dependencias
Ninguna. Se usa `pyyaml` (ya aprobado en @04). Los adaptadores reales y su dependencia (cliente HTTP o SDK) se proponen en el plan de adaptadores.

### Casos borde
- Proveedor repetido en un nivel → se permite; cada entrada es un intento independiente.
- Stream que termina sin tokens → iterador vacío, se considera éxito (CA10).
- Error reintentable a mitad del stream sin más entradas → tokens ya entregados + `GatewayUnavailable` que incluye ese intento, sin `RESTART` (CA12 d).
- Error reintentable a mitad del stream y todas las entradas siguientes fallan antes del primer token → tokens ya entregados + `GatewayUnavailable`, sin `RESTART` (CA12 e).
- Proveedor de respaldo que termina sin tokens tras un fallo a mitad del stream → `RESTART` y fin (CA12 g).
- `ProviderError(None)` (ni timeout ni status) → no reintentable (D5).
- `ProviderError(429)` / `ProviderError(5xx)` genéricos → reintentables; razón por status (D7).
- Excepción que no es `ProviderError` (bug del adaptador) → se propaga sin respaldo (CA8).
- YAML con claves duplicadas → `safe_load` conserva la última, no se detecta (como @04 D5).

### Riesgos
- R1 · El tipo de retorno con `stream=True` pasa de `Iterator[str]` a `Iterator[str | Restart]`; `FakeGateway` aún no entrega `RESTART`. El plan del chat debe extender `tests/fakes.py` (paso nuevo) y manejar `RESTART`. Respaldo si da problemas: callback `on_restart` (D4).
- R2 · El timeout de primer token depende de que cada adaptador lo cumpla; el núcleo no puede garantizarlo en tests (D1).
- R3 · Sin adaptadores reales, `Gateway` no puede llamar modelos todavía, y los nombres de `chains.yaml` son referenciales: el plan de adaptadores debe reemplazarlos por los elegidos y registrar un adaptador por nombre.
- R4 · Diferimiento por política (P5), no bloqueo: las evals se corren por spec recién cuando es viable una prueba manual humana mínima. `/eval-runner @05` se corre cuando exista al menos un adaptador real y esa prueba sea posible.

### Fuera de alcance de este ticket
- Adaptadores reales en `api/providers/` y su dependencia → **`@new` sugerido: "Adaptador(es) de proveedor para la cadena dev"** (traducción de errores HTTP, timeout de primer token real, claves por variable de entorno, elección real de proveedores y modelos).
- Elegir la cadena por variable de entorno (`KB_CHAIN` u otra) y crear la instancia por defecto del gateway → plan del chat o del arnés de eval.
- Trazas de proveedor y latencia en `logs/traces.jsonl` y tasa de respaldo por proveedor para `/eval-runner` → `@new` sugerido "Trazas de llamadas al gateway".
- Extender `FakeGateway` con `RESTART` y emitir el evento SSE `restart` → plan de `/chat/stream`.
- Timeout por entrada (alternativa de respaldo de P3) y callback `on_restart` (alternativa de respaldo de P4): solo si la opción elegida falla en pruebas, con su propio ticket.
- Versión asíncrona del gateway (D1).
- Reintentos al mismo proveedor, esperas o circuit breaker.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @05`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @05` (al menos uno por CA, etiquetados `@05 CAx`) — `make test` en verde, sin red.
- [ ] `/eval-runner @05`: obligatorio por tocar el gateway, **diferido por política** (P5, R4) hasta que exista un adaptador real y sea viable una prueba manual humana mínima. No impide aprobar ni cerrar la implementación del núcleo.
- [ ] `/code-reviewer @05` sin hallazgos bloqueantes (regla 9 del revisor: respaldo ante 429, 5xx, timeout; nunca ante 400 o auth).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@05]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/providers/base.py` | `ProviderError` y subclases (status por defecto) | CA7, CA8 | hecho |
| código | `api/providers/base.py` | `retry_reason()`, `is_retryable()` | CA7, CA8, CA9 | hecho |
| código | `api/providers/base.py` | `Provider` (Protocol) | CA6 | hecho |
| código | `api/providers/base.py` | imports del módulo (`# @05 CA13`) | CA13 | hecho |
| código | `api/providers/__init__.py` | paquete vacío (sin sentencias ni etiqueta) | CA13 | hecho |
| borrado | `api/providers/.gitkeep` | archivo eliminado | CA13 | hecho |
| código | `api/gateway.py` | `ChainConfigError`, `ChainEntry`, `Chain`, `load_chains()` | CA1, CA2, CA3, CA4 | hecho |
| código | `api/gateway.py` | `Gateway.__init__()` | CA5 | hecho |
| código | `api/gateway.py` | `Gateway.call()` sin stream, `Attempt`, `GatewayUnavailable` | CA5, CA6, CA7, CA8, CA9 | hecho |
| código | `api/gateway.py` | `Gateway.call()` con stream, `Restart`, `RESTART`, cierre de iteradores | CA10, CA11, CA12 | hecho |
| código | `api/gateway.py` | imports del módulo (`# @05 CA13`) | CA13 | hecho |
| config | `api/chains.yaml` | `providers`, cadena `dev` referencial (`# @05 CA4` antes de `dev:`) | CA1, CA4 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca1_load_valid_chains` | CA1 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca2_invalid_chains_rejected` (parametrizado) | CA2 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca3_rejects_training_providers` | CA3 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca4_real_chains_structure` (sin nombres concretos) | CA4 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca5_registry_and_tier_validation` | CA5 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca6_first_provider_success` | CA6 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca7_retryable_errors_and_fallback` (parametrizado, casos a–c) | CA7 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca8_no_fallback_on_non_retryable` (parametrizado) | CA8 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca9_all_providers_fail` | CA9 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca10_stream_success_eager_first_token` | CA10 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca11_stream_fallback_before_first_token` | CA11 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca12_stream_restart_mid_stream` (casos a–h) | CA12 | hecho |
| test | `tests/test_05_gateway.py` | `test_05_ca13_allowed_imports_only` (incluye `__init__.py` y ausencia de `.gitkeep`) | CA13 | hecho |

Notas: sin prompts, claves de mensajes ni preguntas de eval en este plan.

## 5. Preguntas abiertas y decisiones
Preguntas abiertas: ninguna. P1–P5 cerradas por la persona (2026-12-01):
- P1 · Modelos: sin consenso. Todo proveedor/modelo de `api/chains.yaml` es referencial e instrumental; la elección real se hace poco antes de las pruebas. El YAML lo marca con comentario y CA4 verifica solo estructura y reglas, nunca nombres. Ollama local queda como opción referencial, no decidida.
- P2 · Mínimo de 2 entradas por nivel en `dev`, **provisional**: vive en la constante `DEV_MIN_ENTRIES_PER_TIER` del test, fácil de cambiar.
- P3 · (Delegada) Un único `first_token_timeout_s` por cadena; valor referencial 15 s. Alternativa de respaldo, a probar solo si la elegida falla en pruebas: timeout por entrada (override opcional por proveedor).
- P4 · (Delegada) Se acepta `Iterator[str | Restart]` con el marcador `RESTART`, alineado con el evento SSE `restart`. Alternativa de respaldo, si da problemas: callback `on_restart` sin cambiar el tipo de retorno.
- P5 · Política general: las evals se corren por spec recién cuando es viable una prueba manual humana mínima. `/eval-runner @05` queda diferido hasta que haya un adaptador real y esa prueba sea posible (R4).

Decisiones de diseño:
- D1 · Gateway síncrono, como `FakeGateway` (@04 D3); el timeout lo aplica cada adaptador. (Propuesta; se confirma al aprobar.)
- D2 · Un intento por entrada de la cadena, sin esperas ni reintentos al mismo proveedor. (Propuesta; se confirma al aprobar.)
- D3 · `load_chains` rechaza cualquier cadena que use un proveedor sin `no_training: true`, en todas las cadenas (también `dev`, porque la eval usa la wiki real). (Propuesta; se confirma al aprobar.)
- D4 · Con `stream=True` el primer token se obtiene antes de que `call` devuelva; el cambio de proveedor tras tokens entregados se señala con `RESTART` en el iterador. (Confirmada por P4.)
- D5 · Solo son reintentables timeout, 429 y 5xx; todo lo demás (otros 4xx, `ProviderError(None)`, excepciones ajenas) se propaga sin respaldo. (Propuesta; se confirma al aprobar.)
- D6 · `chains.yaml` es estricto: claves desconocidas se rechazan; el plan de adaptadores ampliará el esquema si necesita más campos por proveedor. (Propuesta; se confirma al aprobar.)
- D7 · (Nueva, por hallazgo de revisión) Cada subclase fija su status (`ProviderRateLimit` 429, `ProviderBadRequest` 400, `ProviderServerError` 500 por defecto, `ProviderAuthError` 401 por defecto); `ProviderTimeout` no tiene status y es reintentable por tipo. `Attempt.reason` sale de `retry_reason()`: timeout por tipo, y si no, por status (429 → `rate_limit`, 5xx → `server_error`), sin importar la subclase.
- D8 · (Nueva, por hallazgo de revisión) `RESTART` se emite cuando el proveedor de respaldo se confirma (primer token o fin sin tokens), no al cambiar de proveedor; como máximo uno por cambio confirmado. El gateway cierra (`close()` si existe) todo iterador de proveedor que abandona, incluido el activo si el consumidor cierra el iterador del gateway.
