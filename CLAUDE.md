# CLAUDE.md — Asistente de Base de Conocimiento (Etapa Beta)
<!-- v1.5 · 2026-12-01 · Las líneas marcadas [BETA] cambian al pasar al MVP -->

## Contexto
- [BETA] Monorepo `beta/` en Docker Compose sobre un VPS de Hostinger: `caddy`, `web/` (Next.js), `api/` (FastAPI), `ollama` opcional.
- Objetivo de la Beta: la APP responde solo con contenido de `wiki/`; si no hay cobertura, devuelve el mensaje fijo y registra el vacío en `logs/gaps.jsonl`.
- [BETA] Sin cuentas, sin sesiones, sin historial, sin Postgres, sin RAG. No agregar nada de eso.

## Mapa del repo
- `api/main.py` endpoint `POST /chat/stream` · `api/gateway.py` + `api/chains.yaml` · `api/navigator.py` · `api/coverage.py` · `api/gaplog.py`
- `prompts/` textos de prompt de la app (Markdown) · `messages/es-CL.yaml` textos que ve el usuario
- `wiki/` contenido (solo lectura para la app) · `logs/` trazas y vacíos (solo los escribe la API)
- `eval/` preguntas, línea base y resultados · `tests/` · `docs/plans/` (`specs/NN-<slug>.md` planes por ticket, `METAREADME.md`, `_TEMPLATE.md`) · `docs/reports/` informes · `docs/RISKS.md` riesgos

## Contratos fijos (no cambiar sin un ticket)
- Gateway: `call(tier, messages, tools=None, stream=False)`; `tier` ∈ `fast|smart`.
- Recuperación: `retrieve(question, role="tester")` → `{coverage, pages, missing}`; `coverage` ∈ `full|partial|none`.
- SSE: eventos `status`, `token`, `restart`, `sources`, `done`, `error`.
- Logs: solo metadatos (id de acceso, pregunta, rutas de páginas, coverage, proveedor, latencia). Nunca texto de la wiki.
- Identificadores y código en inglés; textos al usuario en español de Chile, siempre desde `messages/es-CL.yaml`.

## Trazabilidad por spec (@NN)
- Cada plan tiene un id de dos dígitos: `docs/plans/specs/NN-<slug>.md`, cabecera `Spec: @NN`.
- Etiqueta `@NN CAx` en: funciones/endpoints (comentario o docstring), prompts (`<!-- @NN CAx -->`), claves de `messages/` (`# @NN CAx`), tests (`test_NN_caX_…`, docstring `@NN CAx`), preguntas de eval (`specs: ["NN"]`).
- Commits: prefijo `[@NN]`. `grep -rn "@NN"` debe mostrar todo lo que entrega un plan.
- Al implementar, actualizar la tabla de Trazabilidad del plan (planificado → hecho) antes del commit.
- `Estado: aprobado` solo lo pone una persona (un hook lo bloquea a Claude Code). La wiki no lleva etiquetas: el vínculo spec ↔ páginas vive en `eval/questions.jsonl`.
- `@00` está reservado para el arranque del proyecto (sin plan). Los planes empiezan en `@01`.

## Comandos
- Agentes, siempre con `@NN`: `/spec-creator @NN|@new` · `/spec-reviewer @NN` · `/test-writer @NN` · `/code-reviewer @NN` · `/eval-runner @NN`
- `make test` tests (sin red, LLM simulado) · `make lint` formato y estilo
- `make eval CHAIN=dev SPEC=NN` usa modelos reales y gasta tokens: solo vía `/eval-runner @NN` o si se pide.

## Reglas para Claude Code al desarrollar
1. Tarea no trivial: el plan lo redacta `/spec-creator @new` en `docs/plans/specs/NN-<slug>.md` con `docs/plans/_TEMPLATE.md`, y lo revisa `/spec-reviewer @NN`. No escribir código hasta que una persona cambie el estado a `aprobado`.
2. Toda llamada a un modelo en el código de la app pasa por `api/gateway.py`. Nunca importar SDKs de proveedores fuera de `api/providers/`.
3. Los tests nunca llaman a proveedores reales ni a la red; usan dobles del gateway y wikis sintéticas en `tmp_path`.
4. La decisión responder / "sin respuesta" vive en `api/coverage.py`, no en un prompt.
5. Los prompts de la app deben obligar a responder solo con las páginas leídas y a citarlas (ver skill `citation-guard`).
6. No leer `.env` ni `logs/traces.jsonl`; `logs/gaps.jsonl` solo con la skill `wiki-authoring-beta`. No pegar logs largos en el chat: correr el comando y leer solo la falla.
7. No usar contenido real de `wiki/` en fixtures, ejemplos ni mensajes de commit.
8. Datos: no enviar páginas de `wiki/` a proveedores gratuitos cuyos términos permitan entrenar con las entradas; usar solo los proveedores marcados `no_training: true` en `chains.yaml` para contenido real.
9. Ninguna dependencia nueva sin su fila en "Dependencias" de un plan aprobado. Nunca editar `allowBuilds`, `no-build-package`, `minimumReleaseAgeExclude` ni `exclude-newer-package`: proponer el cambio.

## Fuera de alcance en la Beta
Cuentas, roles, sesiones, Postgres, RAG, staging, crossover, dashboards. Si una tarea lo requiere, detenerse y avisar.
