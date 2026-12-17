# CLAUDE.md — Asistente de Base de Conocimiento (MVP 0.0)
<!-- v1.7 · 2026-12-16 · Las líneas marcadas [MVP 0.0] cambian al pasar de etapa -->
<!-- @20 CA4 CA5 · @35 CA3 CA4 CA5 -->

## Contexto
- Monorepo `beta/`: `client/` (Next.js), `server/` (FastAPI) y Postgres, hoy en local. El destino es Docker Compose sobre un VPS de Hostinger, con `caddy` y `ollama` opcional. La wiki (`wiki/`) es una unidad aparte de la que la app se sirve.
- Objetivo: la APP responde solo con contenido de `wiki/`; si no hay cobertura, devuelve el mensaje fijo y registra el vacío en `server/logs/gaps.jsonl`.
- [MVP 0.0] Etapa MVP 0.0: se permiten cuentas, roles de la app (solo Admin y User), sesiones y Postgres (diseño en `docs/reports/2026-12-07-plan-sesiones-roles.md`; secretos en `docs/reports/2026-12-07-secretos-estrategia.md`), y el wiki studio como unidad encapsulada. Sigue sin historial de chat (planificado para después) y sin RAG. El despliegue va al final de la etapa. <!-- @36 CA1 -->
- [MVP 0.0] El wiki studio es el único proceso que puede escribir en el almacén de la wiki y nunca escribe en la app: la app descarga la wiki terminada desde un endpoint de solo lectura del studio, y la API del chat sigue en solo lectura. <!-- @36 CA1 -->
- [MVP 0.0] El wiki studio vive en `studio/`, con dependencias, tests, textos, prompts, cuentas y roles propios (`functional` y `admin`). No importa nada de `server/` ni de `client/`, ni ellos de `studio/`. Aquí se desarrolla solo con contenido ficticio y, al terminar, se entrega al repo privado de la wiki (estrategia en `docs/reports/2026-12-17-estrategia-studio-encapsulado.md`). <!-- @36 CA1 -->

## Mapa del repo
- `client/` Next.js: página de chat; lee los textos de `server/messages/es-CL.yaml`
- `server/` FastAPI y dueño de los recursos compartidos: `server/main.py` endpoint `POST /chat/stream` · `server/gateway.py` + `server/chains.yaml` · `server/navigator.py` · `server/coverage.py` · `server/gaplog.py`
- `studio/` wiki studio encapsulado: `studio/wiki_studio/roles.py` roles y capacidades · `studio/tests/` tests propios · `studio/CLAUDE.md` reglas propias <!-- @36 CA1 -->
- `server/prompts/` textos de prompt de la app (Markdown) · `server/messages/es-CL.yaml` textos que ve el usuario
- `server/logs/` trazas y vacíos (solo los escribe la API) · `server/eval/` preguntas, línea base y resultados · `server/tests/` pytest y wiki sintética (`server/tests/fixtures/wiki`)
- `wiki/` contenido, solo lectura para la API del chat: `wiki/demo/` (ficticia), `wiki/demo-source/`, `wiki/official/` (local, no versionada; ver `wiki/README.md`)
- `docs/plans/` (`specs/beta-1-0/` planes @01–@19, `specs/beta-2-0/` planes @20–@34, `specs/mvp-0.0/` planes desde @35, `METAREADME.md`, `_TEMPLATE.md`) · `docs/manuals/` manuales vivos (API, GitHub Actions) · `docs/reports/` informes fechados · `docs/RISKS.md` riesgos
- [@21] `docs/plans/`, `docs/reports/` y `docs/RISKS.md` son locales y no versionados (`.gitignore`): pueden traer detalles de la infraestructura real; nunca `git add -f`. `docs/manuals/` también es local desde el 2026-12-15; más adelante se publicarán versiones sanitizadas.

## Contratos fijos (no cambiar sin un ticket)
- Gateway: `call(tier, messages, tools=None, stream=False)`; `tier` ∈ `fast|smart`.
- Recuperación: `retrieve(question, role="tester")` → `{coverage, pages, missing}`; `coverage` ∈ `full|partial|none`.
- SSE: eventos `status`, `token`, `restart`, `sources`, `done`, `error`.
- Logs: solo metadatos (id de acceso, pregunta, rutas de páginas, coverage, proveedor, latencia). Nunca texto de la wiki.
- Identificadores y código en inglés; textos al usuario en español de Chile, siempre desde `server/messages/es-CL.yaml`.

## Trazabilidad por spec (@NN)
- Cada plan tiene un id de dos dígitos con numeración continua y cabecera `Spec: @NN`. Planes nuevos: `docs/plans/specs/mvp-0.0/NN-<slug>.md`; los @01–@19 están en `docs/plans/specs/beta-1-0/NN-<slug>.md` y los @20–@34 en `docs/plans/specs/beta-2-0/NN-<slug>.md`.
- Etiqueta `@NN CAx` en: funciones/endpoints (comentario o docstring), prompts (`<!-- @NN CAx -->`), claves de `server/messages/` (`# @NN CAx`), tests (`test_NN_caX_…`, docstring `@NN CAx`), preguntas de eval (`specs: ["NN"]`).
- Commits: prefijo `[@NN]`. `grep -rn "@NN"` debe mostrar todo lo que entrega un plan.
- Al implementar, actualizar la tabla de Trazabilidad del plan (planificado → hecho) antes del commit.
- `Estado: aprobado` solo lo pone una persona (un hook lo bloquea a Claude Code). La wiki no lleva etiquetas: el vínculo spec ↔ páginas vive en `server/eval/questions.jsonl`.
- [@21] La tabla de Trazabilidad de los planes y `grep -rn "@NN"` sobre los planes viven solo en la copia local (los planes no se versionan); en git, `grep -rn "@NN"` muestra el código y los tests.
- `@00` está reservado para el arranque del proyecto (sin plan). Los planes empiezan en `@01`.

## Comandos
- Agentes, siempre con `@NN`: `/spec-creator @NN|@new` · `/spec-reviewer @NN` · `/test-writer @NN` · `/code-reviewer @NN` · `/eval-runner @NN`
- `make test` tests (sin red, LLM simulado) · `make lint` formato y estilo
- `make eval CHAIN=dev SPEC=NN` usa modelos reales y gasta tokens: solo vía `/eval-runner @NN` o si se pide.

## Reglas para Claude Code al desarrollar
1. Tarea no trivial: el plan lo redacta `/spec-creator @new` en `docs/plans/specs/mvp-0.0/NN-<slug>.md` con `docs/plans/_TEMPLATE.md`, y lo revisa `/spec-reviewer @NN`. No escribir código hasta que una persona cambie el estado a `aprobado`.
2. Toda llamada a un modelo en el código de la app pasa por `server/gateway.py`. Nunca importar SDKs de proveedores fuera de `server/providers/`. Excepción: dentro de `studio/`, toda llamada a un modelo pasa por el gateway propio del studio, que llega en una spec posterior; hasta entonces, `studio/` no llama a ningún modelo. <!-- @36 CA2 -->
3. Los tests nunca llaman a proveedores reales ni a la red; usan dobles del gateway y wikis sintéticas en `tmp_path`.
4. La decisión responder / "sin respuesta" vive en `server/coverage.py`, no en un prompt.
5. Los prompts de la app deben obligar a responder solo con las páginas leídas y a citarlas (ver skill `citation-guard`).
6. No leer `.env` ni `server/logs/traces.jsonl`; `server/logs/gaps.jsonl` solo con la skill `wiki-authoring-beta`. No pegar logs largos en el chat: correr el comando y leer solo la falla.
7. No usar contenido real de `wiki/` en fixtures, ejemplos ni mensajes de commit.
8. Datos: no enviar páginas de `wiki/` a proveedores gratuitos cuyos términos permitan entrenar con las entradas; usar solo los proveedores marcados `no_training: true` en `chains.yaml` para contenido real.
9. Ninguna dependencia nueva sin su fila en "Dependencias" de un plan aprobado. Nunca editar `allowBuilds`, `no-build-package`, `minimumReleaseAgeExclude` ni `exclude-newer-package`: proponer el cambio.
10. Permisos: la autorización se decide solo en el servidor; la UI solo muestra u oculta.
11. Datos de usuario: ningún rol ni dato de usuario viene del cliente: el servidor los obtiene de la sesión.
12. Secretos: contraseñas y llaves de sesión nunca en git, logs ni mensajes.
13. Choques con las reglas `deny`: ante un rechazo, detenerse, no reintentar por otra vía e informar qué se rechazó y la regla probable, distinguiendo hecho de deducción. Plan B, solo para crear o editar archivos, ante un falso positivo claro y con autorización humana explícita para esa spec y ese archivo: (a) crear o editar el archivo con Write o Edit, sin ejecutarlo; (b) la sesión principal lo lee completo y busca variables de entorno, red, `.env`, `wiki/official/`, subprocess inesperado y escrituras fuera de `tmp_path`; (c) solo si está limpio, la sesión principal ejecuta ruff y pytest en comandos Bash cortos, sin código dentro; (d) `/code-reviewer @NN` antes del commit, avisando que se usó el plan B. Si el rechazo es legítimo, dudoso, del hook (`BLOQUEADO:`) o de otro tipo de comando (por ejemplo, una búsqueda), no hay plan B: informar y decide la persona. Nunca relajar las reglas. Detalle en `docs/manuals/harness-deny.md` (local). <!-- @33 CA5 -->
14. Planes nuevos: antes de crear uno, avisar (id, tema y motivo) y tener autorización humana explícita; una pregunta no es autorización. Si la persona escribe `/spec-creator` con `@new`, o con `@NN` sin archivo existente, esa es la autorización. <!-- @33 CA9 -->

## Fuera de alcance en el MVP 0.0
RAG, staging, crossover, dashboards. Si una tarea lo requiere, detenerse y avisar.
El despliegue no está fuera: es el último paso de la etapa y requiere su propia spec aprobada.
