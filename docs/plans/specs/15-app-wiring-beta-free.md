# Plan: @15 · Armado del servicio real del chat (beta_free + wiki sintética)
<!-- Archivo: docs/plans/15-app-wiring-beta-free.md · Plantilla v1.3 -->
Spec: @15 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-02

## 0. Contexto
- Hoy `api/main.py` crea `app = create_app()` sin servicio: `POST /chat/stream` siempre responde 503 `chat_unavailable` (@12 CA9b provisorio). Con el adaptador Gemini (@14) ya se puede armar el servicio real. Este plan es la primera parte del `@new` comprometido en @12 / @14 "Fuera de alcance".
- Hallazgo: `web/lib/chat.ts` usa la ruta relativa `"/chat/stream"` y no existe proxy en la configuración de Next, por lo que en local la web no llega a la API. Se resuelve con `rewrites` (D4).
- Objetivo: que el tester funcional pruebe el chat end-to-end **en local** con la cadena `beta_free` sobre la wiki sintética `tests/fixtures/wiki`.
- **División (regla de tamaño):** @15 = `api/bootstrap.py` + `api/main.py` + `web/next.config` + wiki sintética + instrucciones de prueba manual. @16 sugerido (`/spec-creator @new`): `eval_harness.build_pipeline(chain)` + preguntas de eval (ver "Fuera de alcance").
- Depende de: @04 (config, mensajes), @05/@14 (gateway, cadenas, Gemini), @06 (WikiReader), @08 (Navigator), @09 (LogWriter), @11 (Answerer), @12 (ChatService, create_app), @13 (`web/lib/chat.ts`).
- Toca contratos fijos: ninguno. `create_app(service)`, `ChatService.__init__` y los eventos SSE no cambian; `access_id` sigue `None` (D3).

## 1. Historia de usuario (Funcional)
- **Como** tester funcional
- **Quiero** abrir el chat en mi computador, escribir una pregunta sobre la wiki de prueba y ver la respuesta con sus fuentes
- **Para** validar la experiencia básica de la Beta antes de usar la wiki real

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado un entorno con `GEMINI_API_KEY` no vacía, `KB_CHAIN` ausente y `KB_WIKI_DIR` ausente, cuando se llama `build_service(env, provider_factories={"gemini_free": fake_factory})`, entonces devuelve un `ChatService` cuyo gateway usa la cadena `beta_free`, y la fábrica de `gemini_free` se invoca una sola vez con la clave y ninguna otra fábrica se invoca (sin red). Sin `provider_factories`, la fábrica por defecto de `gemini_free` es `GeminiProvider`.
- [ ] CA2 · Dado `KB_CHAIN` con un nombre válido de `chains.yaml`, cuando se llama `build_service(env)`, entonces se usa esa cadena; dado un nombre inexistente, entonces devuelve `None` y registra el código `chain_unknown`.
- [ ] CA3 · Dado `GEMINI_API_KEY` ausente o en blanco, cuando se llama `build_service(env)`, entonces devuelve `None` y registra `missing_api_key`; y `create_app(None)` responde 503 `{"error":"chat_unavailable"}` (comportamiento @12 intacto).
- [ ] CA4 · Dada una cadena que usa un proveedor sin adaptador (p. ej. `dev` con `ref_provider_a`), cuando se llama `build_service(env)`, entonces devuelve `None`, registra `provider_without_adapter` y no construye ningún proveedor.
- [ ] CA5 · (Guardia regla 8) Dada una cadena con `require_no_training: false` y un `settings.wiki_dir` cuya ruta resuelta no es `repo_root/tests/fixtures/wiki` resuelta (incluido `KB_WIKI_DIR` apuntando a otra carpeta, absoluta o relativa), cuando se llama `build_service(env)`, entonces devuelve `None`, registra `free_chain_requires_synthetic_wiki` y no construye proveedor, gateway ni lector de wiki.
- [ ] CA6 · Dado `chains.yaml` inválido o ilegible, catálogo de mensajes inválido, prompts ausentes, wiki inexistente o directorio de logs inutilizable, cuando se llama `build_service(env)`, entonces devuelve `None` y registra un código fijo (`chains_invalid`, `messages_invalid`, `prompts_unavailable`, `wiki_unavailable`, `logs_unavailable`); nunca lanza excepción. Traducciones explícitas: `NavigatorError("prompt_unavailable")` (@08) → `prompts_unavailable`; cualquier excepción al construir `LogWriter(settings.logs_dir)` → `logs_unavailable`. En todos los casos la ruta responde 503 `{"error":"chat_unavailable"}`.
- [ ] CA7 · Dado cualquier fallo de armado, cuando se registra en el log del proceso (logger `kb.bootstrap`, nivel WARNING), entonces el registro contiene solo el código fijo y, si aplica, el nombre de la cadena; nunca la clave, rutas, texto de excepciones ni texto de la wiki. La respuesta HTTP al usuario sigue siendo exactamente `{"error":"chat_unavailable"}`.
- [ ] CA8 · Dado el módulo `api/main.py`, cuando se importa, entonces `app = create_app(build_service())` (lee `os.environ`, nunca `.env`); con el entorno de tests/CI (sin clave) la ruta responde 503.
- [ ] CA9 · Dado un servicio armado con `build_service(env, provider_factories={"gemini_free": fake})` sobre `tests/fixtures/wiki` (sin red), donde el proveedor doble devuelve respuestas guionizadas para el navigator (selección y evaluación) y para el answerer, cuando se hace `POST /chat/stream` con la pregunta full "¿A qué hora abren el sábado?" (guion: selecciona `horarios`, evaluación full, respuesta con cita), entonces llega la secuencia SSE `status → … → sources → done` de @12 con `sources` que incluye la página de horarios y `done` con `coverage: "full"`; y con la pregunta none "¿Cuál es la clave del wifi?" (guion: evaluación none), llega el mensaje `no_answer` del catálogo y `done` con `coverage: "none"`. (El test verifica el cableado, no al modelo.)
- [ ] CA10 · Dado el repositorio, cuando `WikiReader` (@06) carga `tests/fixtures/wiki`, entonces lista exactamente 4 páginas (`horarios`, `menu`, `medios-de-pago`, `reservas`) con `title` en el frontmatter, sin páginas omitidas por formato, y `read_index()` devuelve `_index.md` no vacío. Todo el contenido es del tema ficticio "Cafetería La Taza Azul" (D5).
- [ ] CA11 · Dado `web/next.config.ts`, cuando se importa la config: (a) `compress` es `false`; (b) al evaluar `rewrites()` con `KB_API_URL` ausente **o vacía (`""`)** devuelve `[{ source: "/chat/stream", destination: "http://localhost:8000/chat/stream" }]`; con `KB_API_URL="http://api:9000"` el destino es `"http://api:9000/chat/stream"`. No reescribe ninguna otra ruta. (Test Vitest `web/__tests__/test_15_next_config.test.ts` que importa la config, verifica `compress` y llama `rewrites()`.)

### Qué NO debe ocurrir ni revelarse
- [ ] Nunca enviar contenido de `wiki/` real a `gemini_free` (CA5); nunca leer `.env` desde código.
- [ ] La clave `GEMINI_API_KEY` no aparece en logs, `repr`, respuestas ni trazas.
- [ ] El usuario nunca ve rutas, nombres de proveedor, códigos de armado ni texto de excepciones.
- [ ] Los tests no llaman a la red ni a Gemini.
- [ ] La wiki sintética no contiene texto ni datos de `wiki/` real.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Clave presente, cadena por defecto, wiki sintética; "¿A qué hora abren el sábado?" | SSE con tokens, `sources` con `horarios`, `done` `coverage: "full"` |
| Misma config; "¿Aceptan pago con cripto y hacen delivery?" (solo medios de pago está cubierto) | respuesta parcial citando `medios-de-pago`, `done` `coverage: "partial"` (prueba manual; eval en @16) |
| Misma config; "¿Cuál es la clave del wifi?" (sin cobertura) | mensaje `no_answer` de `messages/es-CL.yaml`, `done` `coverage: "none"` |
| Sin `GEMINI_API_KEY` | 503 `{"error":"chat_unavailable"}`; log `missing_api_key` |
| `KB_WIKI_DIR=wiki` con `beta_free` | 503; log `free_chain_requires_synthetic_wiki` |
| `KB_CHAIN=dev` | 503; log `provider_without_adapter` |
| `KB_LOGS_DIR` no escribible / `LogWriter` falla | 503; log `logs_unavailable` |
| `KB_API_URL=""` en la web | rewrite a `http://localhost:8000/chat/stream` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# api/bootstrap.py
DEFAULT_CHAIN: str = "beta_free"            # @15 CA1 provisorio de esta fase
ProviderFactory = Callable[[str], Provider]  # recibe la clave; por defecto GeminiProvider
ADAPTERS: Mapping[str, str] = {"gemini_free": "GEMINI_API_KEY"}  # proveedor -> variable de clave
DEFAULT_FACTORIES: Mapping[str, ProviderFactory] = {"gemini_free": GeminiProvider}  # @15 CA1

class BootstrapError(Exception):
    code: str   # uno de BOOTSTRAP_CODES

BOOTSTRAP_CODES = ("chain_unknown", "chains_invalid", "missing_api_key",
                   "provider_without_adapter", "free_chain_requires_synthetic_wiki",
                   "messages_invalid", "prompts_unavailable", "wiki_unavailable",
                   "logs_unavailable")

@dataclass(frozen=True)
class Components:            # reutilizable por @16 build_pipeline
    gateway: Gateway
    navigator: Navigator
    answerer: Answerer
    catalog: MessageCatalog
    log_writer: LogWriter

def build_components(env: Mapping[str, str] | None = None,
                     provider_factories: Mapping[str, ProviderFactory] | None = None
                     ) -> Components            # lanza BootstrapError(code)
def build_service(env: Mapping[str, str] | None = None,
                  provider_factories: Mapping[str, ProviderFactory] | None = None
                  ) -> ChatService | None       # None + log WARNING con el código
```
```ts
// web/next.config.ts  (@15 CA11)
const nextConfig: NextConfig = {
  compress: false, // @15 CA11: evita bufferizar el SSE en local (D4b)
  async rewrites() {
    const base = process.env.KB_API_URL || "http://localhost:8000"; // "" = ausente (P7)
    return [{ source: "/chat/stream", destination: `${base}/chat/stream` }];
  },
};
export default nextConfig;
```
- D1 orden de armado: settings → `KB_CHAIN` → `load_chains` → guardia regla 8 (CA5) → adaptadores (CA4) → claves (CA3) → proveedores (una invocación de fábrica por proveedor de la cadena) → `Gateway` → catálogo → `WikiReader(settings.wiki_dir)` → `Navigator(gateway, reader, prompts_dir)` → `Answerer(gateway, catalog, prompts_dir)` → `LogWriter(settings.logs_dir)` → `ChatService(navigator, answerer, catalog, log_writer)`. La guardia va antes de construir cualquier proveedor.
- D1b traducción de errores (CA6): `NavigatorError("prompt_unavailable")` → `prompts_unavailable`; error al cargar prompts del Answerer → `prompts_unavailable`; excepción en `LogWriter(settings.logs_dir)` → `logs_unavailable`. Nunca se propaga la excepción original ni su texto.
- D2 guardia: `settings.wiki_dir.resolve() == (settings.repo_root / "tests" / "fixtures" / "wiki").resolve()`; solo se exige si `chain.require_no_training is False`.
- D3 `access_id`: se mantiene `None` en la Beta (decidido, cierra @12 P2).
- D4 web → API: en local, `rewrites` de Next (`/chat/stream` → `${KB_API_URL || "http://localhost:8000"}/chat/stream`); `web/lib/chat.ts` no cambia (sigue relativa). En el VPS lo resuelve Caddy (sin cambios en este plan). Si ya existe `web/next.config.*`, se edita ese archivo en vez de crear otro.
- D4b streaming: `compress: false` en `web/next.config.ts` desde ya (P6), para que la compresión de Next no acumule el SSE en local; se verifica en el test Vitest de CA11. La API ya envía `Cache-Control: no-cache` y `X-Accel-Buffering: no` (@12). Si aun así los tokens llegan de golpe en la prueba manual, se anota el hallazgo (no bloquea: el contrato SSE no cambia).
- D5 wiki sintética "Cafetería La Taza Azul" (inventada): `tests/fixtures/wiki/_index.md` + `horarios.md`, `menu.md`, `medios-de-pago.md`, `reservas.md`, cada una con frontmatter YAML con `title` (formato @06) y texto corto. Requisitos de contenido: `horarios` incluye el horario del sábado; `medios-de-pago` dice explícitamente qué medios se aceptan (sin cripto); ninguna página menciona delivery ni wifi. Los valores concretos (horas, precios, medios) los define el dev al implementar, siempre ficticios.
- D6 ubicación del test web: convención de @13 (`web/<carpeta>/__tests__/test_NN_*.test.ts`); como `next.config.ts` está en la raíz de `web/`, el test va en `web/__tests__/test_15_next_config.test.ts`.
- `api/main.py`: `app = create_app(build_service())`. Sin otros cambios en la ruta.

### Archivos a crear / modificar
- `api/bootstrap.py` (nuevo)
- `api/main.py` (línea de `app`, comentario `@15 CA8`)
- `web/next.config.ts` (nuevo, `@15 CA11`, incluye `compress: false`)
- `tests/test_15_bootstrap.py` (nuevo)
- `web/__tests__/test_15_next_config.test.ts` (nuevo, Vitest, D6)
- `tests/fixtures/wiki/` `_index.md` + 4 páginas (D5)
- Ningún prompt ni clave de `messages/` nueva (usa `chat_error`, `question_too_long`, `no_answer` existentes).
- `api/chains.yaml`: sin cambios (solo referencia; su comentario @14 ya menciona @15).

### Cómo correr la app localmente (prueba manual)
```bash
# terminal 1 (API); la clave la exporta el shell, nunca un .env leído por código
export GEMINI_API_KEY=...        # clave de AI Studio (free tier)
cd api && uv run uvicorn main:app --reload --port 8000
# terminal 2 (web); KB_API_URL es opcional (por defecto http://localhost:8000)
pnpm --dir web dev
```
- Abrir `http://localhost:3000` y probar las tres preguntas de la tabla de ejemplos (full, partial, none). Verificar que los tokens aparecen progresivamente (D4b).
- Docker Compose (`GEMINI_API_KEY`, `KB_CHAIN`) queda para otro plan; @15 se prueba solo en local.

### Dependencias
ninguna (Next y Vitest ya están en `web/` por @02).

### Casos borde
- `KB_CHAIN=""` → se trata como ausente (`beta_free`), igual que `_get` de @04.
- `KB_WIKI_DIR` relativo que resuelve a `tests/fixtures/wiki` → aceptado.
- `KB_WIKI_DIR` es un symlink hacia otra carpeta → `resolve()` lo sigue y la guardia lo rechaza.
- Cadena `require_no_training: true` cuyos proveedores tienen adaptador → se arma con cualquier wiki (hoy no existe ninguna; `dev` cae en CA4).
- `GeminiProvider` lanza `ValueError` por clave en blanco → `missing_api_key` (se valida antes).
- `KB_API_URL=""` → se trata como ausente (`||`), destino `http://localhost:8000` (P7, CA11).
- Vitest usa su `include` por defecto (`**/*.{test,spec}.?(c|m)[jt]s?(x)`), que cubre `web/__tests__/test_15_next_config.test.ts`. Si `web/tsconfig.json`, la config de Vitest o la de lint excluyen `web/__tests__/` (o la raíz de `web/`), el dev ajusta ese `include`/`exclude` como parte de CA11 y lo anota en Trazabilidad.

### Fuera de alcance de este ticket
- @16 sugerido: `eval_harness.build_pipeline(chain)` reusando `bootstrap.build_components` + preguntas de eval full/partial/none sobre la wiki sintética con `specs: ["10"|"11"|"12"|"14"|"15"]`.
- Cambios a `docker-compose`, Caddy, `.env.example` o CI (paso de `GEMINI_API_KEY`/`KB_CHAIN` en compose → otro plan).
- Adaptadores para `ref_provider_a/b`; cambio de modelos de `chains.yaml`.
- Usar la wiki real.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @15`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @15` (al menos uno por CA) — `make test` en verde (incluye Vitest de CA11).
- [ ] `/eval-runner @15`: no aplica hasta @16 (no cambia navigator, coverage, answer, prompts ni gateway; solo los arma). Se reemplaza por la prueba manual de la sección 2.
- [ ] `/code-reviewer @15` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@15]`.
- [ ] Aceptación del funcional: prueba manual local con `beta_free` (full, partial, none y streaming progresivo).

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/bootstrap.py` | `DEFAULT_CHAIN`, `DEFAULT_FACTORIES`, `build_components()` (cadena, fábricas) | CA1, CA2 | hecho |
| código | `api/bootstrap.py` | `ADAPTERS`, chequeo de adaptadores | CA4 | hecho |
| código | `api/bootstrap.py` | chequeo de clave | CA3 | hecho |
| código | `api/bootstrap.py` | guardia `_check_synthetic_wiki()` | CA5 | hecho |
| código | `api/bootstrap.py` | `BootstrapError`, `BOOTSTRAP_CODES`, traducción `prompt_unavailable`→`prompts_unavailable`, `LogWriter`→`logs_unavailable` | CA6 | hecho |
| código | `api/bootstrap.py` | `build_service()` + log `kb.bootstrap` | CA3, CA6, CA7, CA9 | hecho |
| código | `api/main.py` | `app = create_app(build_service())` | CA8 | hecho |
| código | `web/next.config.ts` | `compress: false`, `rewrites()` `/chat/stream` con `\|\|` | CA11 | hecho |
| config | `web/tsconfig.json` / config Vitest / lint | `include`/`exclude` de `web/__tests__/` (solo si hoy lo excluyen) | CA11 | no requerido (Vitest incluye web/__tests__ por defecto) |
| referencia | `api/chains.yaml` | comentario @14 que menciona @15 (cadena `beta_free`) | CA1 | sin cambios (referencia) |
| datos | `tests/fixtures/wiki/` | `_index.md`, `horarios.md`, `menu.md`, `medios-de-pago.md`, `reservas.md` | CA9, CA10 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca1_default_chain_beta_free_gemini_only` | CA1 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca2_kb_chain_selects_and_unknown_is_none` | CA2 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca3_missing_key_none_and_503` | CA3 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca4_chain_without_adapter_none` | CA4 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca5_free_chain_rejects_non_synthetic_wiki` | CA5 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca6_invalid_config_returns_none` (incluye `prompts_unavailable` y `logs_unavailable`) | CA6 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca7_log_has_only_code_no_key_or_paths` | CA7 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca8_main_app_503_without_key` | CA8 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca9_end_to_end_sse_with_fake_provider` (fábrica `gemini_free` doble con guion navigator+answerer; lee `tests/fixtures/wiki`, solo lectura) | CA9 | hecho |
| test | `tests/test_15_bootstrap.py` | `test_15_ca10_synthetic_wiki_loads` (lee `tests/fixtures/wiki`, solo lectura) | CA10 | hecho |
| test | `web/__tests__/test_15_next_config.test.ts` | `test_15_ca11 compress false and rewrites to KB_API_URL or localhost (empty = absent)` | CA11 | hecho |

## 5. Preguntas abiertas
Resueltas (2026-12-02):
- P1 · `access_id=None` en la Beta (cierra @12 P2) → D3.
- P2 · Web → API en local vía `rewrites` de Next; en VPS, Caddy → D4, CA11.
- P3 · Compose (`GEMINI_API_KEY`, `KB_CHAIN`) queda para otro plan; @15 se prueba local.
- P4 · Wiki sintética "Cafetería La Taza Azul", 4 páginas + `_index.md` → D5, CA10.
- P5 · Aceptado: CA9/CA10 leen `tests/fixtures/wiki` (sintética, solo lectura); el resto usa `tmp_path`.
- P6 · `compress: false` entra en @15 desde ya en `web/next.config.ts`, verificado en el Vitest de CA11 → D4b, CA11.
- P7 · `KB_API_URL` vacío se trata como ausente (`||`) → D4, CA11.
- Ubicación del test Vitest: `web/__tests__/test_15_next_config.test.ts` (convención `__tests__/` de @13) → D6.

Pendientes: ninguna.
