# Plan: @14 · Modo Beta gratuita: adaptador Gemini, cadena `beta_free` y parámetros de cadena del gateway
<!-- Archivo: docs/plans/14-gemini-provider-dev-chain.md · Plantilla v1.3 -->
Spec: @14 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Problema: el gateway (@05) solo tiene el protocolo `Provider` en `api/providers/base.py`. No existe ningún adaptador real, así que la app no puede llamar a un modelo y la demo no funciona. Además, el validador de @05 solo admite proveedores con `no_training: true`, que hoy no se pueden costear. Es infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Origen: primera mitad del `@new` aprobado en @12 §0, **"Adaptadores de proveedor y armado de la app"**, dividido por la regla de tamaño. La segunda mitad es **@15 "Armado de la app y del pipeline de eval"** y aquí solo se menciona (ver "Fuera de alcance").
- **Enfoque (decisión de la persona, 2026-12-02): @14 es la contraparte de @05, conmutable, no un dato falso en la configuración.** Los dos modos comparten la **misma** lógica del gateway (`Gateway`, `load_chains`, `Provider`, `retry_reason`). Solo cambian sus parámetros y sus condiciones no negociables:

  | Modo | Cadena | `require_no_training` | `failover` | Proveedores | Condición no negociable |
  | --- | --- | --- | --- | --- | --- |
  | @05 (modelos pagados, más adelante) | `dev` | `true` (por defecto) | `transient` (por defecto) | `no_training: true` confirmado por una persona | regla 8 tal cual |
  | @14 (esta fase) | `beta_free` | `false` | `any` | `gemini_free` declarado honestamente `no_training: false` | **solo con la wiki sintética** (`tests/fixtures/wiki`), regla 8 |

  Según el avance y el uso se elige uno u otro. En esta fase se usa el modo @14 y más adelante, con modelos pagados, el modo @05. El selector (`KB_CHAIN`) lo lee @15.
- Motivo de usar Gemini: el tester funcional ya conoce sus herramientas. Es una elección temporal para certificar el flujo dev ↔ funcional.
- Depende de: @01, @04 (`load_settings`, wiki sintética por defecto) y @05 (protocolo, errores, `load_chains`, `Gateway`).
- Contratos fijos: **no cambia ninguno.** `Gateway.call(tier, messages, tools=None, stream=False)` y `tier ∈ fast|smart` quedan igual. La recuperación, el SSE y los logs no se tocan.
- **Precisa la configuración de @05**: agrega dos claves opcionales a nivel de cadena en `api/chains.yaml` (`require_no_training`, `failover`). Sus valores por defecto reproducen exactamente el comportamiento actual de @05 (CA3, D5, D7). La suite `tests/test_05_gateway.py` debe seguir en verde **sin cambios**. La regla 8 y el texto de CLAUDE.md no se modifican.

## 1. Historia de usuario (Funcional)
- **Como** tester funcional de la Beta
- **Quiero** que el asistente funcione con Gemini, que ya conozco, usando modelos gratuitos que se reemplazan entre sí cuando uno falla o se queda sin cuota
- **Para** probar el flujo completo con la wiki de prueba sin costo y sin que la app se caiga apenas falla un modelo

### Criterios de aceptación (cada uno debe poder probarse)
Notación: `M = [{"role":"system","content":S}, {"role":"user","content":U1}, {"role":"assistant","content":A1}, {"role":"user","content":U2}]`. Los tests del gateway usan proveedores dobles y archivos `chains.yaml` sintéticos en `tmp_path`. Los tests del adaptador usan `httpx.Client(transport=httpx.MockTransport(handler))`, sin red y con una clave sintética.

**A. Parámetros de cadena del gateway (`api/gateway.py`, `api/providers/base.py`)**
- [ ] CA1 · `require_no_training` por defecto. Dada una cadena sin la clave, cuando se carga con `load_chains`, entonces `Chain.require_no_training is True`. Si una entrada usa un proveedor con `no_training: false`, se lanza `ChainConfigError`, igual que en @05 CA3. Lo mismo ocurre con `require_no_training: true` explícito.
- [ ] CA2 · `require_no_training: false`. Dada una cadena con `require_no_training: false`, cuando sus entradas usan proveedores con `no_training: false` o `true`, entonces carga sin error. Si otra cadena del mismo archivo, sin la clave, usa ese mismo proveedor `no_training: false`, esa cadena sí lanza `ChainConfigError`. Un valor que no es booleano (`"false"`, `0`, `null`) lanza `ChainConfigError`.
- [ ] CA3 · `failover` por defecto y validación. Dada una cadena sin la clave, entonces `Chain.failover == "transient"`. Los valores aceptados son solo `transient` y `any`; cualquier otro (`"all"`, `1`, `null`) lanza `ChainConfigError`. Una clave desconocida a nivel de cadena se sigue rechazando como en @05.
- [ ] CA4 · `failover: transient` no cambia. Dada una cadena con `failover: transient` (o sin la clave), cuando un proveedor lanza `ProviderBadRequest`, `ProviderAuthError`, `ProviderError(404)`, `ProviderConnectionError` o `ProviderInvalidResponse`, entonces la excepción se propaga sin probar la siguiente entrada (@05 D5/D7). Además, `tests/test_05_gateway.py` pasa sin modificarse.
- [ ] CA5 · `failover: any` sin stream. Dada una cadena `any` de 2 entradas, cuando la primera lanza cualquier `ProviderError` y la segunda responde, entonces `call(tier, M)` devuelve la respuesta de la segunda. Si todas fallan con `ProviderError`, se lanza `GatewayUnavailable` con un `Attempt` por entrada cuyo `reason` sigue la tabla de CA7. Si la primera lanza una excepción que **no** es `ProviderError` (p. ej. `ValueError`), esta se propaga y la segunda entrada no se llama.
- [ ] CA6 · `failover: any` con stream. Dada una cadena `any`, cuando la primera entrada falla con un `ProviderError` no transitorio antes del primer token, entonces el resultado entrega los tokens de la segunda **sin** `RESTART`. Cuando falla después de haber entregado tokens, entonces se emite `RESTART` y luego los tokens de la segunda, con la misma semántica de @05 CA12.
- [ ] CA7 · Motivo del intento. `failure_reason(error)` en `providers/base.py` devuelve, en este orden: el valor de `retry_reason(error)` si no es `None` (`timeout`, `rate_limit`, `server_error`); luego `ProviderBadRequest` → `bad_request`; `ProviderAuthError` → `auth`; `status == 404` → `not_found`; `ProviderConnectionError` → `connection`; `ProviderInvalidResponse` → `invalid_response`; cualquier otro caso → `other`. `retry_reason` y `is_retryable` no cambian: `ProviderConnectionError` y `ProviderInvalidResponse` tienen `status is None` y no son reintentables en `transient`. El motivo solo va en `Attempt` y en los logs, nunca con texto del error.

**B. Adaptador `GeminiProvider` (`api/providers/gemini.py`)**
- [ ] CA8 · Mapeo de mensajes. Dado `M`, cuando se llama `complete("m1", M, None, 5)`, entonces se hace **un** `POST` a `{GEMINI_BASE_URL}/models/m1:generateContent` con este cuerpo JSON exacto: `{"systemInstruction":{"parts":[{"text":S}]},"contents":[{"role":"user","parts":[{"text":U1}]},{"role":"model","parts":[{"text":A1}]},{"role":"user","parts":[{"text":U2}]}]}`. Si no hay mensajes `system`, el cuerpo no lleva la clave `systemInstruction`. Si hay varios, sus textos se unen en orden con `"\n\n"` (D1). `stream` usa el mismo mapeo.
- [ ] CA9 · Entradas rechazadas sin llamar a la red. Cuando `tools` no es `None` (incluida la lista vacía `[]`), un `role` está fuera de `system|user|assistant`, un `content` no es `str` o `model` no cumple `^[A-Za-z0-9][A-Za-z0-9._-]*$`, entonces `complete` (o el primer `next()` de `stream`) lanza `ProviderBadRequest` y el transporte recibe **0** peticiones.
- [ ] CA10 · Respuesta de `complete`. Dado un `200` cuyas `candidates[0].content.parts` son `[{"text":"Ho"},{"text":"la"}]`, entonces `complete` devuelve `"Hola"`. Se ignoran las partes con `"thought": true` y las que no tienen `text` (D4). Si el `200` no trae `candidates`, trae `promptFeedback.blockReason` o trae `finishReason: "SAFETY"` sin texto, entonces devuelve `""` sin error.
- [ ] CA11 · `stream` por SSE. Dado un `200` `text/event-stream` con tres eventos `data: {json}` cuyos textos son `"Ho"`, `""` y `"la"`, entonces el `POST` va a `{GEMINI_BASE_URL}/models/m1:streamGenerateContent?alt=sse` y el iterador entrega exactamente `["Ho", "la"]`. Un cuerpo sin eventos, o con eventos que solo traen `finishReason: "SAFETY"` o `promptFeedback.blockReason`, produce un iterador vacío sin error.
- [ ] CA12 · Estado HTTP → clase de error, tanto en `complete` como en el primer `next()` de `stream`: `429` → `ProviderRateLimit`; `500` y `503` → `ProviderServerError(status)`; `400` → `ProviderBadRequest`; `401` y `403` → `ProviderAuthError(status)`; `404` y cualquier otro código fuera de 2xx → `ProviderError(status)`, sin ser instancia de las subclases anteriores. Un `httpx.TransportError` que no sea timeout (por ejemplo `ConnectError`) → `ProviderConnectionError`.
- [ ] CA13 · Error dentro del flujo y JSON inválido. Si llega un evento `data: {"error": {"code": N, ...}}`, se lanza la clase que indica CA12 para `N`; si no trae un `code` entero, se lanza `ProviderInvalidResponse`. Un evento `data:` que no es JSON, o un cuerpo `200` que no es JSON o no tiene la forma esperada en `complete`, lanza `ProviderInvalidResponse`.
- [ ] CA14 · Timeout. Si el transporte lanza cualquier `httpx.TimeoutException` (`ConnectTimeout`, `ReadTimeout`, `WriteTimeout`, `PoolTimeout`), entonces se lanza `ProviderTimeout`, haya o no tokens entregados. Cada petición lleva en `request.extensions["timeout"]` los cuatro valores (`connect`, `read`, `write`, `pool`) iguales a `timeout_s`.
- [ ] CA15 · La clave nunca se expone. Con la clave sintética `K`, la cabecera `x-goog-api-key` vale `K` y `K` no aparece en `str(request.url)` (no hay parámetro `key`). Para cada error de CA9 y de CA12 a CA14: `str(err)`, `repr(err)` y `err.args` no contienen `K`, ni el texto de ningún mensaje, ni el del cuerpo de la respuesta; además, `err.__cause__ is None` y `err.__suppress_context__ is True`.
- [ ] CA16 · Cierre del flujo. Si se llama `close()` sobre el iterador de `stream` después del primer elemento, como hace el gateway, entonces la respuesta HTTP queda cerrada: el `SyncByteStream` del doble registra su `close()`. Ante cualquier error de CA12 a CA14 la respuesta también queda cerrada.
- [ ] CA17 · Construcción y cliente. Si `api_key` es vacío, solo espacios o no es `str`, entonces `GeminiProvider(api_key)` lanza `ValueError` sin incluir el valor recibido. Un `client` inyectado se usa para todas las peticiones y `close()` **no** lo cierra; con `client=None` el adaptador crea su propio `httpx.Client` y `close()` sí lo cierra (D5). El módulo no importa ningún SDK de proveedor (`google`, `genai`), solo `httpx`, la biblioteca estándar y `providers.base` (regla 2).

**C. Configuración y alarma**
- [ ] CA18 · `api/chains.yaml`. Al cargar el archivo real con `load_chains`, se cumple todo lo siguiente:
  - `dev` queda **idéntica** a hoy (`ref_provider_a/b`, `# @05 CA4`, timeout 15) y `test_05_ca4_real_chains_structure` pasa sin cambios.
  - `providers` declara `gemini_free` con `no_training: false`.
  - `beta_free` tiene `require_no_training: false`, `failover: any` y `first_token_timeout_s: 20`.
  - Todas las entradas de `beta_free` usan `gemini_free`, y cada nivel tiene ≥ 2 entradas con modelos distintos entre sí.
  - El archivo tiene una línea de comentario con `referencial` y otra que dice que `beta_free` solo vale con la wiki sintética.
- [ ] CA19 · Respaldo a través del `Gateway` real con `beta_free`. Se usa la cadena `beta_free` real y `GeminiProvider` con un doble. Cuando `call("fast", M)` recibe un `429` del primer modelo y un `200` del segundo, devuelve el texto del segundo y el doble ve las peticiones en el orden de la cadena. Lo mismo ocurre si el primero responde `404`, gracias a `failover: any`. `call("smart", M, stream=True)` con `429` en el primero entrega los tokens del segundo sin `RESTART`. Si todos los modelos del nivel fallan, se lanza `GatewayUnavailable` con los motivos de CA7.
- [ ] CA20 · Alarma de la wiki sintética (aceptada, P5). El test primero afirma que la cadena `beta_free` existe en el `api/chains.yaml` real y tiene `require_no_training: false` (así la alarma no puede quedar inactiva sin que el test falle). Luego, si alguna cadena del `api/chains.yaml` real tiene `require_no_training: false`, entonces `load_settings({}).wiki_dir == repo_root / "tests" / "fixtures" / "wiki"`. El test falla si la wiki por defecto deja de ser la sintética mientras exista una cadena así.
- [ ] CA21 · Dependencias. Al leer `api/pyproject.toml` con `tomllib`, `httpx` está en `project.dependencies` y ya no en `dependency-groups.dev`. `tool.uv.exclude-newer`, `exclude-newer-package`, `no-build` y `no-build-package` conservan `"3 days"`, `{}`, `true` y `[]`. `api/uv.lock` se regenera con `uv lock` y `uv lock --check` pasa.
- [ ] CA22 · `.env.example`. El archivo de la raíz tiene una línea exacta `GEMINI_API_KEY=` y ninguna línea sin comentar tiene valor. `.gitignore` sigue ignorando `.env` y no ignora `.env.example` (`git check-ignore`).

### Qué NO debe ocurrir ni revelarse
- [ ] Ningún proveedor se declara `no_training: true` sin que una persona lo confirme según sus términos. `gemini_free` se declara `false`.
- [ ] Una cadena con `require_no_training: false` nunca se usa con la wiki real (regla 8). La comprobación al arrancar la app es de @15.
- [ ] La clave de API nunca va en la URL, en errores, en logs ni en tests (solo valores sintéticos).
- [ ] Los errores y los `Attempt` nunca incluyen el texto de los mensajes (preguntas, páginas) ni el de la respuesta del proveedor; solo estado y motivo.
- [ ] Con `failover: any`, una excepción que no es `ProviderError` (error de código) nunca se oculta probando otro modelo.
- [ ] Ningún test llama a la red ni a Gemini real, y ninguno usa contenido de `wiki/`.
- [ ] El adaptador no decide si hay respuesta o "sin respuesta": eso es de `api/coverage.py` (regla 4).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `complete("m1", M, None, 5)`, doble `200` con partes `"Ho"`, `"la"` | `"Hola"` |
| `stream(...)`, doble SSE `"Ho"`, `""`, `"la"` | iterador `["Ho", "la"]` |
| Pregunta sin cobertura en la wiki sintética | el adaptador solo devuelve texto; la decisión y el mensaje `no_answer` de `messages/es-CL.yaml` son de @10/@12 |
| Doble con `finishReason: "SAFETY"` sin texto | `complete` → `""`; `stream` → iterador vacío |
| `beta_free.fast`: `404` del modelo 1, `200` del modelo 2 | texto del modelo 2; `Attempt(reason="not_found")` |
| `dev` (transient): `ProviderBadRequest` en la entrada 1 | se propaga; la entrada 2 no se llama |
| `beta_free` (any): `ValueError` en la entrada 1 | se propaga; la entrada 2 no se llama |
| Cadena con `require_no_training: false` y un proveedor `no_training: false` | carga; la misma combinación en una cadena sin la clave → `ChainConfigError` |
| Doble `403` con un cuerpo que contiene la clave | `ProviderAuthError(403)`; ni la clave ni el cuerpo aparecen en el error |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# api/providers/base.py  (@14 CA7, CA12, CA13) — se agregan; lo existente no cambia
class ProviderConnectionError(ProviderError):   # status None; sin respuesta y sin timeout
    def __init__(self) -> None: ...
class ProviderInvalidResponse(ProviderError):   # status None; cuerpo/evento no JSON o forma inesperada
    def __init__(self) -> None: ...
def failure_reason(error: ProviderError) -> str: ...   # tabla de CA7

# api/gateway.py  (@14 CA1-CA6) — call(...) no cambia
FAILOVER_MODES: tuple[str, ...] = ("transient", "any")
_CHAIN_KEYS = frozenset({"first_token_timeout_s", "require_no_training", "failover", *TIERS})

@dataclass(frozen=True)
class Chain:
    name: str
    tiers: Mapping[str, tuple[ChainEntry, ...]]
    first_token_timeout_s: float
    require_no_training: bool = True      # @14 CA1 CA2
    failover: str = "transient"           # @14 CA3

# Regla única de motivo, usada en _complete, _open y _stream (reemplaza las 3 llamadas directas a retry_reason):
#   transient → retry_reason(error)
#   any       → failure_reason(error) si isinstance(error, ProviderError), si no None
#   None → la excepción se propaga

# api/providers/gemini.py  (@14 CA8-CA17)
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"   # P3: v1beta

class GeminiProvider:  # implementa providers.base.Provider
    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None: ...
    def complete(self, model: str, messages: list[dict], tools: list[dict] | None,
                 timeout_s: float) -> str: ...
    def stream(self, model: str, messages: list[dict], tools: list[dict] | None,
               timeout_s: float) -> Iterator[str]: ...   # generador: la petición ocurre en el primer next()
    def close(self) -> None: ...                          # cierra solo el cliente propio (D5)
```
- `_load_entry` recibe el `require_no_training` de su cadena. Solo con `true` aplica la verificación `providers[provider] is True` de @05 CA3.
- Peticiones Gemini: `POST {GEMINI_BASE_URL}/models/{model}:generateContent` y `POST …:streamGenerateContent?alt=sse`. Cabeceras: `x-goog-api-key` y `content-type: application/json`. Cada petición lleva `timeout=httpx.Timeout(timeout_s)` y no lleva `generationConfig`.
- Roles: `system` → `systemInstruction`, `user` → `user`, `assistant` → `model`. El texto sale de `candidates[0].content.parts[*].text`, sin las partes `thought: true`. En SSE, cada línea `data: <json>` es un evento; se ignoran las líneas vacías, los comentarios (`:`) y los demás campos.
- Todos los errores se lanzan con `raise … from None`, con los constructores de `providers/base.py` (que solo llevan `status`).
- `api/chains.yaml`: `dev` y `ref_provider_a/b` quedan sin tocar y se agrega lo siguiente (IDs referenciales, P1):
```yaml
providers:
  # @14 CA18 · Gemini free tier: SÍ entrena con las entradas → declarado honestamente.
  gemini_free:
    no_training: false
chains:
  # @14 CA18 · modo Beta gratuita (contraparte de dev/@05). Solo válido con la wiki sintética
  # (tests/fixtures/wiki), regla 8; la verificación al arrancar es de @15. IDs referenciales:
  # confirmar en la lista de modelos de AI Studio y sus reglas de free tier al implementar.
  beta_free:
    require_no_training: false
    failover: any
    first_token_timeout_s: 20    # referencial (P6)
    fast:
      - {provider: gemini_free, model: gemini-3.5-flash-lite}
      - {provider: gemini_free, model: gemini-3.8-flash}
    smart:
      - {provider: gemini_free, model: gemini-3.8-flash}
      - {provider: gemini_free, model: gemini-3.5-flash-lite}
```

### Archivos a crear / modificar
- `api/providers/base.py` (agregar 2 clases y `failure_reason`)
- `api/gateway.py` (`_CHAIN_KEYS`, `Chain`, `_load_chain`, `_load_entry`, regla de motivo)
- `api/providers/gemini.py` (nuevo)
- `api/chains.yaml` (agregar `gemini_free` y `beta_free`)
- `api/pyproject.toml` (mover `httpx`) · `api/uv.lock` (se regenera con `uv lock`, no a mano)
- `.env.example` (nuevo)
- `tests/test_14_gemini_provider.py` (nuevo)

### Dependencias
`httpx` ya está bloqueado en `api/uv.lock` como dependencia de desarrollo y pasa a runtime. Trae a runtime `httpcore`, `h11`, `certifi` e `idna`, que también están bloqueados; `anyio` ya llega por FastAPI.

| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| httpx | la ya bloqueada en `api/uv.lock` (0.29.0), sin cambio de versión | cliente HTTP síncrono con streaming y `MockTransport` para el adaptador REST | `urllib.request` (sin streaming cómodo ni doble de transporte); SDK `google-genai` (descartado: SDK de proveedor, más superficie) | BSD-3-Clause | no (wheel; `no-build = true`) | cumple `exclude-newer = "3 days"` (bloqueada en `uv.lock`) |

### Casos borde
- Varios mensajes `system` → se unen con `"\n\n"` (D1). Mensajes seguidos del mismo rol se envían tal cual.
- Un ID de modelo mal escrito da `404`: en `beta_free` se pasa al siguiente modelo (`not_found`); en `dev` se propaga.
- Un `401/403` en `beta_free` (clave mala) → se prueban todos los modelos y termina en `GatewayUnavailable` con `auth` en cada intento. Es una petición extra por modelo, aceptable por la decisión de la persona.
- Con `failover: any`, `navigator.py` y `answer.py` reciben `GatewayUnavailable` en vez de un `ProviderError` suelto; ambos ya lo traducen a `gateway_unavailable`, así que no requieren cambios.
- Una respuesta vacía o bloqueada por seguridad da `""` o un flujo vacío, no un error. Qué se muestra lo deciden @11/@12.
- Un timeout a mitad del flujo → `ProviderTimeout` → siguiente entrada con `RESTART` (@05 CA12).

### Riesgos
- R1 · **Regla 8 con `beta_free`.** El free tier entrena con las entradas (preguntas, páginas enviadas, respuestas). Es aceptable solo porque `wiki/` no tiene páginas y la wiki por defecto es `tests/fixtures/wiki` (@04). Mitigaciones: la declaración honesta `no_training: false`, la alarma CA20 y la verificación al arrancar en @15. CA20 no cubre `KB_WIKI_DIR` apuntando a `wiki/` en el entorno; eso lo cubre @15. **Paso al modo @05**: antes de apuntar la wiki a `wiki/`, de agregar páginas reales o de correr eval sobre la wiki real, se cambia a `KB_CHAIN=dev` con proveedores pagados cuyo `no_training: true` confirme una persona, en un plan propio.
- R2 · Los IDs y las cuotas del free tier cambian sin aviso. Con `failover: any`, un ID retirado ya no corta la cadena, pero sí suma latencia.
- R3 · `fast` y `smart` comparten los dos modelos y sus cuotas diarias: agotar uno afecta a ambos niveles.
- R4 · Los modelos que razonan pueden demorar el primer token. `first_token_timeout_s: 20` en `beta_free` (`dev` sigue en 15) y, con `failover: any`, un timeout pasa al siguiente modelo. Si no alcanza, la alternativa es bajar el presupuesto de razonamiento con `generationConfig.thinkingConfig` en un plan propio.
- R5 · Tamaño (**riesgo aceptado**, P8): 7 archivos (más `uv.lock`) y se mezclan gateway, adaptador y config; supera la regla (~5 archivos). La persona decidió mantener un solo @14. Solo como referencia, si hiciera falta dividirlo: @14 = parámetros de cadena (A: `base.py`, `gateway.py`, tests CA1–CA7) y un `@new` "Adaptador Gemini y cadena beta_free" = B y C.

### Fuera de alcance de este ticket
- **@15 "Armado de la app y del pipeline de eval"**:
  - leer `GEMINI_API_KEY` y el selector `KB_CHAIN` (por defecto `beta_free` en esta fase);
  - registrar `{"gemini_free": GeminiProvider(...)}`;
  - negarse a arrancar si la cadena elegida tiene `require_no_training: false` y la wiki no es la sintética (incluido `KB_WIKI_DIR`);
  - pasar el `ChatService` real a `create_app` y definir `access_id`;
  - `build_pipeline` y las preguntas de eval con `specs: ["10"]`, `["11"]`, `["12"]` y `["14"]`.
- Registrar los `Attempt` (motivos) en `logs/traces.jsonl`: es el `@new` sugerido en @09.
- Otros proveedores (Ollama, pagados), `tools`/function calling, `generationConfig` (temperatura, tokens, `thinkingConfig`) y reintentos o backoff dentro del mismo modelo.
- Avisos al tester en la interfaz: no se hacen (P4).
- Cambiar la regla 8 o el texto de CLAUDE.md.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @14`: veredicto "listo para aprobar"; el estado `aprobado` lo pone una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @14` (al menos uno por CA, etiquetados `@14 CAx`) y `make test` en verde, con **`tests/test_05_gateway.py` sin modificaciones** (CA4, CA18).
- [ ] `/eval-runner @14`: obligatoria porque toca el gateway, **diferida a @15** (P7, aceptado). Se corre con `beta_free` y solo con la wiki sintética.
- [ ] `/code-reviewer @14` sin hallazgos bloqueantes (revisar en especial CA4, CA15 y R1).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@14]`.
- [ ] Aceptación del funcional en el ambiente beta (después de @15).

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/providers/base.py` | `ProviderConnectionError`, `ProviderInvalidResponse` | CA7, CA12, CA13 | hecho |
| código | `api/providers/base.py` | `failure_reason()` | CA7 | hecho |
| código | `api/gateway.py` | `_CHAIN_KEYS`, `FAILOVER_MODES`, `Chain.require_no_training`, `Chain.failover` | CA1, CA2, CA3 | hecho |
| código | `api/gateway.py` | `_load_chain()`, `_load_entry()` | CA1, CA2, CA3 | hecho |
| código | `api/gateway.py` | regla de motivo en `Gateway._complete()`, `_open()`, `_stream()` | CA4, CA5, CA6 | hecho |
| código | `api/providers/gemini.py` | `GEMINI_BASE_URL` | CA8, CA11 | hecho |
| código | `api/providers/gemini.py` | `GeminiProvider.__init__()`, `close()` | CA17 | hecho |
| código | `api/providers/gemini.py` | `GeminiProvider.complete()` | CA8, CA9, CA10, CA12, CA13, CA14, CA15 | hecho |
| código | `api/providers/gemini.py` | `GeminiProvider.stream()` | CA8, CA9, CA11, CA12, CA13, CA14, CA15, CA16 | hecho |
| código | `api/providers/gemini.py` | mapeo de mensajes y de estados (funciones privadas) | CA8, CA9, CA12, CA13 | hecho |
| config | `api/chains.yaml` | `providers.gemini_free`, `chains.beta_free` (`# @14 CA18`) | CA18, CA19, CA20 | hecho |
| config | `api/pyproject.toml` | `project.dependencies` (`httpx`), `dependency-groups.dev` (`# @14 CA21`) | CA21 | hecho |
| config | `api/uv.lock` | regenerado con `uv lock` | CA21 | hecho |
| config | `.env.example` | `GEMINI_API_KEY=` (`# @14 CA22`) | CA22 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca1_require_no_training_default` | CA1 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca2_require_no_training_false` | CA2 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca3_failover_default_and_validation` | CA3 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca4_transient_unchanged` | CA4 | hecho |
| test | `tests/test_05_gateway.py` | suite @05 sin modificar, en verde | CA4 | sin cambios (evidencia CA4) |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca5_failover_any_complete` | CA5 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca6_failover_any_stream` | CA6 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca7_failure_reason_table` | CA7 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca8_message_mapping` | CA8 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca9_rejected_inputs_no_request` | CA9 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca10_complete_text_and_empty` | CA10 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca11_stream_sse_chunks_and_empty` | CA11 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca12_status_to_error_class` | CA12 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca13_stream_error_event_and_invalid_json` | CA13 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca14_timeout` | CA14 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca15_key_not_in_url_nor_errors` | CA15 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca16_stream_close_closes_response` | CA16 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca17_constructor_client_and_no_sdk` | CA17 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca18_chains_beta_free_and_dev_untouched` | CA18 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca19_beta_free_fallback_real_gateway` | CA19 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca20_relaxed_chain_requires_synthetic_wiki` | CA20 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca21_httpx_runtime_dependency` | CA21 | hecho |
| test | `tests/test_14_gemini_provider.py` | `test_14_ca22_env_example_placeholder` | CA22 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca1_dependencies_and_uv_settings` (conjuntos de deps con `httpx`) | CA21 | ajustado por CA21 |
| test | `tests/test_04_config_messages_fakes.py` | `test_04_ca13_pyyaml_dependency_and_tag` (conjuntos de deps con `httpx`) | CA21 | ajustado por CA21 |
| eval | `eval/questions.jsonl` | ids con `specs: ["14"]` (se escriben en @15) | CA19 | diferido a @15 |

## 5. Preguntas abiertas
Respuestas de la persona (2026-12-02):
- P1 · IDs referenciales de `beta_free`: `fast` = `gemini-3.5-flash-lite` → `gemini-3.8-flash`; `smart` = `gemini-3.8-flash` → `gemini-3.5-flash-lite`. Se confirman al implementar con la lista de modelos de AI Studio y sus reglas de free tier. Puede entrar un Gemini 4 si tiene free tier. Se mantiene "referencial".
- P2 · Resuelta con `failover: any` (CA5–CA7): error de conexión → `connection`, siguiente modelo.
- P3 · `v1beta` (`systemInstruction` y streaming SSE según AI Studio); la URL base es una constante del módulo.
- P4 · Sin aviso en la app: con la wiki sintética de la Beta no hay daño.
- P5 · Alarma aceptada y adaptada a `require_no_training: false` (CA20).
- P6 · `first_token_timeout_s: 20` en `beta_free`; `dev` sigue en 15. Alternativa si falla: `thinkingConfig` (R4).
- P7 · Se acepta diferir la eval a @15.
- P8 · Se mantiene un solo @14 (decisión de la persona).

Pendientes: ninguna.

### Decisiones propuestas (las confirma el revisor o la persona)
- D1 · Varios `system` → una sola `systemInstruction` unida con `"\n\n"`.
- D2 · Entradas inválidas (rol, `content`, `model`, `tools`) → `ProviderBadRequest` sin petición. En `beta_free` eso pasa al siguiente modelo, que fallará igual y terminará en `GatewayUnavailable` (`bad_request`).
- D3 · Error de conexión y JSON inválido se modelan como subclases de `ProviderError` en `base.py` (no en `gemini.py`), para que el gateway asigne el motivo sin conocer al proveedor.
- D4 · Las partes con `thought: true` se ignoran.
- D5 · El adaptador cierra solo el cliente que crea.
