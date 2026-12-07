# Plan: @18 · Planes en docs/plans/specs/ y hook de aprobación con SPECS_DIR
<!-- Archivo: docs/plans/18-repo-layout-client-server-wiki.md · ruta final: docs/plans/specs/18-repo-layout-client-server-wiki.md (se mueve en el commit [@18]; el slug se conserva para no duplicar el id) · Plantilla v1.3 -->
Spec: @18 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-07

## 0. Contexto
- Primera mitad de la reestructura del repo (decisión D-c de la persona, 2026-12-07): @18 mueve los planes a `docs/plans/specs/` y ajusta la protección "solo una persona aprueba"; @19 hace el movimiento `client/` + `server/` + `wiki/`; @20 el servicio HTTP de la wiki. Cada spec con su commit y `make test` en verde.
- Riesgos que toca (`docs/RISKS.md`): R-hook-regex (lo cierra), R-hook-edit, R-paths (solo la parte `docs/plans/NN-`).
- Depende de: @01–@17 (planes existentes) · Toca contratos fijos: **ninguno**. No cambia código de la app ni las rutas de `api/`, `web/`, `tests/`, `prompts/`, `messages/`, `eval/`, `logs/`, `demo/`.
- Tamaño: chico/mediano (movimientos de archivos + 1 hook + textos de la capa meta + comentarios).

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** que los planes vivan en su propia carpeta `docs/plans/specs/` y que la regla "solo una persona aprueba un plan" siga funcionando ahí
- **Para** ordenar `docs/` sin perder la protección de la aprobación humana.

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el repo tras @18, cuando se corre `make lint` y `make test` desde la raíz, entonces ambos terminan con código 0; pytest informa al menos 589 pasados más los nuevos de @18 y Vitest al menos 92 pasados; y el número de skipped de cada uno es ≤ al medido en `main` antes de implementar (se mide con `make test` antes del primer cambio y se anota en la fila CA1 de Trazabilidad; hoy la revisión reporta 1 skipped preexistente en pytest). Ningún test nuevo de @18 queda skipped.
- [ ] CA2 · Dado `docs/plans/`, cuando se lista, entonces en su raíz solo quedan `METAREADME.md`, `_TEMPLATE.md` y la carpeta `specs/`; no queda ningún `docs/plans/[0-9][0-9]-*.md`; `specs/` tiene exactamente un archivo `NN-*.md` por cada plan que existía en `docs/plans/` al momento del commit (hoy `01`–`19`, incluido `19-client-server-wiki-layout.md`); y ya no existe `docs/META-README.md`.
- [ ] CA3 · Dado `docs/plans/METAREADME.md`, cuando se lee, entonces tiene una sección `## Nota histórica de rutas` con las filas viejo → nuevo `docs/plans/NN-<slug>.md` → `docs/plans/specs/NN-<slug>.md` y `docs/META-README.md` → `docs/plans/METAREADME.md`; y la tabla del flujo de trabajo nombra `docs/plans/specs/NN-<slug>.md` como salida de `/spec-creator`. Las líneas antiguas sobre la conversión S0–S8 quedan como historia (no se reescriben).
- [ ] CA4 · Dado `.claude/hooks/protect-sensitive.sh`, cuando un test lo ejecuta con `bash` y por stdin un JSON simulado de `Edit` con `file_path = tmp_path/docs/plans/specs/18-x.md`, `old_string` = `Estado: borrador` y `new_string` con el estado en el valor `aprobado`, entonces el proceso termina con exit 2 y stderr empieza con `BLOQUEADO:`. Lo mismo con `Write` (misma ruta, inexistente, contenido con ese estado) y `MultiEdit` (misma ruta, una de las `edits` lo trae). El mismo `Edit` con `file_path = tmp_path/docs/plans/_TEMPLATE.md`, `tmp_path/docs/plans/METAREADME.md` o `tmp_path/otra/18-x.md` termina con exit 0.
- [ ] CA5 · Dado el hook, cuando se lee su código, entonces hay exactamente una asignación `SPECS_DIR = "docs/plans/specs"`, la regla de la sección 3 arma su regex con `re.escape(SPECS_DIR)` + `/[^/]+\.md$`, y no queda ningún otro literal `docs/plans/` dentro de una expresión regular. Y las demás reglas siguen bloqueando, comprobado por comportamiento: `Read` con `file_path = tmp_path/.env` → exit 2; `Write` con `file_path = tmp_path/logs/gaps.jsonl` → exit 2; `Bash` con `command = git commit -m "sin prefijo"` → exit 2.
- [ ] CA6 · Dado `tests/test_18_plan_paths.py`, cuando recorre la lista `SCANNED` de §2, entonces ninguna línea coincide con `docs/plans/(\d{2}|NN|\[0-9\])` ni con `docs/META-README`; el único archivo exento es el propio `test_18_plan_paths.py`.
- [ ] CA7 · Dado `CLAUDE.md`, `.claude/agents/*.md` y `.claude/commands/*.md`, cuando se leen, entonces: los cinco agentes resuelven el plan con `Glob docs/plans/specs/NN-*.md`; los comandos aceptan `@docs/plans/specs/NN-*.md`; `spec-writer` calcula `@new` con `Glob docs/plans/specs/[0-9]*-*.md` y crea `docs/plans/specs/NN-<slug>.md`; `spec-reviewer` devuelve `PLAN: docs/plans/specs/NN-<slug>.md`; `CLAUDE.md` nombra `docs/plans/specs/NN-<slug>.md` en "Trazabilidad por spec" y en la regla 1, y `docs/plans/` (con `specs/`, `METAREADME.md`, `_TEMPLATE.md`) en el mapa del repo.
- [ ] CA8 · Dado `docs/RISKS.md` en el commit `[@18]`, cuando se lee, entonces R-hook-regex y R-hook-edit están `cerrado` (CA9 garantiza que el hook ya está aplicado antes del commit), y R-paths anota que la parte `docs/plans/NN-` se cerró en @18.
- [ ] CA9 · Respaldo del hook. Dado que el permiso rechaza editar `.claude/hooks/protect-sensitive.sh`, cuando ocurre, entonces Claude Code deja `docs/reports/2026-12-07-hook-proposal/protect-sensitive.sh.proposed` y `docs/reports/2026-12-07-hook-proposal/README.md` (diff exacto, motivo R-hook-regex, pasos manuales), y el commit `[@18]` no se hace hasta que una persona aplique el cambio y CA4 y CA5 pasen. *(Verificación manual.)*
- [ ] CA10 · Dado el commit de esta spec, cuando se revisa `git log -1 --format=%s` y `git show -M --name-status HEAD`, entonces hay un único commit con prefijo `[@18]`, los planes @01–@17 aparecen como `R100` (contenido sin cambios) y `docs/META-README.md` → `docs/plans/METAREADME.md` aparece como renombre (`R…`). *(Verificación manual.)*

### Qué NO debe ocurrir ni revelarse
- [ ] Ningún commit deja planes en `docs/plans/specs/` sin la protección del hook, ni planes en `docs/plans/` sin mover.
- [ ] No cambia el contenido de los planes @01–@17 (cabeceras y Trazabilidad incluidas); solo se agrega la nota histórica en `METAREADME.md`.
- [ ] No se mueven `api/`, `web/`, `tests/`, `prompts/`, `messages/`, `eval/`, `logs/` ni `demo/` (es @19).
- [ ] Claude Code nunca escribe el estado `aprobado` en ningún plan.
- [ ] No se agregan dependencias, no se corre `make eval`, no se llama a proveedores.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `/spec-reviewer @18` tras el commit | el agente encuentra `docs/plans/specs/18-repo-layout-client-server-wiki.md` |
| `/spec-creator @new` tras el commit | crea `docs/plans/specs/20-<slug>.md` (siguiente id tras 19) |
| Sin cobertura: `/code-reviewer @99` (no existe el plan) | `Glob docs/plans/specs/99-*.md` vacío → el agente se detiene igual que antes de @18 |
| `Edit` de Claude Code que pone el estado `aprobado` en `tmp_path/docs/plans/specs/18-x.md` | exit 2, `BLOQUEADO: solo una persona puede marcar un plan como aprobado.` |
| Caso borde: `Edit` sobre `docs/plans/_TEMPLATE.md` | exit 0; la plantilla no contiene el estado de un plan real (`Estado: borrador \| aprobado \| hecho` no coincide con el patrón) |
| Caso borde: `Edit` sobre `docs/plans/METAREADME.md` | exit 0; es documentación del flujo, no un plan (hoy cita el estado como ejemplo en su tabla) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- Sin firmas de la app. Único cambio de lógica, sección 3 del hook:
  ```python
  # 3. Planes: el estado "aprobado" solo lo pone una persona · @18 CA4 CA5
  SPECS_DIR = "docs/plans/specs"
  APPROVED = re.compile(r"Estado:\s*aprobado", re.I)
  if re.search(r"(^|/)" + re.escape(SPECS_DIR) + r"/[^/]+\.md$", path) and tool in ("Edit", "MultiEdit", "Write"):
      ...  # cuerpo sin cambios
  ```
- Test del hook: `subprocess.run(["bash", str(ROOT / ".claude/hooks/protect-sensitive.sh")], input=json.dumps(payload), text=True, capture_output=True)`, con `payload = {"tool_name": ..., "tool_input": {...}}`. Todas las rutas de archivo del payload cuelgan de `tmp_path` (`tmp_path/docs/plans/specs/18-x.md`, `tmp_path/docs/plans/_TEMPLATE.md`, `tmp_path/docs/plans/METAREADME.md`, `tmp_path/otra/18-x.md`, `tmp_path/.env`, `tmp_path/logs/gaps.jsonl`). Sin red; el payload `Bash` no ejecuta el comando (el hook solo lo analiza).

### Archivos a crear / modificar
- Mover (`git mv`): `docs/plans/[0-9][0-9]-*.md` → `docs/plans/specs/` (todos los que existan al commit, incluido @19); `docs/META-README.md` → `docs/plans/METAREADME.md`.
- Modificar: `docs/plans/METAREADME.md` (nota histórica + tabla del flujo), `docs/plans/_TEMPLATE.md` (comentario de cabecera `docs/plans/specs/NN-<slug>.md`), `.claude/hooks/protect-sensitive.sh`, `.claude/agents/{code-reviewer,eval-runner,spec-reviewer,spec-writer,test-writer}.md`, `.claude/commands/{code-reviewer,eval-runner,spec-creator,spec-reviewer,test-writer}.md`, `CLAUDE.md`, `docs/RISKS.md`.
- Comentarios/docstrings que citan planes (sin cambio de lógica): `tests/test_15_bootstrap.py`, `tests/test_16_demo_wiki.py`, `tests/test_17_chat_screen.py`, `web/__tests__/test_15_next_config.test.ts`, `web/lib/__tests__/test_13_chat.test.ts`, `web/lib/__tests__/test_17_chat_screen.test.ts`, `web/lib/chatSession.ts`, `web/lib/uiTexts.ts`.
- Crear: `tests/test_18_plan_paths.py`; solo si se usa el respaldo: `docs/reports/2026-12-07-hook-proposal/{protect-sensitive.sh.proposed,README.md}`.
- Skills: `.claude/skills/*/SKILL.md` no nombran `docs/plans/` (revisado con grep); no se tocan.

### Alcance del grep (CA6)
`SCANNED` = `api/**/*.py`, `tests/**/*.py`, `web/app/**`, `web/lib/**`, `web/__tests__/**` (sin `node_modules/`, `.next/`), `Makefile`, `.github/workflows/*.yml`, `.claude/**/*.{md,sh,json}`, `CLAUDE.md`, `docs/plans/_TEMPLATE.md`. Fuera: `docs/plans/specs/`, `docs/plans/METAREADME.md` (nota histórica), `docs/reports/`, `docs/RISKS.md`.

### Dependencias
ninguna

### Casos borde
- El test-writer escribe `tests/test_18_plan_paths.py` antes del movimiento; sus tests fallan hasta el commit.
- Mientras @18 no está aplicado, este plan y el de @19 viven en `docs/plans/` y los protege el regex viejo; en el commit pasan a `specs/` junto con el regex nuevo (ninguno queda sin protección).
- `Write` sobre un plan que ya tiene el estado `aprobado` (por ejemplo, una persona corrige una tilde) → no se bloquea, igual que hoy (el hook compara nuevo vs. viejo).
- Plantilla y `METAREADME.md` quedan fuera del regex a propósito: no son planes.
- `.githooks` exige `[@NN]` de dos dígitos: el commit es `[@18] …`.

### Fuera de alcance de este ticket
- Movimiento `client/` + `server/` + `wiki/`, rutas por defecto y configuración de build: @19.
- Servicio HTTP de la wiki: @20.
- Limpieza de rutas en los textos de @01–@17 y en `docs/reports/`: R-paths.

## 3. Verificación
- [ ] Antes del primer cambio: `make test` en `main` y anotar los skipped de pytest y Vitest (base de CA1).
- [ ] Plan revisado con `/spec-reviewer @18`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @18` (al menos uno por CA con test, etiquetados `@18 CAx`) — `make test` en verde con los conteos de CA1.
- [ ] `/eval-runner @18`: no aplica (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] CA9 y CA10 revisados a mano (`git show -M --name-status HEAD`).
- [ ] `/code-reviewer @18` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; `docs/RISKS.md` actualizado; commit único `[@18]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| meta | `.claude/hooks/protect-sensitive.sh` | `SPECS_DIR`, sección 3 (`# @18 CA4 CA5`) | CA4 CA5 | hecho |
| meta | `.claude/agents/*.md` (5) | rutas `docs/plans/specs/NN-*.md` | CA6 CA7 | hecho |
| meta | `.claude/commands/*.md` (5) | rutas `@docs/plans/specs/NN-*.md` | CA6 CA7 | hecho |
| meta | `CLAUDE.md` | mapa del repo, "Trazabilidad por spec", regla 1 | CA6 CA7 | hecho |
| doc | `docs/plans/specs/` | planes movidos (01–19) | CA2 CA10 | hecho |
| doc | `docs/plans/METAREADME.md` | `## Nota histórica de rutas`, tabla del flujo | CA2 CA3 | hecho |
| doc | `docs/plans/_TEMPLATE.md` | comentario de cabecera | CA6 | hecho |
| doc | `docs/RISKS.md` | R-hook-regex, R-hook-edit, R-paths | CA8 | hecho |
| doc | `docs/reports/2026-12-07-hook-proposal/` | `.proposed` + `README.md` (solo con respaldo) | CA9 | no aplica (el hook se editó sin rechazo) |
| código | `web/lib/uiTexts.ts`, `web/lib/chatSession.ts` | comentario de cabecera | CA6 | hecho |
| test | `tests/test_15_bootstrap.py`, `tests/test_16_demo_wiki.py`, `tests/test_17_chat_screen.py` (ajuste) | docstring con ruta del plan | CA6 | hecho |
| test | `web/__tests__/test_15_next_config.test.ts`, `web/lib/__tests__/test_13_chat.test.ts`, `web/lib/__tests__/test_17_chat_screen.test.ts` (ajuste) | comentario con ruta del plan | CA6 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca2_plans_folder_layout` | CA2 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca3_metareadme_historical_note` | CA3 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca4_hook_blocks_approval_edit`, `test_18_ca4_hook_blocks_approval_write`, `test_18_ca4_hook_blocks_approval_multiedit`, `test_18_ca4_hook_allows_template_metareadme_and_others` | CA4 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca5_specs_dir_single_constant`, `test_18_ca5_hook_still_blocks_env_read`, `test_18_ca5_hook_still_blocks_gaps_write`, `test_18_ca5_hook_still_blocks_commit_without_prefix` | CA5 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca6_no_old_plan_paths` | CA6 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca7_meta_layer_uses_specs_dir` | CA7 | hecho |
| test | `tests/test_18_plan_paths.py` | `test_18_ca8_risks_updated` | CA8 | hecho |
| verificación | comando | `make lint`, `make test` (base: pytest 589 + 1 skipped, Vitest 92 + 0 skipped → tras @18: pytest 603 + 0 skipped, Vitest 92 + 0 skipped) | CA1 | hecho |
| verificación | manual | respaldo del hook aplicado antes del commit | CA9 | no aplica |
| verificación | manual | `git log -1`, `git show -M --name-status HEAD` | CA10 | hecho (17 × R100, METAREADME R074) |

## 5. Preguntas abiertas
- Ninguna (decisiones D-c y de las dos revisiones incorporadas, 2026-12-07).
