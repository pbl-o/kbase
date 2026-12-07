# Estado de la Beta (2026-12-07)

Foto del repo al cerrar la Beta: specs @01–@17, un commit por spec. Las rutas son las previas a la reestructura @18 (`api/`, `web/`, `demo/wiki`). Después de @18 pasan a `server/`, `client/` y `wiki/demo`.

## 1. Qué hay
- **Una página de chat** (`web/app/page.tsx`, `web/app/ChatScreen.tsx`): una pregunta produce una respuesta en stream, con chips de cita por página. No hay cuentas, sesiones ni historial.
- **Un endpoint** `POST /chat/stream` (`api/main.py`, `create_app`) que emite SSE con los eventos fijos `status`, `token`, `restart`, `sources`, `done` y `error` (`api/chat.py`, `SSE_EVENTS`).
- **Una wiki demo ficticia** (`demo/wiki/`): 31 páginas de razas de perros más `_index.md`, generadas a partir de `demo/source/base_conocimiento_perros_wiki.xlsx`.
- **Un gateway de LLM** con cadenas de respaldo (`api/gateway.py`, `api/chains.yaml`) y un único adaptador real: Gemini por REST (`api/providers/gemini.py`).
- **Logs de metadatos** (`api/gaplog.py`, `LogWriter`): `logs/traces.jsonl` y `logs/gaps.jsonl`.
- **Un harness de evaluación** (`api/eval_harness.py`, `make eval`). `eval/questions.jsonl` todavía está vacío.
- **Tests sin red**: 589 pytest (1 omitido) y 92 vitest. `make lint` en verde.

## 2. Cómo funciona una pregunta
```
navegador ──POST /chat/stream──▶ Next.js (rewrite, web/next.config.ts) ──▶ FastAPI
  ChatService.events (api/chat.py)
   1. status{retrieving}
   2. Navigator.retrieve (api/navigator.py)
        a) select  : gateway.call("fast")  → hasta MAX_PAGES=3 páginas del índice
        b) assess  : gateway.call("fast")  → covered_by / missing
        c) coverage.classify_coverage → full | partial | none
   3. coverage.decide (api/coverage.py)   → answer | no_answer  (en código, regla 4)
   4. status{answering} + Answerer.stream (api/answer.py) → gateway.call("smart", stream=True)
        tokens [[p:id]] → coverage.validate_citations (solo páginas leídas)
   5. sources{pages} → done{coverage}
   6. LogWriter: trace siempre; gap si coverage es partial o none
```
Cada pregunta con respuesta hace **3 llamadas** al modelo: select, assess y answer. Con `coverage=none` hace 1 o 2, y la app responde con el mensaje fijo, sin texto del LLM.

## 3. Gateway y free tier de Gemini
- **Contrato:** `Gateway.call(tier, messages, tools=None, stream=False)`, con `tier ∈ fast|smart` (`TIERS`).
- **Cadenas en `api/chains.yaml`:**
  - `dev` (@05) usa proveedores referenciales (`ref_provider_a/b`, `no_training: true`), `failover: transient` y `require_no_training: true` por defecto. Hoy no tiene adaptador real.
  - `beta_free` (@14) usa 4 modelos de `gemini_free` por tier, con `no_training: false` declarado honestamente, `require_no_training: false`, `failover: any` y `first_token_timeout_s: 20`.
- **Selector:** la variable `KB_CHAIN` elige la cadena; por defecto es `beta_free` (`api/bootstrap.py`, `DEFAULT_CHAIN`).
- **Reglas de failover** (`api/providers/base.py`):
  - En modo `transient`, `retry_reason` cambia de proveedor solo con timeout, 429 o 5xx.
  - En modo `any`, `failure_reason` cambia ante cualquier `ProviderError` y deja la razón solo como metadato.
- **Stream:** el primer token se lee antes de comprometerse con un proveedor (`Gateway._open`). Si un proveedor falla después de emitir tokens, se pasa al siguiente y se emite `RESTART` una vez confirmado el respaldo (`Gateway._stream`).
- **Adaptador Gemini:** usa httpx, sin SDK, contra `streamGenerateContent?alt=sse`. La llave viaja en el header `x-goog-api-key` (`GEMINI_API_KEY`). Los errores llevan solo el status HTTP, nunca la llave ni el cuerpo.
- **Guard de la regla 8:** si la cadena no exige `no_training`, la app solo arranca sobre una wiki listada en `SYNTHETIC_WIKI_DIRS` (`tests/fixtures/wiki` o `demo/wiki`), sin symlinks (`bootstrap._check_synthetic_wiki`). Si no, falla con `free_chain_requires_synthetic_wiki` y la API responde 503 `chat_unavailable`.

## 4. Wiki demo
- **Contenido:** el tema es ficticio a propósito (razas de perros), para poder usar el free tier de Gemini sin exponer contenido real (regla 8).
- **Selección:** `KB_WIKI_DIR=demo/wiki` la selecciona. Sin esa variable, el valor por defecto de `load_settings` sigue siendo `tests/fixtures/wiki` (riesgo R-04-R2).
- **Wiki real:** la oficial (`../kb-repo`) tiene solo `wiki/_index.md`, `public/glosario.md` y `raw/.gitkeep`, y está enlazada como `wiki → ../kb-repo/wiki` (symlink ignorado por git).

## 5. Qué funciona y qué no

| Área | Estado | Detalle |
| --- | --- | --- |
| Tests y lint | ✅ | `make test` (589 + 92) y `make lint` en verde, sin red. |
| Gateway: cadenas, failover, `RESTART` | ✅ | `api/gateway.py`, tests `test_05` y `test_14`. |
| Adaptador Gemini | ✅ | Sin SDK; errores saneados. |
| Guard de la regla 8 | ✅ | `test_15` y `test_16`. |
| Navegador select + assess | ✅ | Funciona, pero en 2 pasos fijos y no con el bucle de herramientas del maestro (`read_index`/`grep`/`read_page`, 8 lecturas). |
| Decisión de cobertura en código | ✅ | `coverage.decide`. |
| Citas verificadas | ✅ | `coverage.validate_citations` y `citation_violation`. |
| Página de chat con chips | ✅ | `web/lib/chat.ts`, `web/lib/chatSession.ts`. |
| Tests propios de `POST /chat/stream` | ❌ | `tests/test_12_chat_stream.py` está planificado pero no existe (R-12-tests). |
| Proveedor y tokens en trazas | ❌ | `provider=None` en `ChatService._write_logs`; no se lee `usageMetadata` (R-trace-provider). |
| Circuit breaker y pacing | ❌ | Un 429 de cuota cae en cascada en las 4 entradas de `beta_free` (R-free-quota). |
| Timeouts por capas | ❌ | `first_token_timeout_s` se usa como timeout total de httpx. |
| Failover por error de conexión en `dev` | ⚠️ | El maestro lo pide; `retry_reason` no lo incluye. |
| Deploy (Compose, Caddy, puerta de acceso, rate limit por IP) | ❌ | `deploy/` está vacío. |
| Ollama | ❌ | No existe adaptador. |
| Set de evaluación (≥100 preguntas) | ❌ | `eval/questions.jsonl` vacío; evals diferidas por política. |
| Textos finales (`no_answer`, errores) | ⚠️ | Provisorios (R-04-R1, memoria `pending-general-eval-review`). |

## 6. Desviaciones respecto del documento maestro
- El navegador es de 2 pasos en vez del bucle de herramientas: es más barato y predecible, pero menos exhaustivo.
- Hay dos cadenas (`dev` de pago y `beta_free`) con la misma lógica de gateway, en vez de una sola `dev` con modelos gratis, una llave de pago y Ollama.
- No hay puerta de acceso, rate limit por IP ni HTTPS. Son trabajo de deploy, todavía no especificado.
- El hosting quedó como decisión abierta (ver el informe de traspaso).
