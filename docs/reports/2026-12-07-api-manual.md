# Manual corto de la API (2026-12-07)

Las rutas son las previas a @18. Después de la reestructura, `api/` pasa a ser `server/`, y `prompts/`, `messages/`, `eval/`, `logs/` y `tests/` quedan dentro de `server/`.

## 1. Componentes

| Módulo | Responsabilidad | Símbolos clave |
| --- | --- | --- |
| `api/main.py` | App FastAPI y ruta `POST /chat/stream`. Responde 503 sin servicio y 422 con pregunta inválida. | `create_app`, `app` |
| `api/bootstrap.py` | Arma las piezas reales desde `os.environ` y aplica el guard de la regla 8. | `build_components`, `build_service`, `BootstrapError`, `BOOTSTRAP_CODES`, `SYNTHETIC_WIKI_DIRS` |
| `api/config.py` | Resuelve las rutas desde las variables `KB_*`. | `load_settings`, `Settings` |
| `api/gateway.py` | Cadenas y failover; es el único punto de llamada a modelos. | `load_chains`, `Gateway.call`, `RESTART`, `GatewayUnavailable` |
| `api/providers/base.py` | Errores de proveedor y reglas de failover. | `ProviderError` y sus subclases, `retry_reason`, `failure_reason`, `Provider` |
| `api/providers/gemini.py` | Adaptador REST de Gemini sobre httpx. | `GeminiProvider` |
| `api/wiki_tools.py` | Lectura de la wiki: índice, listado y páginas. | `WikiReader`, `Page`, `PAGE_ID_RE` |
| `api/navigator.py` | `retrieve()` en 2 pasos, select y assess. | `Navigator`, `MAX_PAGES`, `NAV_TIER` |
| `api/coverage.py` | Decisión responder / `no_answer` y validación de citas. | `classify_coverage`, `decide`, `validate_citations` |
| `api/answer.py` | Respuesta con citas, en stream. | `Answerer`, `AnswerStream`, `ANSWER_TIER` |
| `api/chat.py` | Orquesta una pregunta en eventos SSE y escribe los logs. | `ChatService.events`, `format_sse`, `validate_question` |
| `api/gaplog.py` | Escribe `traces.jsonl` y `gaps.jsonl` (solo metadatos). | `LogWriter.record_trace`, `LogWriter.record_gap` |
| `api/messages.py` | Catálogo de textos `messages/es-CL.yaml`. | `load_messages`, `MessageCatalog` |
| `api/eval_harness.py` | Evaluación (`make eval CHAIN= SPEC=`). | — |

## 2. Variables de entorno
- `KB_CHAIN`: cadena de `chains.yaml`. Por defecto `beta_free`.
- `GEMINI_API_KEY`: llave del adaptador `gemini_free` (`ADAPTERS` en `bootstrap.py`). Si falta, el arranque falla con `missing_api_key`.
- Rutas:
  - `KB_ROOT`: raíz del repo. Si es relativa, se resuelve contra el directorio actual (R-04-R3).
  - `KB_WIKI_DIR`: carpeta de la wiki. Por defecto `tests/fixtures/wiki`; para la demo, `demo/wiki`.
  - `KB_LOGS_DIR`: carpeta de logs. Por defecto `logs`.
  - `KB_MESSAGES_PATH`: catálogo de textos. Por defecto `messages/es-CL.yaml`.
  - Las rutas relativas se resuelven contra `KB_ROOT`.
- `KB_API_URL` (web): destino del rewrite de `web/next.config.ts`. Por defecto `http://localhost:8000`.

## 3. Cómo levantarla
- **`uvicorn` no está en las dependencias.** @01 lo dejó para el plan de Docker, así que hoy no existe un comando del repo para servir `main:app`.
  - Opción temporal, que no toca `pyproject.toml`: `cd api && uv run --with uvicorn uvicorn main:app`. Descarga `uvicorn` solo para esa corrida.
  - La solución definitiva es agregarlo en la spec de contenedores (queda en `docs/RISKS.md`, R-uvicorn).
- **Web:** `cd web && pnpm dev`.
- **Llave:** se inyecta en el entorno del proceso, nunca leyendo `.env` desde el código (ver `2026-12-07-secretos-entorno.md`).

## 4. Cómo revisarla
- `make test`: pytest y vitest, sin red y con el LLM simulado (`tests/fakes.py`).
- `make lint`: ruff, prettier y tsc.
- Prueba manual del stream:
  ```
  curl -N -X POST localhost:8000/chat/stream -H 'content-type: application/json' \
       -d '{"question":"¿Cuánto pesa un beagle?"}'
  ```
  Cada evento llega como `event: <nombre>` + `data: <json>` + línea en blanco (`format_sse`).

## 5. Señales de buen funcionamiento
- Con respuesta: `status{retrieving}` → `status{answering}` → `token`… → `sources{pages}` → `done{coverage}`.
- Sin cobertura: `status{retrieving}` → `token` con el mensaje fijo → `sources{pages:[]}` → `done{coverage:"none"}`, y se escribe una fila en `gaps.jsonl`.
- Si llega `restart` en medio del stream, un proveedor falló después de emitir tokens y el siguiente regeneró la respuesta. Es normal en `beta_free`.
- Señales de problema:
  - **503 `chat_unavailable`:** el arranque falló. El log de arranque dice `bootstrap_failed code=<código>`, con alguno de los códigos de `BOOTSTRAP_CODES`: `missing_api_key`, `free_chain_requires_synthetic_wiki`, `chains_invalid`, etc.
  - **422 `invalid_question` o `question_too_long`:** pregunta vacía, mal formada o de más de 1000 caracteres.
  - **Evento `error`:** el texto fijo `chat_error`. La causa queda codificada en la traza (`retrieve_*`, `answer_*`, `message_unavailable`, `invalid_result`, `internal_error`, `client_disconnected`).

## 6. Estrategia de fetch
- **Select** (`fast`): el modelo ve `_index.md` y el catálogo de páginas, y elige ids. Solo se aceptan ids conocidos que cumplan `PAGE_ID_RE`, hasta `MAX_PAGES=3`.
- **Assess** (`fast`): el modelo ve esas páginas y devuelve `covered_by` y `missing`. `classify_coverage` decide `full`, `partial` o `none` en código.
- **Answer** (`smart`, stream): el prompt `prompts/answer.md` obliga a citar con `[[p:id]]`, y `validate_citations` rechaza citas a páginas no leídas.
- **Failover:** el orden de la cadena manda.
  - En `dev` (`transient`) solo se cambia de proveedor con timeout, 429 o 5xx.
  - En `beta_free` (`any`) se cambia ante cualquier error de proveedor.

## 7. Rate y tokens
- **Consumo:** 3 llamadas por pregunta respondida. En `beta_free` todas van al mismo proyecto de Gemini, así que el límite de RPM del free tier permite solo unas pocas preguntas por minuto, y un 429 de cuota afecta a toda la cadena (R-free-quota).
- **Conteo de tokens:** no se cuentan. El adaptador no lee `usageMetadata`, y la traza guarda `provider=None` (R-trace-provider).
- **Límites del servidor:** no hay rate limit por IP. Solo existe el tope de 1000 caracteres por pregunta.

## 8. Mejoras propuestas, por prioridad
1. Tests propios de `POST /chat/stream` (`test_12_chat_stream.py`, R-12-tests).
2. Proveedor, modelo y tokens en la traza: el gateway expone el `Attempt` final y el adaptador lee `usageMetadata`.
3. Timeouts por capas (primer token, pausa entre chunks, tope total) en lugar de un único `httpx.Timeout`.
4. Circuit breaker por proveedor y pacing por cuota.
5. `uvicorn` como dependencia y un target `make api-dev`.
6. Rate limit por IP, límite de body y CORS (endurecimiento de FastAPI).
7. Evaluar el bucle de herramientas del maestro frente al select + assess actual, con el set de eval.

## 9. Problemas conocidos
Ver `docs/RISKS.md`: R-12-tests, R-trace-provider, R-free-quota, R-04-R1 a R-04-R3, R-uvicorn y R-env-example.
