# Plan: @19 · Reestructura del repo en client/ + server/ + wiki/
<!-- Archivo: docs/plans/19-client-server-wiki-layout.md · ruta final: docs/plans/specs/19-client-server-wiki-layout.md (lo mueve el commit [@18], que lleva todos los planes a specs/) · Plantilla v1.3 -->
Spec: @19 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-07

## 0. Contexto
- Segunda mitad de la reestructura (decisión D-c de la persona, 2026-12-07). Prepara la separación de la wiki; el servicio HTTP de la wiki es @20.
- Riesgos que toca (`docs/RISKS.md`): R-paths, R-logs-mv, R-04-R2 (sigue abierto, D-a). Contexto: `docs/reports/2026-12-07-beta-estado.md`, `docs/reports/2026-12-07-api-manual.md`.
- Depende de: **@18** (planes en `docs/plans/specs/`, hook con `SPECS_DIR`). Toca archivos de @01–@17 solo en rutas, sin cambiar comportamiento. · Toca contratos fijos: **ninguno** (gateway, `retrieve`, SSE, logs y nombres/semántica de `KB_*` sin cambios; solo cambian rutas por defecto, que no son contrato).
- Tamaño: grande pero mecánico; no se divide (los `git mv` y las rutas de app, tests y CI deben ir juntos para que `make test` siga en verde).

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** que el repo quede en tres partes: la pantalla (`client/`), el servidor (`server/`) y la wiki (`wiki/`)
- **Para** poder sacar la wiki a su propio repositorio más adelante sin romper la app ni los tests.

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el repo tras @19, cuando se corre `make lint` y `make test` desde la raíz, entonces ambos terminan con código 0; pytest informa al menos tantos pasados como tras @18 más los de @19 y Vitest al menos 92; ningún test existente se elimina ni se marca skip; y el número de skipped de cada uno es ≤ al medido tras @18 (anotado en la fila CA1 de Trazabilidad).
- [ ] CA2 · Dado el repo nuevo, cuando `server/tests/test_19_repo_layout.py` recorre la lista `SCANNED` de §2, entonces ninguna línea coincide con `(?<![\w./-])api/`, `(?<![\w./-])web/` ni `demo/wiki`; el único archivo exento es el propio `test_19_repo_layout.py`.
- [ ] CA3 · Dado `server/config.py`, cuando se llama `load_settings({})`, entonces `repo_root` es la raíz del repo (`Path(__file__).resolve().parents[1]`) y los valores por defecto son `chains_path=<root>/server/chains.yaml`, `prompts_dir=<root>/server/prompts`, `messages_path=<root>/server/messages/es-CL.yaml`, `logs_dir=<root>/server/logs`, `wiki_dir=<root>/server/tests/fixtures/wiki` (D-a: misma wiki que hoy, solo cambia la ruta); `KB_ROOT`, `KB_WIKI_DIR`, `KB_LOGS_DIR`, `KB_MESSAGES_PATH` resuelven igual que en @04; y `eval_harness` usa `<root>/server/eval`.
- [ ] CA4 · Dada una raíz sintética en `tmp_path` con el layout nuevo (`server/chains.yaml`, `server/messages/es-CL.yaml` y `server/prompts/` copiados del repo; `server/tests/fixtures/wiki/` copiada; y `wiki/demo/` y `wiki/official/` creadas por el test con páginas sintéticas mínimas: `_index.md` + una página con frontmatter válido, sin contenido real), cuando `build_components` arranca con `KB_CHAIN=beta_free` (proveedor doble vía `provider_factories`, clave falsa), entonces: sin `KB_WIKI_DIR` arranca (fixture); con `KB_WIKI_DIR=wiki/demo` arranca; con `KB_WIKI_DIR=wiki/official` (relativo o absoluto) lanza `BootstrapError` con código `free_chain_requires_synthetic_wiki`. Además `SYNTHETIC_WIKI_DIRS == ("server/tests/fixtures/wiki", "wiki/demo")`.
- [ ] CA5 · Dado el repo nuevo, cuando se inspecciona, entonces existen `wiki/demo/`, `wiki/demo-source/`, `wiki/official/.gitkeep` y `wiki/README.md`; `wiki` no es un symlink; no existe `demo/` en la raíz; y `wiki/demo/` tiene las mismas páginas que tenía `demo/wiki/` (31 ids + `_index.md`, verificable con @16 CA5).
- [ ] CA6 · Dado `.gitignore`, cuando se lee, entonces **ya no** contiene ninguna de estas líneas: `logs/*`, `!logs/.gitkeep`, `eval/results/*`, `!eval/results/.gitkeep`, `api/.venv/`, `web/.next/`, `web/next-env.d.ts`, `/wiki`; y **sí** contiene, como líneas exactas: `server/.venv/`, `client/.next/`, `server/logs/*`, `!server/logs/.gitkeep`, `server/eval/results/*`, `!server/eval/results/.gitkeep`, `client/next-env.d.ts`, `wiki/official/*`, `!wiki/official/.gitkeep`. El resto de líneas no cambia. Verificación manual: `git ls-files wiki/official` devuelve solo `wiki/official/.gitkeep` (D-b).
- [ ] CA7 · Dado el `Makefile`, `.github/workflows/ci.yml` y `pnpm-workspace.yaml`, cuando se leen, entonces contienen las recetas y líneas de §2 "Configuración"; las claves `minimumReleaseAge`, `minimumReleaseAgeExclude`, `blockExoticSubdeps`, `trustPolicy`, `strictDepBuilds`, `allowBuilds`, `saveExact`, `engineStrict` de `pnpm-workspace.yaml` quedan idénticas; y `server/pyproject.toml` es idéntico a `api/pyproject.toml` (incluidos `exclude-newer-package`, `no-build-package` y `pythonpath = ["."]`).
- [ ] CA8 · Dado `client/app/page.tsx`, cuando arma la ruta de textos, entonces usa `path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml")`; y el test Vitest de @17 que lee el YAML real usa `new URL("../../../server/messages/es-CL.yaml", import.meta.url)` y sigue pasando.
- [ ] CA9 · Dado `CLAUDE.md`, `.claude/agents/*.md`, `.claude/commands/*.md`, `.claude/skills/*/SKILL.md` y `.claude/hooks/auto-format.sh`, cuando se buscan los patrones de CA2 más `(?<![\w./-])(tests|prompts|messages|eval|logs)/`, entonces no hay coincidencias; los agentes buscan etiquetas con `Grep "@NN"` en `server/ client/`; `test-writer` escribe solo en `server/tests/` y `client/**/__tests__/`; `CLAUDE.md` muestra el mapa `client/`, `server/`, `wiki/` y nombra `server/gateway.py`, `server/providers/`, `server/coverage.py`, `server/logs/…`; `auto-format.sh` usa `$ROOT/client/node_modules/.bin/prettier` para archivos bajo `client/`.
- [ ] CA10 · Dado el hook `protect-sensitive.sh` **sin cambios**, cuando un `Write` apunta a `tmp_path/server/logs/gaps.jsonl` o `tmp_path/server/logs/traces.jsonl`, entonces termina con exit 2 (la regla de logs sigue protegiendo en la ruta nueva).
- [ ] CA11 · Dado `server/` con `pythonpath = ["."]` **sin cambios**, cuando `importlib.import_module("messages")` corre desde los tests, entonces devuelve el módulo `server/messages.py` (`__file__` termina en `messages.py`) y no la carpeta `server/messages/`.
- [ ] CA12 · Dado `pnpm-lock.yaml`, cuando se reescribe a mano la clave del importer `web:` → `client:` (sin red), entonces `pnpm install --frozen-lockfile --offline` termina con código 0 y `git diff pnpm-lock.yaml` solo muestra ese cambio de clave (ninguna versión ni integridad nueva). Si el comando falla, se detiene la implementación y se avisa a la persona (no se regenera el lockfile con red).
- [ ] CA13 · Dado `.claude/settings.json` (D-d), cuando se prepara el commit, entonces existe `docs/reports/2026-12-07-settings-proposal.md` con la línea exacta vieja (`"Read(./logs/traces.jsonl)",`), la nueva (`"Read(./server/logs/traces.jsonl)",`), el motivo y los pasos manuales; y el commit `[@19]` queda bloqueado hasta que una persona lo aplique: `test_19_ca13_settings_deny_points_to_server_logs` verifica que `settings.json` contiene `Read(./server/logs/traces.jsonl)` y no contiene `Read(./logs/traces.jsonl)`.
- [ ] CA14 · Dado `wiki/README.md`, cuando se lee, entonces tiene las secciones `## Estructura` (describe `demo/`, `demo-source/`, `official/`; esta última local, no versionada y copiada a mano), `## Páginas` (remite a los campos de frontmatter que exige `server/wiki_tools.py`, @06, sin repetir contenido de páginas), `## _index.md` y `## Wiki sintética` (sintética = carpeta listada en `SYNTHETIC_WIKI_DIRS`, por ruta, sin campo de frontmatter, P2; `wiki/official/` nunca lo es).
- [ ] CA15 · Dado `docs/RISKS.md` tras el commit, cuando se lee, entonces R-logs-mv está `cerrado`; R-paths `mitigado en @19` con la lista de §2 "Pendientes para R-paths"; y R-04-R2 sigue `abierto` con la nota "valor por defecto se mantiene en la fixture (D-a); la demo se elige con `KB_WIKI_DIR=wiki/demo`".
- [ ] CA16 · Dado el commit de esta spec, cuando se revisa `git log -1 --format=%s` y `git show -M --name-status HEAD`, entonces hay un único commit con prefijo `[@19]`, los archivos movidos aparecen como renombres (`R…`), el único archivo bajo `wiki/official/` en el commit es `.gitkeep`, y `git log --follow server/config.py` muestra commits anteriores a @19. *(Verificación manual.)*

### Qué NO debe ocurrir ni revelarse
- [ ] Ningún archivo de `wiki/official/` salvo `.gitkeep` entra en git; ningún test, fixture, ejemplo ni mensaje de commit lee o usa su contenido (los tests usan raíces sintéticas en `tmp_path`).
- [ ] Con `beta_free` no se leen páginas de `wiki/official/` (el chequeo de wiki sintética falla antes).
- [ ] No cambia el comportamiento de la app: wiki por defecto = fixture (D-a); claves de mensajes, prompts y cadenas sin cambios.
- [ ] No cambian los nombres ni la semántica de `KB_*`, los contratos fijos ni los eventos SSE.
- [ ] No se agregan dependencias ni se tocan `allowBuilds`, `no-build-package`, `minimumReleaseAgeExclude`, `exclude-newer-package`.
- [ ] No se nombran `logs/gaps.jsonl` ni `logs/traces.jsonl` en comandos `mv`/`rm` (se mueve la carpeta entera, R-logs-mv).
- [ ] Claude Code no edita `.claude/settings.json` (lo aplica una persona, D-d).
- [ ] No se corre `make eval` ni se llama a proveedores reales.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make test` desde la raíz | pytest y Vitest en verde con los conteos de CA1 |
| `KB_CHAIN=beta_free`, sin `KB_WIKI_DIR` | arranca con `server/tests/fixtures/wiki` (igual que antes de @19) |
| `KB_CHAIN=beta_free`, `KB_WIKI_DIR=wiki/demo` | arranca con la wiki demo |
| `KB_CHAIN=beta_free`, `KB_WIKI_DIR=wiki/official` | `BootstrapError("free_chain_requires_synthetic_wiki")` |
| Pregunta sin cobertura | igual que antes: mensaje fijo de "sin respuesta" de `server/messages/es-CL.yaml` (hoy `no_answer_placeholder`, R-04-R1) y vacío en `server/logs/gaps.jsonl`; lo cubren los tests de @10/@16 que siguen pasando |
| Caso borde: `wiki/demo` convertido en symlink | rechazado por la regla D1b de @16 |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- Sin firmas nuevas ni modificadas. Cambian solo constantes y valores por defecto:
  - `server/config.py` · `load_settings`: `default_wiki = root / "server" / "tests" / "fixtures" / "wiki"`; `logs_dir` → `root / "server" / "logs"`; `messages_path` → `root / "server" / "messages" / "es-CL.yaml"`; `prompts_dir=root / "server" / "prompts"`; `chains_path=root / "server" / "chains.yaml"`. `_DEFAULT_ROOT = Path(__file__).resolve().parents[1]` no cambia. `Settings` no gana campos.
  - `server/eval_harness.py`: `eval_dir = settings.repo_root / "server" / "eval"`.
  - `server/bootstrap.py`: `SYNTHETIC_WIKI_DIRS: tuple[str, ...] = ("server/tests/fixtures/wiki", "wiki/demo")`.

### Movimientos (todos con `git mv`, salvo lo marcado)
| Origen | Destino | Nota |
| --- | --- | --- |
| `web/` | `client/` | incluye `app/`, `lib/`, `__tests__/`, `package.json`, `tsconfig.json`, `next.config.ts`, `.prettierignore` |
| `api/*` (archivos y `providers/`) | `server/` (aplanado) | `server/config.py`, `server/pyproject.toml` (sin cambios), `server/uv.lock`, `server/chains.yaml`… |
| `prompts/`, `messages/`, `eval/`, `tests/` | `server/prompts/`, `server/messages/`, `server/eval/`, `server/tests/` | `tests/` incluye `fakes.py`, `fixtures/wiki`, `test_18_plan_paths.py` |
| `logs/` | `server/logs/` | mover la carpeta, sin nombrar archivos (R-logs-mv) |
| `demo/wiki/` | `wiki/demo/` | |
| `demo/source/` | `wiki/demo-source/` | |
| — | `wiki/official/.gitkeep`, `wiki/README.md` | nuevos, en el commit |
| symlink `wiki` | eliminado | no está en git (`/wiki` ignorado); se borra antes de crear la carpeta |
| `../kb-repo/wiki/*` | `wiki/official/` | **paso manual de la persona, fuera del commit** (D-b): copia local con `_index.md` en la raíz de `official/`; `public/` y `raw/` no se copian; queda ignorado por `.gitignore`; ningún test lee su contenido |

Untracked que se mueven con el directorio: `api/.venv` (recrear con `cd server && uv sync --locked`, sin dependencias nuevas), `web/.next` y `web/node_modules` (re-enlazar con `pnpm install --frozen-lockfile --offline`), contenido de `logs/` y `eval/results/`.

### Configuración
- `Makefile`:
  ```make
  test: # @01 CA4 @13 CA14 @19 CA7
  	@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; then cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; else echo "sin tests todavía"; fi
  	cd client && pnpm exec vitest run
  lint: # @01 CA5 @02 CA6 @19 CA7
  	cd server && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .
  	cd client && pnpm run format:check && pnpm run typecheck
  eval: # @07 CA15 @19 CA7
  	@test -n "$(CHAIN)" -a -n "$(SPEC)" || (echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)
  	cd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)
  ```
- `.github/workflows/ci.yml`: `working-directory: api` → `working-directory: server`. Nombres de pasos (`api deps`, `web deps`) sin cambio (P4).
- `pnpm-workspace.yaml`: solo `packages:` → `- client`.
- `pnpm-lock.yaml`: importer `web` → `client`, a mano (CA12).
- `.gitignore`: líneas de CA6.
- `client/next.config.ts`: sin cambios funcionales. `client/package.json` mantiene `"name": "web"`; `server/pyproject.toml` sin cambios (`name = "kb-beta-api"`, `pythonpath = ["."]`) (P4, CA7, CA11).

### Archivos a crear / modificar
- Código: `server/config.py`, `server/eval_harness.py`, `server/bootstrap.py`, `server/gateway.py` (docstring), `client/app/page.tsx`, `client/lib/uiTexts.ts` y `client/lib/chatSession.ts` (comentarios `web/…`).
- Sin cambios de contenido (solo se mueven; se verifican): `server/pyproject.toml` (CA7, CA11), `.claude/hooks/protect-sensitive.sh` (CA10).
- Configuración: `Makefile`, `.github/workflows/ci.yml`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `.gitignore`; `.claude/settings.json` lo cambia una persona (CA13).
- Capa meta: `CLAUDE.md`; `.claude/agents/{code-reviewer,eval-runner,spec-reviewer,spec-writer,test-writer}.md`; `.claude/commands/*.md`: todos se revisan con el grep de CA9 y se cambian solo los que nombren carpetas viejas (hoy ninguno: sus rutas son de planes, ya resueltas en @18); `.claude/skills/citation-guard/SKILL.md`; `.claude/skills/wiki-authoring-beta/SKILL.md`; `.claude/hooks/auto-format.sh`.
- Docs: `docs/plans/_TEMPLATE.md` (rutas de ejemplo `api/…`, `web/…`, `messages/…` → `server/…`, `client/…`), `docs/RISKS.md`, nuevo `docs/reports/2026-12-07-settings-proposal.md`.
- Tests (ajuste de rutas, `parents[1]` → `parents[2]`): `server/tests/test_01…test_17*.py`, `server/tests/test_18_plan_paths.py`, `client/lib/__tests__/test_17_chat_screen.test.ts`; solo comentarios: `client/__tests__/test_15_next_config.test.ts`, `client/lib/__tests__/test_13_chat.test.ts`.
- Nuevos: `server/tests/test_19_repo_layout.py`, `wiki/README.md`, `wiki/official/.gitkeep`.

### Alcance del grep (CA2)
`SCANNED` = `server/**/*.py`, `server/chains.yaml`, `server/pyproject.toml`, `client/app/**`, `client/lib/**`, `client/__tests__/**`, `client/*.{ts,json}` (sin `node_modules/`, `.next/`), `Makefile`, `.github/workflows/*.yml`, `.gitignore`, `pnpm-workspace.yaml`, `.claude/**/*.{md,sh,json}`, `CLAUDE.md`, `docs/plans/_TEMPLATE.md`. Fuera: `.venv/`, `docs/plans/specs/`, `docs/plans/METAREADME.md`, `docs/reports/`, `docs/RISKS.md`, `wiki/`.

### Inventario de rutas funcionales (se corrigen en @19)
| Archivo | Hoy | Después | CA |
| --- | --- | --- | --- |
| `server/config.py` | `root/"tests"/"fixtures"/"wiki"`, `root/"logs"`, `root/"messages"/…`, `root/"prompts"`, `root/"api"/"chains.yaml"` | valores de §Interfaz | CA3 |
| `server/eval_harness.py` | `settings.repo_root / "eval"` | `… / "server" / "eval"` | CA3 |
| `server/bootstrap.py` | `("tests/fixtures/wiki", "demo/wiki")` | `("server/tests/fixtures/wiki", "wiki/demo")` | CA4 |
| `server/gateway.py` | docstring `api/chains.yaml` | `server/chains.yaml` | CA2 |
| `server/tests/test_01…test_17*.py`, `test_18_plan_paths.py` | `ROOT/REPO = parents[1]`; `ROOT/"api"`, `"web"`, `"messages"`, `"prompts"`, `"demo"/"wiki"`, `"tests"/"fixtures"/"wiki"`; docstrings `api/…`, `web/…` | `parents[2]`; `ROOT/"server"`, `"client"`, `"server"/"messages"`, `"server"/"prompts"`, `"wiki"/"demo"`, `"server"/"tests"/"fixtures"/"wiki"` | CA1 CA2 |
| `server/tests/test_04_config_messages_fakes.py` | defaults esperados; `CONFIG_PY.resolve().parents[1]` | defaults de CA3; `parents[1]` se mantiene | CA3 CA11 |
| `server/tests/test_01_api_base.py` | receta `… --rootdir=. ../tests`, ruff `. ../tests` | receta de §Configuración | CA7 |
| `server/tests/test_02_web_base.py` | `WEB_DIR=ROOT/"web"`, `cd web …`, líneas `.gitignore` `web/…` | `client`, recetas y líneas nuevas | CA6 CA7 |
| `server/tests/test_03_ci_supply_chain.py` | `ROOT/"api"/"pyproject.toml"`, `working-directory: api`, `cd api` | `server` | CA7 |
| `server/tests/test_07_eval_harness.py` | raíz tmp con `eval/`, `api/chains.yaml`; `cd api && … eval_harness` | `server/eval/`, `server/chains.yaml`; `cd server && …` | CA3 CA7 |
| `server/tests/test_13_chat_tooling.py` | `web/lib/…`, receta | `client/lib/…`, receta nueva | CA7 |
| `server/tests/test_15_bootstrap.py` | raíz tmp con `api/chains.yaml`, `messages/`, `prompts/`, `tests/fixtures/wiki` | layout nuevo | CA4 |
| `server/tests/test_16_demo_wiki.py` | `demo/wiki`, `demo/../demo/wiki`, tupla vieja, raíz tmp vieja | `wiki/demo`, `wiki/../wiki/demo`, tupla nueva, raíz tmp nueva | CA4 CA5 |
| `client/app/page.tsx` | `process.cwd(), "..", "messages", …` | `…, "..", "server", "messages", …` | CA8 |
| `client/lib/__tests__/test_17_chat_screen.test.ts` | `../../../messages/es-CL.yaml` | `../../../server/messages/es-CL.yaml` | CA8 |
| `client/lib/{uiTexts,chatSession}.ts`, `client/__tests__/test_15_next_config.test.ts`, `client/lib/__tests__/test_13_chat.test.ts` | comentarios `web/…` | `client/…` | CA2 |
| `.claude/hooks/auto-format.sh` | `$ROOT/web/node_modules/.bin/prettier`, `*/web/*` | `client` | CA9 |
| `.claude/agents/*.md` | `api/ web/ prompts/ messages/ tests/ eval/`, `api/providers/`, `tests/`, `web/**/__tests__/`, `pytest en api/, Vitest en web/` | `server/ client/`, `server/providers/`, `server/tests/`, `client/**/__tests__/` | CA9 |
| `.claude/skills/citation-guard/SKILL.md` | `prompts/`, `api/coverage.py`, `api/navigator.py`, `messages/es-CL.yaml` | `server/…` | CA9 |
| `.claude/skills/wiki-authoring-beta/SKILL.md` | `wiki/`, `wiki/_index.md`, `wiki/specialists/<dominio>/`, `logs/gaps.jsonl`, `eval/questions.jsonl` | `wiki/official/`, `wiki/official/_index.md`, `wiki/official/specialists/<dominio>/`, `server/logs/gaps.jsonl`, `server/eval/questions.jsonl` | CA9 |
| `CLAUDE.md` | mapa del repo; reglas 2, 4, 6 | `client/`, `server/`, `wiki/`; `server/gateway.py`, `server/providers/`, `server/coverage.py`, `server/logs/…` | CA9 |
| `docs/plans/_TEMPLATE.md` | rutas de ejemplo `api/…`, `web/…`, `messages/…` | `server/…`, `client/…` | CA2 |
| `.claude/settings.json` | `Read(./logs/traces.jsonl)` | `Read(./server/logs/traces.jsonl)` (persona) | CA13 |

### Pendientes para R-paths (no funcionales, no se corrigen aquí)
- Contenido de los planes @01–@18, de `docs/reports/2026-12-07-*.md` y descripciones de `docs/RISKS.md` con rutas viejas.
- Frontmatter `sources:` de las 31 páginas de `wiki/demo/` que apunta a `demo/source/…` (P5).
- Mención de `public/glosario.md` en la skill `wiki-authoring-beta`: `public/` no se copia a `wiki/official/` (D-b) y sigue solo en `../kb-repo`.
- Referencias a `../extras` (fuera del repo).
- Nombres de pasos de CI (`api deps`, `web deps`), `name` de `client/package.json` y de `server/pyproject.toml` (P4).
- Decisiones de @20 (servicio HTTP de la wiki, repo propio de `wiki/`).

### Dependencias
ninguna

### Casos borde
- `server/messages/` (carpeta) junto a `server/messages.py` (módulo) → Python resuelve el módulo (CA11).
- `api/.venv` movido queda con rutas absolutas viejas → `uv sync --locked` en `server/`; si no hay caché local y requiere red, lo hace la persona.
- El test-writer escribe `test_19_repo_layout.py` antes del movimiento (en `tests/`, con `parents[2]`); sus tests fallan hasta el commit y se mueven con `git mv tests server/tests`.
- `wiki/official/` con solo `.gitkeep` (CI o clon nuevo) → ningún test depende de su contenido.
- Symlink `wiki` que queda o `wiki/demo` como symlink → D1b de @16 rechaza `beta_free`.
- `eval_harness` registra rutas de páginas relativas a `repo_root`: pasan a `server/tests/fixtures/wiki/…`; no es contrato y `make eval` no se corre aquí.
- `KB_ROOT` relativo sigue resolviendo contra el cwd (R-04-R3, sin cambios).

### Fuera de alcance de este ticket
- Servicio HTTP de la wiki y repo propio de `wiki/` (@20).
- Cambiar la wiki por defecto a la demo (R-04-R2, D-a).
- Limpieza de rutas no funcionales (R-paths).
- Docker Compose / Caddy (no hay archivos de despliegue en el repo hoy).

## 3. Verificación
- [ ] @18 aplicado en `main`; `make test` medido tras @18 (base de pasados y skipped para CA1).
- [ ] Plan revisado con `/spec-reviewer @19`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @19` (al menos uno por CA con test, etiquetados `@19 CAx`) — `make test` en verde con los conteos de CA1. Mientras la persona no aplique el `deny` de `.claude/settings.json` (CA13), `test_19_ca13_settings_deny_points_to_server_logs` queda **en rojo a propósito** y bloquea el commit.
- [ ] `pnpm install --frozen-lockfile --offline` y `cd server && uv sync --locked` en verde (CA12).
- [ ] `/eval-runner @19`: **no se corre por decisión de la persona.** `prompts/`, `navigator.py`, `coverage.py`, `answer.py`, `gateway.py` solo se mueven (único cambio de contenido: docstring de `gateway.py`); `git show -M` debe mostrarlos como `R100` (o `R` en `gateway.py`). La wiki por defecto no cambia (D-a). Si el revisor ve otro cambio en esos archivos, la eval pasa a ser obligatoria.
- [ ] Copia manual de `../kb-repo/wiki/*` a `wiki/official/` hecha por la persona, fuera del commit (D-b).
- [ ] CA6 (`git ls-files wiki/official`), CA13 (settings aplicado por la persona) y CA16 revisados a mano.
- [ ] `/code-reviewer @19` sin hallazgos bloqueantes; revisa el commit con `git show -M --name-status HEAD` (renombres, R100 en navigator/coverage/answer/prompts, solo `.gitkeep` en `wiki/official/`).
- [ ] Tabla de Trazabilidad en `hecho`; `docs/RISKS.md` actualizado; commit único `[@19]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/config.py` | `load_settings()` defaults (`# @19 CA3`) | CA3 | hecho |
| código | `server/eval_harness.py` | `eval_dir` (`# @19 CA3`) | CA3 | hecho |
| código | `server/bootstrap.py` | `SYNTHETIC_WIKI_DIRS` (`# @19 CA4`) | CA4 | hecho |
| código | `server/gateway.py` | docstring de módulo | CA2 | hecho |
| código | `client/app/page.tsx` | ruta de `es-CL.yaml` (`// @19 CA8`) | CA8 | hecho |
| código | `client/lib/uiTexts.ts`, `client/lib/chatSession.ts` | comentarios | CA2 | hecho |
| config | `server/pyproject.toml` | sin cambios (`pythonpath = ["."]`, `exclude-newer-package`, `no-build-package`) | CA7 CA11 | hecho |
| config | `Makefile` | `test`, `lint`, `eval` (`# @19 CA7`) | CA1 CA7 | hecho |
| config | `.github/workflows/ci.yml` | `working-directory: server` | CA7 | hecho |
| config | `pnpm-workspace.yaml` | `packages` | CA7 | hecho |
| config | `pnpm-lock.yaml` | importer `client` | CA12 | hecho |
| config | `.gitignore` | líneas que salen y entran de CA6 | CA6 | hecho |
| config | `.claude/settings.json` | `Read(./server/logs/traces.jsonl)` (persona) | CA13 | hecho (aplicado por la persona) |
| meta | `.claude/hooks/protect-sensitive.sh` | sin cambios (regla de logs) | CA10 | hecho |
| meta | `.claude/hooks/auto-format.sh` | ruta de prettier | CA9 | hecho |
| meta | `.claude/agents/*.md` (5), `.claude/commands/*.md` (revisados), `.claude/skills/*/SKILL.md` (2) | carpetas `server/`, `client/`, `wiki/official/` | CA9 | hecho |
| meta | `CLAUDE.md` | mapa del repo, reglas 2, 4, 6 | CA9 | hecho |
| doc | `docs/plans/_TEMPLATE.md` | rutas de ejemplo | CA2 | hecho |
| doc | `docs/reports/2026-12-07-settings-proposal.md` | propuesta exacta del `deny` | CA13 | hecho |
| doc | `docs/RISKS.md` | R-logs-mv, R-paths, R-04-R2 | CA15 | hecho |
| wiki | `wiki/demo/`, `wiki/demo-source/`, `wiki/official/.gitkeep` | movimientos y carpeta local | CA5 CA6 | hecho |
| wiki | `wiki/README.md` | contrato de la wiki | CA14 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca2_no_old_paths_in_scanned_files` | CA2 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca3_settings_defaults_under_server`, `test_19_ca3_eval_dir_under_server` | CA3 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca4_beta_free_default_fixture`, `test_19_ca4_beta_free_wiki_demo`, `test_19_ca4_beta_free_rejects_wiki_official`, `test_19_ca4_synthetic_dirs` | CA4 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca5_wiki_unit_layout`, `test_19_ca5_no_root_demo_nor_wiki_symlink` | CA5 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca6_gitignore_lines` | CA6 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca7_makefile_ci_workspace_pyproject` | CA7 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca9_meta_layer_paths` | CA9 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca10_hook_still_protects_server_logs` | CA10 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca11_messages_module_wins_over_folder` | CA11 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca13_settings_deny_points_to_server_logs` | CA13 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca13_settings_proposal_report` | CA13 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca8_page_and_vitest_read_server_messages` | CA8 | hecho |
| test | `server/tests/test_14_gemini_provider.py` (ajuste) | `test_14_ca4_test_05_suite_untouched`: ruta `server/tests/…`, "versionado" = presente en HEAD | CA1 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca14_wiki_readme_sections` | CA14 | hecho |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca15_risks_updated` | CA15 | hecho |
| test | `server/tests/test_01…test_18*.py` (ajuste) | rutas `parents[2]` y layout nuevo; asserts de recetas (@01 CA4, @02, @03, @07 CA15, @13 CA14) y defaults (@04 CA1, @16 CA3 CA4) | CA1 CA3 CA7 | hecho |
| test | `client/lib/__tests__/test_17_chat_screen.test.ts` (ajuste) | lector del YAML real | CA8 | hecho |
| test | `client/__tests__/test_15_next_config.test.ts`, `client/lib/__tests__/test_13_chat.test.ts` (ajuste) | comentarios | CA2 | hecho |
| verificación | comando | `make lint`, `make test` (base tras @18: pytest 603 + 0 skipped, Vitest 92 + 0 skipped → tras el commit @19: pytest 625 + 0 skipped, Vitest 92 + 0 skipped; antes del commit `test_14_ca4` se omitía porque `server/tests/test_05_gateway.py` aún no estaba en HEAD) | CA1 | hecho |
| verificación | comando | `pnpm install --frozen-lockfile --prefer-offline` (decisión de la persona: `--offline` falló con `ERR_PNPM_NO_OFFLINE_META` por la metadata de `@next/swc-linux-x64-musl` ausente en caché) + `git diff pnpm-lock.yaml` (solo `web:` → `client:`) | CA12 | hecho |
| verificación | manual | `git ls-files wiki/official` | CA6 | hecho (solo `.gitkeep`) |
| verificación | manual | `git log -1`, `git show -M --name-status HEAD`, `git log --follow server/config.py` | CA16 | hecho (100 renombres; en `wiki/official/` solo `.gitkeep`; historia desde @04) |

## 5. Preguntas abiertas
- Ninguna (decisiones D-a, D-b, D-c, D-d, P2, P4, P5 y de las dos revisiones incorporadas, 2026-12-07).
