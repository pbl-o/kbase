# Plan: @20 · Etapa Beta 2.0: cambio de etapa en CLAUDE.md y carpeta de specs beta-2-0/
<!-- Archivo: docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md (se escribe en docs/plans/specs/20-etapa-beta-2-0.md y se mueve en el commit [@20]) · Plantilla v1.3 -->
Spec: @20 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-07

<!-- En este plan, "marca de aprobación" = la cadena del estado aprobado de la cabecera (no se escribe literal porque el hook la bloquea). -->

## 0. Contexto
- Se abre la Beta 2.0 (pre-MVP). Hoy `CLAUDE.md` deja fuera de alcance cuentas, roles, sesiones y Postgres y obliga a detenerse; el diseño de sesiones Admin + User (`docs/reports/2026-12-07-plan-sesiones-roles.md` §2 y §12) y la estrategia de secretos "usar sin ver" (`docs/reports/2026-12-07-secretos-estrategia.md`) necesitan primero esta puerta meta. Decisiones de la persona del 2026-12-07 (no se reabren): etapa "Beta 2.0 / pre-MVP"; specs nuevas en `docs/plans/specs/beta-2-0/` con numeración continua (@20, @21…); @01–@19 quedan en `docs/plans/specs/`; el historial de chat sigue fuera por ahora (planificado para después); la futura "wiki como servicio" pierde el id @20 y queda como "próximo id libre"; el hook bloquea la aprobación a cualquier profundidad bajo `specs/`.
- Esta spec NO implementa sesiones, usuarios, Postgres ni secretos: solo cambia la capa meta (CLAUDE.md, hook, agentes, comandos, METAREADME, plantilla, RISKS, README de la wiki) y sus tests.
- Depende de: @18 (hook con `SPECS_DIR`, planes en `specs/`), @19 (capa meta con `server/ client/ wiki/`). Toca contratos fijos: ninguno.
- Precedente: igual que @18, el plan se escribe en una ruta que el hook ya protege (`docs/plans/specs/20-etapa-beta-2-0.md`) y se mueve a sí mismo a `docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md` en su propio commit `[@20]`.
- Históricos sin cambios: los textos de los planes @18 y @19 y todo `docs/reports/` siguen citando `@20` con su sentido anterior (servicio de wiki); no se reescriben.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador del proyecto
- **Quiero** que las reglas del repo y los agentes reconozcan la nueva etapa Beta 2.0 y su carpeta de planes
- **Para** poder planificar usuarios y sesiones sin saltarme las reglas, manteniendo que solo una persona aprueba los planes

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el hook `.claude/hooks/protect-sensitive.sh`, cuando recibe un `Edit`, un `Write` (ruta inexistente) o un `MultiEdit` que agrega la marca de aprobación (mismos payloads que `test_18_ca4_*`, con `STATE_APPROVED` armado por partes) en `tmp_path/docs/plans/specs/beta-2-0/21-x.md`, entonces termina con exit 2 y stderr empieza con `BLOQUEADO:`.
- [ ] CA2 · Dado el mismo hook, cuando el `Edit` que agrega la marca de aprobación apunta a `tmp_path/docs/plans/specs/18-x.md` (raíz) o a `tmp_path/docs/plans/specs/a/b/21-x.md` (dos niveles), entonces termina con exit 2; y cuando apunta a `tmp_path/docs/plans/_TEMPLATE.md`, `tmp_path/docs/plans/METAREADME.md` o `tmp_path/otra/beta-2-0/21-x.md`, entonces termina con exit 0.
- [ ] CA3 · Dado el código del hook, cuando se lee como texto, entonces hay exactamente una asignación `SPECS_DIR = "docs/plans/specs"`, la sección 3 usa `re.escape(SPECS_DIR) + r"/(?:[^/]+/)*[^/]+\.md$"` y ninguna otra línea con `docs/plans/` llama a `re.compile|search|match|fullmatch|findall|sub`; las secciones 1, 2 y 4 no cambian (siguen cubiertas por `test_18_ca5_hook_still_*` y `test_19_ca10_*`).
- [ ] CA4 · Dado `CLAUDE.md`, cuando se lee, entonces: la línea 1 contiene `Beta 2.0 / pre-MVP`; la sección `## Contexto` contiene `Beta 2.0 / pre-MVP`, `Postgres` y `sin historial`, y no contiene `Sin cuentas`, `sin sesiones` ni `sin Postgres`; existe la sección `## Fuera de alcance en la Beta 2.0`, que contiene `RAG`, `crossover`, `staging` y `dashboards` y no contiene (sin distinguir mayúsculas) `cuentas`, `roles`, `sesiones`, `postgres` ni `historial`; ya no existe la sección `## Fuera de alcance en la Beta`.
- [ ] CA5 · Dado `CLAUDE.md`, cuando se lee la sección `## Reglas para Claude Code al desarrollar`, entonces contiene literalmente las frases `la autorización se decide solo en el servidor`, `ningún rol ni dato de usuario viene del cliente` y `contraseñas y llaves de sesión nunca en git, logs ni mensajes`; la regla 1 cita `docs/plans/specs/beta-2-0/NN-<slug>.md`; la sección `## Trazabilidad por spec (@NN)` cita `docs/plans/specs/beta-2-0/NN-<slug>.md` y `docs/plans/specs/NN-<slug>.md` (planes @01–@19); y la línea de `## Mapa del repo` que nombra `docs/plans/` contiene `specs/beta-2-0/`, `METAREADME.md` y `_TEMPLATE.md`.
- [ ] CA6 · Dados los 5 agentes (`code-reviewer`, `eval-runner`, `spec-reviewer`, `spec-writer`, `test-writer`) y los 5 comandos (`code-reviewer`, `eval-runner`, `spec-creator`, `spec-reviewer`, `test-writer`), cuando se leen, entonces: cada agente contiene `Glob docs/plans/specs/**/NN-*.md`, no contiene `Glob docs/plans/specs/NN-*.md`, y su paso 1 acepta las dos formas de ruta `@docs/plans/specs/NN-*.md` y `@docs/plans/specs/beta-2-0/NN-*.md`; cada comando contiene `@docs/plans/specs/NN-*.md` y `@docs/plans/specs/beta-2-0/NN-*.md`.
- [ ] CA7 · Dado `.claude/agents/spec-writer.md`, cuando se lee, entonces contiene `Glob docs/plans/specs/**/[0-9]*-*.md`; contiene `docs/plans/specs/beta-2-0/NN-<slug>.md` en el paso de cabecera y en la línea `PLAN:` de la salida; su paso `@NN` dice que un id que no existe se crea en `docs/plans/specs/beta-2-0/` (contiene `se crea en docs/plans/specs/beta-2-0/`); y su paso de alcance ya no contiene `cuentas, sesiones, Postgres` (sí contiene `RAG`). Dado `.claude/agents/spec-reviewer.md`, su formato de salida contiene `PLAN: <ruta real` y su ítem 12 de la lista de control contiene `Nada fuera del alcance de la etapa vigente`.
- [ ] CA8 · Dado `docs/plans/METAREADME.md`, cuando se lee, entonces tiene una sección `## Carpetas de etapa` que contiene `specs/beta-2-0/`, `@01–@19` y la palabra `continua`; la fila del flujo con `/spec-creator` cita `docs/plans/specs/beta-2-0/NN-<slug>.md`; y la sección `## Nota histórica de rutas` sigue intacta. Dado `docs/plans/_TEMPLATE.md`, su línea 2 cita `docs/plans/specs/beta-2-0/NN-<slug>.md`.
- [ ] CA9 · Dado el repo tras el commit `[@20]`, cuando se buscan planes `20-*.md` bajo `docs/plans/specs/` (recursivo), entonces hay exactamente uno, `docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md`, su cabecera contiene `Spec: @20`, y `docs/plans/specs/` raíz no tiene ningún `20-*.md`; `docs/plans/` raíz sigue con solo `METAREADME.md`, `_TEMPLATE.md` y `specs`.
- [ ] CA10 · Dado `docs/RISKS.md`, cuando se lee, entonces la fila `R-hook-regex` sigue `cerrado` y su celda "Cómo se cierra" contiene `@20` y `beta-2-0`; las filas `R-paths` y `R-04-R2` contienen `wiki como servicio (próximo id libre)` y no contienen `@20`. Dado `wiki/README.md`, la línea del servicio HTTP de solo lectura contiene `próximo id libre` y el archivo no contiene `@20`.
- [ ] CA11 · Dados los ajustes a `server/tests/test_18_plan_paths.py` y `server/tests/test_19_repo_layout.py`, cuando se corre `make test`, entonces pytest pasa con el total anterior + los tests nuevos de @20, 0 skipped, y Vitest no cambia su total; ningún test de @18/@19 se borra (solo cambian las frases fijadas descritas en §2).

### Qué NO debe ocurrir ni revelarse
- [ ] Que un plan bajo `docs/plans/specs/` (raíz o cualquier subcarpeta, a cualquier profundidad) pueda recibir la marca de aprobación de Claude Code sin exit 2.
- [ ] Que `CLAUDE.md` permita RAG, crossover, staging, dashboards o historial de chat, o que se agregue código de la app, sesiones, tablas o dependencias en esta spec.
- [ ] Que se escriban contraseñas, llaves, valores de `.env` o rutas de secretos en el plan, CLAUDE.md, RISKS o tests (las reglas se enuncian sin ejemplos de valores).
- [ ] Que el plan @20 quede duplicado (en `specs/` y en `specs/beta-2-0/` a la vez).
- [ ] Que se reescriban los planes @18/@19 o `docs/reports/` para quitar sus menciones antiguas a `@20`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `Edit` agrega la marca de aprobación en `…/docs/plans/specs/beta-2-0/21-x.md` | exit 2, `BLOQUEADO: solo una persona puede marcar un plan como aprobado.` |
| `Edit` igual en `…/docs/plans/specs/18-x.md` | exit 2 (sin regresión de @18) |
| `Edit` igual en `…/docs/plans/specs/a/b/21-x.md` (dos niveles) | exit 2 |
| `Edit` igual en `…/docs/plans/_TEMPLATE.md` o `…/otra/beta-2-0/21-x.md` | exit 0 |
| Caso "sin cobertura" (no aplica a la app: esta spec no toca el chat ni `no_answer`) | `/spec-reviewer @21` sin plan @21 → el agente se detiene porque `Glob docs/plans/specs/**/21-*.md` no devuelve exactamente un archivo |
| `/spec-creator @new` con @01–@19 en `specs/` y @20 en `specs/beta-2-0/` | propone `@21` y escribe `docs/plans/specs/beta-2-0/21-<slug>.md` |
| `/spec-creator @22` sin plan @22 | crea `docs/plans/specs/beta-2-0/22-<slug>.md` |
| `/spec-reviewer @docs/plans/specs/beta-2-0/21-x.md` | se resuelve como `@21` igual que con `@21` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- Hook, sección 3 (única línea de regex que cambia; `SPECS_DIR` no cambia):
  ```python
  # 3. Planes: el estado aprobado solo lo pone una persona · @18 CA4 CA5 · @20 CA1 CA2 CA3
  if re.search(r"(^|/)" + re.escape(SPECS_DIR) + r"/(?:[^/]+/)*[^/]+\.md$", path) and tool in ("Edit", "MultiEdit", "Write"):
  ```
- Agentes (resolución): paso 1 acepta `@NN`, `@docs/plans/specs/NN-*.md` o `@docs/plans/specs/beta-2-0/NN-*.md`; paso 3 usa `Glob docs/plans/specs/**/NN-*.md` (el `**` incluye la raíz `specs/` y `specs/beta-2-0/`; si hay más de uno, se detienen como hoy).
- `spec-writer`: `@new` → `Glob docs/plans/specs/**/[0-9]*-*.md`, id más alto + 1 (dos dígitos); `@NN` → `Glob docs/plans/specs/**/NN-*.md`: si existe, se edita donde esté; si no existe, se crea en docs/plans/specs/beta-2-0/ con ese id. Cabecera y salida con `docs/plans/specs/beta-2-0/NN-<slug>.md` (`SPEC: @NN   PLAN: docs/plans/specs/beta-2-0/NN-<slug>.md   ESTADO: borrador`). El paso "Alcance" lista como fuera de etapa lo que diga `CLAUDE.md` (RAG, crossover, staging, dashboards…).
- `spec-reviewer`: salida `SPEC: @NN   PLAN: <ruta real devuelta por el Glob>`; ítem 12: `Nada fuera del alcance de la etapa vigente (ver CLAUDE.md).`
- Comandos (regla 1): `(o una ruta @docs/plans/specs/NN-*.md o @docs/plans/specs/beta-2-0/NN-*.md)`.
- `CLAUDE.md` (frases fijadas por tests; el resto de la redacción es libre y sin datos inventados):
  - Línea 1: `# CLAUDE.md — Asistente de Base de Conocimiento (Beta 2.0 / pre-MVP)`; comentario de versión `v1.6 · 2026-12-07`.
  - `## Contexto`: la línea `[BETA] Sin cuentas, sin sesiones…` se reemplaza por una línea `[BETA 2.0]` que nombra la etapa `Beta 2.0 / pre-MVP`, permite cuentas, roles, sesiones y Postgres (diseño en `docs/reports/2026-12-07-plan-sesiones-roles.md`, secretos en `docs/reports/2026-12-07-secretos-estrategia.md`) y dice `sin historial de chat` (planificado para después) y sin RAG.
  - `## Mapa del repo`: `docs/plans/` (`specs/NN-<slug>.md` planes @01–@19 de la Beta, `specs/beta-2-0/NN-<slug>.md` planes de la Beta 2.0, `METAREADME.md`, `_TEMPLATE.md`).
  - `## Trazabilidad por spec (@NN)`: id de dos dígitos con numeración continua; planes nuevos en `docs/plans/specs/beta-2-0/NN-<slug>.md`; @01–@19 en `docs/plans/specs/NN-<slug>.md`.
  - `## Reglas…`: regla 1 con `docs/plans/specs/beta-2-0/NN-<slug>.md`; reglas nuevas 10, 11 y 12 con las tres frases literales de CA5.
  - `## Fuera de alcance en la Beta 2.0`: `RAG, staging, crossover, dashboards. Si una tarea lo requiere, detenerse y avisar.`
  - Etiqueta `<!-- @20 CA4 CA5 -->` bajo el comentario de versión.
- `docs/plans/_TEMPLATE.md` línea 2: `<!-- Archivo: docs/plans/specs/beta-2-0/NN-<slug>.md · Plantilla v1.3 -->`.
- `docs/RISKS.md`: en `R-paths`, "decisiones de @20 (servicio HTTP y repo propio de `wiki/`)" pasa a "decisiones de la wiki como servicio (próximo id libre): servicio HTTP y repo propio de `wiki/`"; en `R-04-R2`, "@20 define la wiki como servicio." pasa a "Lo define la spec de wiki como servicio (próximo id libre)."; la frase D-a de `R-04-R2` no cambia. En `R-hook-regex` se agrega a "Cómo se cierra": "**@20:** el regex cubre subcarpetas de etapa (`specs/beta-2-0/`) a cualquier profundidad." Estado sigue `cerrado`.
- `wiki/README.md` línea 3: `(@20)` pasa a `(wiki como servicio, próximo id libre)`.
- `test_18_plan_paths.py` (ajustes, misma cobertura):
  - `test_18_ca5_specs_dir_single_constant`: la regex de forma pasa a `re\.escape\(SPECS_DIR\)\s*\+\s*r?"/\(\?:\[\^/\]\+/\)\*\[\^/\]\+\\\.md\$"`.
  - `test_18_ca7_meta_layer_uses_specs_dir`: agentes `Glob docs/plans/specs/**/NN-*.md`; writer `Glob docs/plans/specs/**/[0-9]*-*.md` y `docs/plans/specs/beta-2-0/NN-<slug>.md`; reviewer `PLAN: <ruta real`; CLAUDE.md (Trazabilidad y regla 1) con la regex `docs/plans/specs/(?:beta-2-0/)?NN-<slug>\.md`; repo map sin cambio; comandos sin cambio (`@docs/plans/specs/NN-*.md` se mantiene).
  - `test_18_ca3_metareadme_historical_note`: la fila del flujo acepta `docs/plans/specs/(?:beta-2-0/)?NN-<slug>\.md`; la nota histórica no cambia.
- `test_19_repo_layout.py`: `test_19_ca15_risks_updated` cambia la aguja `"@20"` de `R-paths` por `"wiki como servicio"`. `test_19_ca9_meta_layer_paths` y `test_19_ca14_wiki_readme_sections` no cambian.

### Archivos a crear / modificar
- `CLAUDE.md`
- `.claude/hooks/protect-sensitive.sh` (sección 3: regex y comentario)
- `.claude/agents/{code-reviewer,eval-runner,spec-reviewer,spec-writer,test-writer}.md`
- `.claude/commands/{code-reviewer,eval-runner,spec-creator,spec-reviewer,test-writer}.md`
- `docs/plans/METAREADME.md`
- `docs/plans/_TEMPLATE.md` (línea 2)
- `docs/RISKS.md`
- `wiki/README.md` (línea 3; solo documentación, sin contenido de páginas)
- `docs/plans/specs/20-etapa-beta-2-0.md` → `git mv` a `docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md` (crea la carpeta)
- `server/tests/test_20_stage_beta_2_0.py` (nuevo)
- `server/tests/test_18_plan_paths.py`, `server/tests/test_19_repo_layout.py` (ajustes)
- Sin cambios: código de la app (`server/*.py` salvo tests), `client/`, `server/prompts/`, `server/messages/es-CL.yaml`, páginas de `wiki/`, `.claude/settings.json`, planes @01–@19 (incluidos @18 y @19, históricos) y `docs/reports/` (histórico).

### Tamaño
- Una sola spec, aunque toca 20 archivos, por tres razones: (1) todo es capa meta o documentación, sin código de la app ni contratos; (2) cada archivo cambia pocas líneas con frases ya definidas aquí; (3) los tests de @18 y @19 fijan frases repartidas entre CLAUDE.md, hook, agentes, comandos, METAREADME y RISKS, así que dividirlo dejaría `make test` en rojo entre commits. Cabe en una sesión.

### Dependencias (completar o escribir "ninguna")
ninguna

### Casos borde
- Profundidad del regex: se bloquea a cualquier profundidad (`(?:[^/]+/)*`, decisión de la persona). Los agentes buscan con `Glob docs/plans/specs/**/NN-*.md`, que también encuentra planes a dos niveles; con un solo nivel, un plan así sería visible para `/test-writer` y `/code-reviewer` sin estar protegido.
- Orden dentro del commit: primero se cambia el hook y luego se hace `git mv` del plan a `beta-2-0/`, para que el plan nunca quede en una ruta sin protección.
- `_TEMPLATE.md` y `METAREADME.md` viven en `docs/plans/`, fuera de `specs/`: siguen sin protección de aprobación (no llevan estado).
- Mismo id en ambas carpetas (`specs/21-*.md` y `specs/beta-2-0/21-*.md`) → el `Glob **` devuelve dos y el agente se detiene y lista los archivos (comportamiento actual de "más de uno").
- `test_19` escanea `.claude/**/*.md`, `CLAUDE.md`, `_TEMPLATE.md` y `server/**/*.py` con `(?<![\w./-])(tests|prompts|messages|eval|logs)/` y rutas viejas de la app: los textos nuevos (reglas, agentes, `test_20`) no deben escribir esas carpetas sueltas con barra (p. ej. "logs" sin `/` en la regla de contraseñas; en `test_20` armar rutas con `Path`).
- `test_18_ca6` prohíbe `docs/plans/` seguido de dígitos, `NN` o `[0-9]`: todas las rutas nuevas van por `docs/plans/specs/…`.
- `test_20` no escribe la marca de aprobación literal (la arma por partes, como `test_18`), para no disparar el hook al crearlo.
- `test_18_ca7` toma las líneas de reglas que empiezan con `1.`: las reglas nuevas empiezan con `10.`, `11.` y `12.` (el segundo carácter es un dígito, no un punto), así que no entran en ese filtro y la regla 1 sigue siendo la única.
- `test_18_ca2` sigue esperando 01–19 en la raíz de `specs/` (no recursivo): @20 en `beta-2-0/` no lo rompe.
- `wiki/README.md` es documentación de la carpeta, no una página de la wiki: cambiar su línea 3 no altera el contenido que sirve la app.

### Fuera de alcance de este ticket
- Sesiones, usuarios, roles, Postgres, migraciones, login, CSRF, `require_role` (specs siguientes según el informe §12, ids tentativos).
- Historial de chat (planificado para después; en esta etapa sigue fuera).
- Secretos etapa 1/2 (`make api-dev`, sops + age) y cualquier cambio a `.claude/settings.json` (`deny`).
- Mover o reescribir los planes @01–@19 o `docs/reports/`.
- RAG, crossover, staging, dashboards (siguen fuera de la etapa).
- Eval: no toca navigator, coverage, answer, prompts ni gateway.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @20`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @20` (al menos uno por CA, etiquetados `@20 CAx`) — `make test` en verde (pytest: total anterior + los nuevos de @20, 0 skipped; Vitest sin cambios).
- [ ] `/eval-runner @20`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @20` sin hallazgos bloqueantes.
- [ ] Prueba manual: un `Edit` real de Claude Code que intenta poner la marca de aprobación en `docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md` queda bloqueado.
- [ ] Prueba manual: `Glob docs/plans/specs/**/19-*.md` devuelve `docs/plans/specs/19-client-server-wiki-layout.md` (raíz), y `Glob docs/plans/specs/**/20-*.md` devuelve solo el archivo de `beta-2-0/`.
- [ ] Tabla de Trazabilidad en `hecho`; commit único `[@20]` que incluye el `git mv` del plan.
- [ ] Aceptación: no aplica funcional (cambio meta); la acepta la persona dueña del repo.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `.claude/hooks/protect-sensitive.sh` | sección 3: regex `(?:[^/]+/)*` + comentario `@20 CA1 CA2 CA3` | CA1, CA2, CA3 | hecho |
| doc meta | `CLAUDE.md` | título, Contexto, Fuera de alcance (`<!-- @20 CA4 CA5 -->`) | CA4 | hecho |
| doc meta | `CLAUDE.md` | Mapa del repo, Trazabilidad, regla 1, reglas 10–12 | CA5 | hecho |
| agente | `.claude/agents/code-reviewer.md` | pasos 1 y 3 de resolución + ítem 14 (alcance de la etapa vigente) (`<!-- @20 CA6 -->`) | CA6 | hecho |
| agente | `.claude/agents/eval-runner.md` | ídem | CA6 | hecho |
| agente | `.claude/agents/test-writer.md` | ídem | CA6 | hecho |
| agente | `.claude/agents/spec-reviewer.md` | ídem + `PLAN: <ruta real` + ítem 12 (`<!-- @20 CA6 CA7 -->`) | CA6, CA7 | hecho |
| agente | `.claude/agents/spec-writer.md` | ídem + `@new`/`@NN` nuevo en `beta-2-0/` + alcance (`<!-- @20 CA6 CA7 -->`) | CA6, CA7 | hecho |
| comando | `.claude/commands/code-reviewer.md` | regla 1 con las dos formas de ruta (`<!-- @20 CA6 -->`) | CA6 | hecho |
| comando | `.claude/commands/eval-runner.md` | ídem | CA6 | hecho |
| comando | `.claude/commands/spec-creator.md` | ídem | CA6 | hecho |
| comando | `.claude/commands/spec-reviewer.md` | ídem | CA6 | hecho |
| comando | `.claude/commands/test-writer.md` | ídem | CA6 | hecho |
| doc | `docs/plans/METAREADME.md` | `## Carpetas de etapa` + fila del flujo (`<!-- @20 CA8 -->`) | CA8 | hecho |
| doc | `docs/plans/_TEMPLATE.md` | línea 2 con `docs/plans/specs/beta-2-0/NN-<slug>.md` | CA8 | hecho |
| plan | `docs/plans/specs/beta-2-0/20-etapa-beta-2-0.md` | `git mv` desde `docs/plans/specs/` | CA9 | hecho |
| doc | `docs/RISKS.md` | `R-hook-regex` (nota @20), `R-paths` y `R-04-R2` (wiki como servicio, próximo id libre) | CA10 | hecho |
| doc | `wiki/README.md` | línea 3 sin `@20` | CA10 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca1_hook_blocks_approval_in_stage_folder` (Edit, Write, MultiEdit) | CA1 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca2_hook_still_blocks_root_and_nested` | CA2 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca2_hook_allows_template_metareadme_and_others` | CA2 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca3_hook_regex_any_depth_single_constant` | CA3 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca4_claude_md_stage` | CA4 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca5_claude_md_rules_and_paths` | CA5 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca6_agents_and_commands_glob` | CA6 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca6_agents_and_commands_accept_stage_path` | CA6 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca7_spec_writer_and_reviewer` | CA7 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca8_metareadme_and_template` | CA8 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca9_plan_lives_in_stage_folder` | CA9 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca10_risks_and_wiki_readme_updated` | CA10 | hecho |
| test | `server/tests/test_20_stage_beta_2_0.py` | `test_20_ca11_previous_tests_kept_and_not_skipped` | CA11 | hecho |
| test | `server/tests/test_18_plan_paths.py` | ajuste de `test_18_ca3_…`, `test_18_ca5_specs_dir_single_constant`, `test_18_ca7_meta_layer_uses_specs_dir` | CA3, CA8, CA11 | hecho |
| test | `server/tests/test_19_repo_layout.py` | ajuste de `test_19_ca15_risks_updated` | CA10, CA11 | hecho |

## 5. Preguntas abiertas
- Ninguna. Respondidas por la persona el 2026-12-07: historial de chat fuera (en Contexto); `@20` reemplazado por "wiki como servicio (próximo id libre)" en RISKS y `wiki/README.md`, sin tocar los históricos; bloqueo a cualquier profundidad.
