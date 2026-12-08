# Plan: @21 · Secretos etapa 1: make api-dev/web-dev, propuesta deny y docs sensibles fuera de git
<!-- Archivo: docs/plans/specs/beta-2-0/21-secretos-etapa-1.md · Plantilla v1.3 -->
Spec: @21 · Estado: aprobado   · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-08

## 0. Contexto
- Hoy, para levantar la API, una persona carga `.env` en su terminal (`docs/manuals/api.md` §3). Un agente no puede hacerlo sin nombrar `.env`, y el hook lo bloquea. La decisión "usar sin ver" (`docs/reports/2026-12-07-secretos-estrategia.md` §2, etapa 1) pide que el entorno se cargue solo dentro de una receta de make, y que una persona endurezca `.claude/settings.json` con reglas `deny`.
- Las sesiones (@22, @23) agregan secretos nuevos (`DATABASE_URL`, `SESSION_SECRET`, `POSTGRES_PASSWORD`), así que este camino debe existir antes.
- El entorno se inyecta con `uv run --env-file` (no con `set -a; . ./.env`). La app sigue leyendo solo `os.environ` y nunca abre ni interpreta `.env` (se mantiene @15 CA8).
- Comportamiento verificado de uv 0.12.3 (con archivos de prueba, sin valores reales): ante una línea mal formada, uv escribe en stderr `warning: Failed to parse environment file ... at position N: <fragmento de la línea, incluido el valor>`, sigue con exit 0 y carga parcialmente; los valores con espacios sin comillas no se interpretan; si falta el archivo, sale con error (exit 2); `--env-file` **no pisa** variables que ya están en el entorno del proceso (con `A` en el archivo y otra `A` en el entorno, gana la del entorno). Por eso la receta necesita una línea de validación silenciosa (CA1, línea 2).
- Desde ahora, `docs/plans/`, `docs/reports/` y `docs/RISKS.md` van a llevar detalles de la infraestructura real (VPS). Tienen que dejar de versionarse; `docs/manuals/` sigue versionado. Lo que ya está en la historia de `origin/main` no se reescribe en esta spec: queda como riesgo (CA11).
- Excepción a la regla de textos: los dos mensajes del `Makefile` (`falta .env en la raíz (ver .env.example)` y `no se pudo cargar .env (revisa que los valores vayan entre comillas)`) son para desarrolladores en la terminal, no para el usuario de la app. Por eso no pasan por `server/messages/es-CL.yaml`; viven literales en la receta y CA1 los fija.
- Aplica la revisión `docs/reports/2026-12-08-revision-specs-21-26.md` §@21 y las revisiones posteriores de `/spec-reviewer @21`.
- Depende de: @20 · Toca contratos fijos: ninguno.
- **Archivos compartidos** (ya etiquetados por otras specs; sus tests existentes deben seguir en verde sin cambiar lo que afirman, salvo la excepción declarada de `test_19_ca6`):

| Archivo | Specs que ya lo etiquetan / fijan | Qué toca @21 |
| --- | --- | --- |
| `Makefile` | @01, @02, @07, @13, @19 | agrega `api-dev`, `web-dev` y los suma a `.PHONY`; `test`, `lint`, `eval` intactos |
| `.claude/hooks/protect-sensitive.sh` | @18, @20 | solo la regex de `.env` de la sección 4 |
| `.gitignore` | @02, @14 (`test_14_ca22`), @19 (`test_19_ca6_gitignore_lines`: conjunto exacto de reglas) | agrega el bloque `# @21 CA8` |
| `.env.example` | @14 (`test_14_ca22`: líneas sin comentar con valor vacío) | agrega solo comentarios sobre `KB_WIKI_DIR` |
| `server/tests/test_18_plan_paths.py`, `test_20_stage_beta_2_0.py` | @18, @20 | solo agregan `require_local_doc` al inicio de los tests listados en CA10 |
| `server/tests/test_19_repo_layout.py` | @19 | `require_local_doc` en los tests de CA10 y, **como excepción**, el ajuste de `test_19_ca6_gitignore_lines` (CA8) |
| `CLAUDE.md` | @18, @19, @20 (`test_18_ca7`, `test_19_ca9`, `test_20_ca4`, `test_20_ca5`) | una línea en "Mapa del repo" y una en "Trazabilidad por spec" |

- Recetas fijadas por tests existentes que **no** deben cambiar: `test` (`test_01_ca4`, `test_13_ca14`, `test_19_ca7`), `lint` (`test_01_ca5`, `test_19_ca7`), `eval` (`test_07_ca15`, `test_19_ca7`), incluidas sus etiquetas de cabecera.

### Decisiones (tomadas por una persona, 2026-12-08)
- P1: lista exacta de variantes de `.env` en `deny` (reemplaza `Read(./.env.*)`): `.env`, `.env.local`, `.env.development`, `.env.development.local`, `.env.test`, `.env.production`, `.env.production.local`. `.env.example` queda legible y editable.
- P2: make **no** fija `KB_WIKI_DIR`; se documenta en `.env.example` y el manual §3 advierte que sin ella la API usa la wiki sintética de tests. El "aviso de wiki activa" queda fuera (spec futura @30).
- P3: `Bash(make api-dev)` y `Bash(make web-dev)` van en `allow` (lo aplica una persona). No cambia la app, el VPS ni CI.
- P4: texto del mensaje fijo aprobado: `no se pudo cargar .env (revisa que los valores vayan entre comillas)`.
- P5: se amplía también el grupo de apertura de la regex del hook (`'`, `"`, `<`, `=`), con prueba exhaustiva (CA5).
- P6: precedencia verificada con uv 0.12.3 y un archivo de prueba: una variable ya definida en el entorno (exportada en la shell o pasada como `make api-dev VAR=x`) gana sobre la de `.env`, porque `--env-file` no pisa variables existentes. El manual §3 lo documenta (CA7).
- Inyección de entorno con `uv run --env-file` y línea de validación silenciosa.
- Saltar un test cuando falta un doc local (`require_local_doc`, CA10) es una decisión consciente de la persona. Acota el "ningún test se salta" de @20 CA11 a "solo se saltan tests por docs locales ausentes" (ver casos borde).
- Se mantiene una sola spec: CA8 (`.gitignore`) y CA10 (helper de tests) tienen que entrar en el mismo commit, porque si `.gitignore` saca los docs sin el helper, CI falla al no encontrarlos.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador (o agente que trabaja por mí)
- **Quiero** levantar la API y la página de chat con un solo comando, sin ver ni escribir las llaves, y que los documentos internos con detalles del servidor no se suban al repositorio
- **Para** probar la Beta sin que una llave o un dato del servidor termine en el chat, en un log o en un commit

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el `Makefile`, cuando se lee el objetivo `api-dev`, entonces su cabecera contiene `# @21 CA1`, su receta tiene exactamente tres líneas y son, en orden, idénticas a:
  1. `\t@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)`
  2. `\t@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }`
  3. `\t@cd server && exec uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000`

  (la salida de la validación queda en una variable de la shell y nunca se imprime, porque el aviso de uv trae un fragmento del valor; solo se ve el mensaje fijo).
- [ ] CA2 · Dado el `Makefile` completo, cuando se busca dónde se carga el entorno, entonces:
  - en todo el `Makefile`: `--env-file` aparece solo en recetas de objetivos listados en la constante `ENV_TARGETS` del test (en @21, `{"api-dev"}`; cada plan posterior que agregue un objetivo con entorno la amplía en su propio commit); no aparecen `. ./.env`, `source`, `set -a`, ni las directivas `include .env`, `-include .env`, `export` sueltas o `.EXPORT_ALL_VARIABLES`; y ninguna línea de receta contiene `printenv`, `export -p`, `set -x`, `echo $$`, `echo "$$` ni `printf`, ni las palabras completas `cat` o `tee` (regex `\bcat\b` y `\btee\b`, no como subcadena: `concatenate` o `teeth` no cuentan), ni empieza un comando con `env`;
  - solo dentro de las recetas de `ENV_TARGETS`: cada receta empieza con la línea 1 de CA1 y sigue con la línea 2 de CA1 (idénticas), antes de cualquier línea con `uv run --env-file` que lance el proceso; `$$out` aparece solo en `out=$$(` y en `[ -z "$$out" ]`; y `2>&1` aparece solo en la línea de validación.
  - Las recetas fuera de `ENV_TARGETS` no se revisan por `2>&1` ni `$$out`: la receta `test` (línea 3 del `Makefile`) ya usa `>/dev/null 2>&1` y CA4 la deja congelada.
- [ ] CA3 · Dado el `Makefile`, cuando se lee el objetivo `web-dev`, entonces su cabecera contiene `# @21 CA3` y su receta es exactamente `\tcd client && pnpm dev` (el client no recibe secretos).
- [ ] CA4 · Dado el `Makefile`, cuando se lee la línea `.PHONY`, entonces contiene `test`, `lint`, `eval`, `api-dev` y `web-dev`; y las recetas y cabeceras de `test`, `lint` y `eval` quedan idénticas a las de hoy (los tests de @01, @07, @13 y @19 siguen en verde sin cambios).
- [ ] CA5 · Dado el hook `.claude/hooks/protect-sensitive.sh` con la regla Bash de `.env` (sección 4) cambiada a la regex final de §2 (`ENV_CMD_RE`) y comentada `# @21 CA5`, cuando el test lo ejecuta con un payload `Bash` en stdin (como `test_18`):
  - **Bloqueados** (exit 2 y `BLOQUEADO:` en stderr), matriz parametrizada `apertura × nombre × cierre`:
    - apertura ∈ {inicio de comando, espacio, `/`, `'`, `"`, `<`, `=`}; el comando es `cat` + apertura + nombre + cierre (para "inicio" es nombre + cierre, sin `cat`);
    - nombre ∈ {`.env`, `.env.local`, `.env.development`, `.env.development.local`, `.env.test`, `.env.production`, `.env.production.local`};
    - cierre ∈ {espacio + `x`, fin de comando, `;`, `|`, `&`, `)`, `<`, `>`, `'`, `"`};
    - más los casos reales: `set -a; . ./.env; set +a`, `. ./.env;`, `cat .env|head`, `cat .env>x`, `cat .env&`, `(cat .env)`, `cat <.env`, `x=$(<.env)`, `docker run --env-file=.env img`, `source ".env"`, `source '.env'`, `uv run --env-file .env true`.
  - **Permitidos** (exit 0):
    - `make api-dev`, `make web-dev`;
    - `.env.example` en cada combinación apertura × cierre de la matriz anterior;
    - `pip show python-dotenv`, `ls dotenv`, `cat my.envelope`, `cat .environment`, `.environment`, `echo dotenv.env_file` (palabras que contienen `env` sin ser el archivo).
  El resto del hook (secciones 1–3, reglas de logs y de commit, `SPECS_DIR`) queda igual, y los tests de @18 y @20 sobre el hook siguen en verde.
- [ ] CA6 · Dado el informe nuevo `docs/reports/2026-12-07-secretos-etapa-1-deny.md` (local, no versionado: el test usa `require_local_doc`, CA10), cuando se lee, entonces:
  - trae dos bloques ```` ```json ```` independientes, cada uno un objeto JSON que se puede parsear por sí solo: `{"deny": [...]}` y `{"allow": [...]}`;
  - la lista de `deny` parseada es igual (mismos elementos, mismo orden) a la lista `deny` de §2 de este plan (constante `EXPECTED_DENY` del test);
  - la lista de `allow` parseada es igual a la lista `allow` de §2 (constante `EXPECTED_ALLOW`);
  - ninguna de las dos contiene `.env.example` ni `Read(./.env.*)`;
  - contiene literalmente la frase `Lo aplica una persona en .claude/settings.json.`;
  - advierte que `Bash(env)`/`Bash(env:*)` bloquean también `env FOO=1 cmd`, y que `Bash(ps:*)` bloquea todo `ps`.
- [ ] CA7 · Dado `docs/manuals/api.md` (versionado), cuando se lee, entonces la sección `## 3. Cómo levantarla`:
  - muestra `make api-dev` y `make web-dev` como camino principal (antes de cualquier comando `uv run` manual);
  - contiene `KB_WIKI_DIR` y el texto `wiki sintética` en una advertencia de que, sin esa variable en `.env`, la API usa la wiki sintética de tests;
  - contiene el texto `gana sobre .env` en una nota que dice que una variable ya definida en el entorno (exportada en la shell o pasada como `make api-dev VAR=x`) gana sobre la de `.env`;

  y en la sección `## 9. Rutas y funcionalidades futuras` la fila de hoy (`| \`make api-dev\` / \`make web-dev\` | Levantar la API y el client inyectando secretos dentro de la receta. | secretos etapa 1 | idea |`) queda reemplazada por esta línea exacta:
  `` | `make api-dev` / `make web-dev` | Levantar la API inyectando el entorno (`make api-dev`) y el client sin secretos (`make web-dev`). | @21 | hecho | ``
  (en el commit de implementación; el manual §9 pide `hecho` al implementar). Dado `.env.example`, contiene una línea comentada `# KB_WIKI_DIR=wiki/demo` y un comentario con `wiki sintética` (sigue pasando `test_14_ca22`: ninguna línea sin comentar lleva valor). Dado `docs/RISKS.md` (local: el test usa `require_local_doc`), en la fila `R-uvicorn` las dos menciones de `api/pyproject.toml` (en la descripción y en la columna de componente) pasan a `server/pyproject.toml`; la fila no contiene `api/pyproject.toml` en ninguna columna, menciona `make api-dev` en "Cómo se cierra" y sigue `abierto`.
- [ ] CA8 · Dado `.gitignore`, cuando se lee, entonces contiene un bloque formado por una línea de comentario que contiene `# @21 CA8`, seguida inmediatamente de las líneas exactas `docs/plans/`, `docs/reports/` y `docs/RISKS.md`, en ese orden; y no contiene ninguna línea que ignore `docs/manuals/` ni `docs/` completo.
  **Ajuste declarado de `test_19_ca6_gitignore_lines`** (`server/tests/test_19_repo_layout.py`, líneas 425–438). Es la única excepción a "sin cambiar lo que afirman". Hoy ese test exige que el conjunto exacto de reglas no comentadas sea `GITIGNORE_ADDED | GITIGNORE_KEPT`, así que las tres líneas nuevas lo dejarían en rojo. El cambio:
  - una constante `GITIGNORE_21 = ("docs/plans/", "docs/reports/", "docs/RISKS.md")`;
  - antes de comparar, se quitan de `rules` esas tres líneas **solo si** aparecen como bloque justo después de la línea de comentario `# @21 CA8`. Si aparecen sueltas o en otro lugar, se quedan en `rules` y la comparación falla como hoy;
  - todo lo demás que afirma el test (`GITIGNORE_REMOVED` ausentes, `GITIGNORE_ADDED` y `GITIGNORE_KEPT` presentes, igualdad exacta del resto) queda igual.
- [ ] CA9 · Dado el repositorio después del commit de @21, cuando se corre `git ls-files docs/plans docs/reports docs/RISKS.md` (local, sin red), entonces la salida está vacía; y `git ls-files docs/manuals` no está vacía. Los archivos siguen en disco (se sacaron del índice con `git rm -r --cached`, no se borraron). CA9 no tiene fila de código en Trazabilidad: su entrega es una operación de git (fila `git`) y un test. Esto es una excepción a la regla "cada CA tiene una fila de código": está marcada como **excepción aceptada por la persona (confirmada el 2026-12-08)**.
- [ ] CA10 · Dado el nuevo `server/tests/conftest.py`, cuando se llama a `require_local_doc(path)` con una ruta (archivo o carpeta) que no existe, entonces el test queda `skipped` (lanza `pytest.skip` con un mensaje que empieza con `doc local no versionado:`) y no `failed`; y con una ruta que existe (archivo o carpeta, comprobado con `Path.exists()`), devuelve la misma `Path`. La llamada va como **primera instrucción** (después del docstring) de cada test que lee docs locales, antes de cualquier `glob`, `rglob`, `iterdir`, `is_file` o `assert`; lo que afirma cada test no cambia (la única excepción de @21 a esa regla es `test_19_ca6`, CA8). Tests afectados (nombres y líneas verificados el 2026-12-08):

  | Archivo | Test (línea `def`) | Lectura local (línea) | Llamada |
  | --- | --- | --- | --- |
  | `test_18_plan_paths.py` | `test_18_ca2_plans_folder_layout` (131) | `PLANS.iterdir()` (133), `SPECS / …` (145–146) | `require_local_doc(PLANS)` |
  | `test_18_plan_paths.py` | `test_18_ca3_metareadme_historical_note` (153) | `METAREADME.is_file()` (155) | `require_local_doc(METAREADME)` |
  | `test_18_plan_paths.py` | `test_18_ca8_risks_updated` (354) | `RISKS.read_text` (356) | `require_local_doc(RISKS)` |
  | `test_19_repo_layout.py` | `test_19_ca13_settings_proposal_report` (611) | `SETTINGS_PROPOSAL.is_file()` (613) | `require_local_doc(SETTINGS_PROPOSAL)` |
  | `test_19_repo_layout.py` | `test_19_ca15_risks_updated` (648) | `RISKS.read_text` (650) | `require_local_doc(RISKS)` |
  | `test_20_stage_beta_2_0.py` | `test_20_ca8_metareadme_and_template` (349) | `METAREADME` (351), `TEMPLATE` (375) | `require_local_doc(METAREADME)` y `require_local_doc(TEMPLATE)` |
  | `test_20_stage_beta_2_0.py` | `test_20_ca9_plan_lives_in_stage_folder` (382) | `SPECS.rglob` (384), `PLANS.iterdir()` (390) | `require_local_doc(PLANS)` antes de la línea 384 |
  | `test_20_stage_beta_2_0.py` | `test_20_ca10_risks_and_wiki_readme_updated` (399) | `RISKS.read_text` (401) | `require_local_doc(RISKS)` |
  | `test_21_secrets_stage1.py` | CA6, CA7 (parte RISKS), CA11 (parte RISKS) | informe y `RISKS` | `require_local_doc(...)` |

  **No** se tocan los armados de listas de archivos escaneados: `test_18_plan_paths.py` línea ~121 (`PLANS / "_TEMPLATE.md"`) y `test_19_repo_layout.py` línea ~167 (`docs/plans/_TEMPLATE.md`). Ya tienen la guarda `if single.is_file()`, y si se usara el helper ahí, `pytest.skip` saltaría en CI todos los tests que usan esas listas.
- [ ] CA11 · Dado `docs/RISKS.md` (local), cuando se lee, entonces tiene una fila `R-docs-history` que dice que los archivos de `docs/plans/`, `docs/reports/` y `docs/RISKS.md` ya están en la historia de `origin/main`, que reescribirla (filter-repo y force-push) es una spec aparte que ejecuta una persona, y estado `abierto`. Dado `CLAUDE.md`:
  - la sección "Mapa del repo" tiene una línea que contiene `docs/plans/`, `docs/reports/` y `docs/RISKS.md` y el texto `locales y no versionados`;
  - la sección `## Trazabilidad por spec (@NN)` tiene una línea nueva que contiene `Trazabilidad`, `grep -rn "@NN"` y `copia local`, y dice que la tabla de Trazabilidad de los planes y la búsqueda `grep -rn "@NN"` sobre los planes viven solo en la copia local. Las líneas existentes de esa sección no cambian.

### Qué NO debe ocurrir ni revelarse
- [ ] Que un objetivo de make imprima, copie o registre valores del entorno, ni siquiera en error: la salida de la validación de uv nunca se muestra.
- [ ] Que esta spec edite `.claude/settings.json` (solo se propone; lo aplica una persona).
- [ ] Que el código de la app (`server/config.py`, `server/bootstrap.py`) empiece a abrir `.env` o a usar un parser de `.env` (@15 CA8 sigue vigente).
- [ ] Que el informe, el plan, los tests, `.env.example` o el manual contengan un valor real o de ejemplo de una llave.
- [ ] Que se borre de disco un archivo de `docs/plans/`, `docs/reports/` o `docs/RISKS.md` (solo se saca del índice).
- [ ] Que se use `git add -f` (o `--force`) sobre esas rutas.
- [ ] Que un detalle de la infraestructura real (IP, dominio, usuario, puertos del VPS) llegue a un archivo versionado: `CLAUDE.md`, `docs/manuals/`, tests, `.gitignore`, `.env.example` o mensajes de commit.
- [ ] Que `make test` en CI (`.github/workflows/ci.yml`) falle porque falta un doc local, o que se salten en CI tests que no leen docs locales.
- [ ] Que el ajuste de `test_19_ca6` acepte reglas nuevas de `.gitignore` fuera del bloque `# @21 CA8`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make api-dev` con `.env` bien formado | la API arranca en el puerto 8000; la línea de comando visible no se imprime (recetas con `@`) |
| `make api-dev` sin `.env` | `falta .env en la raíz (ver .env.example)` y exit 2; no arranca nada |
| `make api-dev` con un valor con espacios sin comillas | solo `no se pudo cargar .env (revisa que los valores vayan entre comillas)` y exit 2; no se ve el aviso de uv ni ningún fragmento del valor; no arranca nada |
| `make api-dev` con `.env` sin `KB_WIKI_DIR` | la API arranca con la wiki sintética de tests (el manual §3 lo advierte) |
| `make api-dev KB_WIKI_DIR=wiki/demo` con otro `KB_WIKI_DIR` en `.env` | la API usa `wiki/demo`: la variable de la línea de make gana sobre `.env` |
| `make web-dev` | `pnpm dev` en `client/`, sin cargar entorno |
| Payload `Bash` del agente con `cat <.env`, `x=$(<.env)`, `--env-file=.env` o `source ".env"` | el hook bloquea (exit 2, `BLOQUEADO:`) |
| Payload `Bash` con `make api-dev` o `cat .env.example` | el hook deja pasar (exit 0); el agente nunca escribe `--env-file` |
| `.gitignore` con el bloque `# @21 CA8` | `test_19_ca6` en verde; si `docs/plans/` aparece suelta en otra parte, `test_19_ca6` en rojo |
| `make test` en un clon limpio sin `docs/plans/` | los 8 tests de la tabla de CA10 (y las partes locales de `test_21`) salen `skipped`; ninguno `failed`; los tests de escaneo de `test_18` y `test_19` corren igual |
| `git status` en la copia local después de @21 | `docs/plans/`, `docs/reports/` y `docs/RISKS.md` no aparecen como sin seguimiento |
| Caso "sin cobertura" (no aplica: esta spec no toca el chat ni `no_answer`) | — |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```make
.PHONY: test lint eval api-dev web-dev
api-dev: # @21 CA1 CA2 carga el entorno solo dentro de esta receta, vía uv --env-file
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@cd server && exec uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000
web-dev: # @21 CA3
	cd client && pnpm dev
```
- `--with uvicorn` sigue hasta la spec de contenedores (R-uvicorn); no entra a `server/pyproject.toml` (el sha de `test_19_ca7` no cambia).
- Patrón reutilizable: los objetivos de @22 (`db-up`, `migrate`, `test-integration`) y @26 (`create-user`) usan las mismas dos primeras líneas, lanzan su proceso con `uv run --env-file` y amplían `ENV_TARGETS`.
- Hook, sección 4. Regex final (`ENV_CMD_RE`, la misma que usa CA5), tal como la recibe Python:
  ```
  (^|[\s/'"<=])\.env(\s|$|[;|&)<>'"]|\.(?!example))
  ```
  Antes → después en el archivo:
  ```python
  # antes
  if re.search(r"(^|[\s/])\.env(\s|$|\.(?!example))", cmd):
  # después  # @21 CA5
  if re.search(r"(^|[\s/'"'"'\"<=])\.env(\s|$|[;|&)<>'"'"'\"]|\.(?!example))", cmd):
  ```
  Escape: el script es un `python3 -c '…'` entre comillas simples de bash, así que cada comilla simple de la clase se escribe `'"'"'` (cierra, comilla simple entre dobles, reabre); la comilla doble va como `\"` dentro del `r"…"` (en una clase de regex `\"` equivale a `"`). Si el dev usa otra forma de escape, el test de CA5 lo valida igual, porque ejecuta el hook con payloads y no compara el texto.
- Helper de tests:
  ```python
  # server/tests/conftest.py
  def require_local_doc(path: Path) -> Path:
      """@21 CA10 Salta el test si el doc o la carpeta local no versionada no existe (CI)."""
      if not path.exists():
          pytest.skip(f"doc local no versionado: {path}")
      return path
  ```
  Los tests lo importan con `from conftest import require_local_doc` (`server/tests/` no tiene `__init__.py`; pytest agrega el directorio a `sys.path` en el modo de import por defecto). Si el dev prefiere fixture, debe mantener el nombre y el mensaje. Se llama como primera instrucción de cada test de la tabla de CA10, nunca dentro de funciones que arman listas compartidas por varios tests.
- Ajuste de `test_19_ca6_gitignore_lines` (CA8), en forma de referencia:
  ```python
  GITIGNORE_21 = ("docs/plans/", "docs/reports/", "docs/RISKS.md")  # @21 CA8
  # dentro del test, antes de comparar:
  # si existe i tal que "# @21 CA8" in lines[i] y tuple(lines[i+1:i+4]) == GITIGNORE_21,
  # entonces rules -= set(GITIGNORE_21); si no, rules queda igual.
  ```
- Propuesta para `.claude/settings.json` (en el informe de CA6, como dos objetos JSON separados; lo aplica una persona):
  ```json
  {"deny": [
    "Read(./.env)", "Read(./.env.local)", "Read(./.env.development)",
    "Read(./.env.development.local)", "Read(./.env.test)",
    "Read(./.env.production)", "Read(./.env.production.local)",
    "Read(./**/secrets/**)", "Read(./server/logs/traces.jsonl)",
    "Bash(rm -rf:*)", "Bash(curl:*)", "Bash(wget:*)",
    "Bash(printenv:*)", "Bash(env)", "Bash(env:*)", "Bash(set)", "Bash(export -p)",
    "Read(/proc/**)", "Bash(cat /proc/*:*)",
    "Bash(docker inspect:*)", "Bash(docker exec:*)", "Bash(docker compose config:*)",
    "Bash(ps:*)", "Bash(make create-user:*)"
  ]}
  ```
  ```json
  {"allow": [
    "Bash(make test)", "Bash(make lint)", "Bash(git status)",
    "Bash(git diff:*)", "Bash(git log:*)",
    "Bash(make api-dev)", "Bash(make web-dev)"
  ]}
  ```
  (`deny` = reglas actuales con `Read(./.env.*)` reemplazada por la lista de P1, más las nuevas; `allow` = reglas actuales más P3. `ask` no cambia.)
- `.env.example` (solo comentarios nuevos; ninguna línea sin comentar con valor):
  ```
  # Sin KB_WIKI_DIR la API usa la wiki sintética de tests (server/tests/fixtures/wiki).
  # KB_WIKI_DIR=wiki/demo
  ```
- `.gitignore` (bloque nuevo):
  ```gitignore
  # @21 CA8 docs internos con detalles de infraestructura: locales, no versionados
  docs/plans/
  docs/reports/
  docs/RISKS.md
  ```
- Sacar del índice (una vez, en el commit de @21): `git rm -r --cached docs/plans docs/reports docs/RISKS.md`.

### Archivos a crear / modificar
Versionados:
- `Makefile` (`.PHONY`, objetivos `api-dev` y `web-dev`)
- `.claude/hooks/protect-sensitive.sh` (solo la regex de `.env` de la sección 4)
- `.gitignore` (bloque `# @21 CA8`) · `.env.example` (comentarios de `KB_WIKI_DIR`; mientras rija `deny Read(./.env.*)` lo edita una persona)
- `server/tests/conftest.py` (nuevo: `require_local_doc`)
- `server/tests/test_21_secrets_stage1.py` (nuevo)
- `server/tests/test_18_plan_paths.py`, `server/tests/test_20_stage_beta_2_0.py` (solo la llamada al helper al inicio de los tests de la tabla de CA10)
- `server/tests/test_19_repo_layout.py` (helper en los tests de CA10 y ajuste de `test_19_ca6_gitignore_lines`, CA8)
- `CLAUDE.md` ("Mapa del repo" y "Trazabilidad por spec": una línea cada una) · `docs/manuals/api.md` (§3 y fila de §9)

Locales, no versionados (después de CA9):
- `docs/RISKS.md` (fila `R-uvicorn` corregida en sus dos menciones y fila nueva `R-docs-history`)
- `docs/reports/2026-12-07-secretos-etapa-1-deny.md` (nuevo: propuesta para `settings.json`)
- Este plan (su tabla de Trazabilidad se actualiza solo en la copia local)

Sin cambios: `.claude/settings.json`, código de la app, `client/`, `server/messages/es-CL.yaml`, `server/pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`.

Tamaño: toca más de ~5 archivos, pero casi todos son cambios de una o pocas líneas sin código de la app. Se mantiene en una spec (decisión de la persona) porque CA8 y CA10 deben entrar en el mismo commit para que CI no se rompa.

### Dependencias (completar o escribir "ninguna")
ninguna (`uvicorn` se sigue trayendo con `uv run --with` solo para la corrida; `--env-file` es una opción de uv, que ya se usa; nada entra a `pyproject.toml` ni a `uv.lock`).

### Casos borde
- `.env` sin `KB_WIKI_DIR` → la API usa el valor por defecto del código (wiki sintética de tests). make no la fija (P2); lo advierten `.env.example` y el manual §3. El aviso en la app queda para @30.
- Un valor de `.env` con espacios sin comillas → uv avisa en stderr con un fragmento del valor y sigue con exit 0, cargando parcialmente. Por eso la línea 2 de CA1 captura ese stderr en `out`, nunca lo imprime y corta con el mensaje fijo si no está vacío. El manual pide valores siempre entre comillas.
- Falso positivo aceptado: si `uv run --no-project ... true` imprime algo ajeno al `.env` (p. ej. la primera descarga de un intérprete o un aviso de versión), la validación corta con el mismo mensaje fijo. Se resuelve volviendo a correr `make api-dev`; el manual lo menciona. Se prefiere esto a mostrar la salida de uv.
- `.env` modificado entre la validación y el arranque: la línea 3 puede volver a mostrar el aviso de uv. Es una carrera de un instante en la máquina local; se acepta y se anota en el informe.
- `make api-dev VAR=x` o una `VAR` exportada en la shell: gana sobre la `VAR` de `.env`, porque `uv run --env-file` no pisa variables que ya están en el entorno (verificado con uv 0.12.3, P6). Efecto lateral: una variable vieja exportada en la terminal (p. ej. un `KB_WIKI_DIR` de otra sesión) también gana sobre `.env`; el manual §3 lo advierte (CA7).
- Mensajes del `Makefile`: son para desarrolladores, no para el usuario de la app; son la excepción a la regla de `server/messages/es-CL.yaml` (ver §0).
- `2>&1` en la receta `test` (línea 3 del `Makefile`, `>/dev/null 2>&1`): está fuera de `ENV_TARGETS`, así que CA2 no la revisa; CA4 la mantiene igual.
- `cat` y `tee` en CA2 se buscan como palabras completas (`\bcat\b`, `\btee\b`): una ruta o palabra que los contenga como subcadena no hace fallar el test.
- `test_19_ca6_gitignore_lines` (CA8): es el único test existente cuyo contenido cambia en @21. No está en `KEPT_19` de `test_20_ca11_previous_tests_kept_and_not_skipped` (que lista `test_19_ca2`, `ca9`, `ca10`, `ca14`, `ca15`), y su nombre y su `def` no cambian, así que `test_20_ca11` sigue en verde.
- **Skip por docs locales y @20 CA11 (decisión consciente de la persona):** el `pytest.skip` de `require_local_doc` vive en `server/tests/conftest.py`. `test_20_ca11_previous_tests_kept_and_not_skipped` solo busca `pytest.skip`/`skipif`/`xfail` en el texto de `test_18`, `test_19` y `test_20`, así que las llamadas a `require_local_doc` no coinciden con su `skip_re` y no lo ponen en rojo. Esto se acepta a sabiendas: el "ningún test de @18/@19/@20 se salta" de @20 CA11 queda acotado a "solo se saltan tests por docs locales ausentes" (en CI). En local, con los docs presentes, no se salta ninguno (ver §3).
- El hook ampliado también bloquea comandos que solo nombran `.env` entre comillas o seguido de `;` (p. ej. `grep -n ".env" archivo`): es aceptable, se anota en el informe.
- `Bash(env)` en `deny` también bloquea usos legítimos como `env FOO=1 cmd`; `Bash(ps:*)` bloquea todo `ps`. El informe lo advierte (CA6).
- El agente nunca escribe `--env-file`: usa `make api-dev`, que el hook deja pasar porque no nombra `.env`. La receta sí lo nombra, pero corre dentro de make, no como comando del agente.
- El hook sigue usando `SPECS_DIR = "docs/plans/specs"` en la copia local, sin cambios (los tests de @18 y @20 que lo fijan siguen igual).
- Armado de listas de escaneo (`test_18` ~121, `test_19` ~167): no usan el helper, porque ya tienen `if single.is_file()`. En CI simplemente no incluyen `_TEMPLATE.md` y los tests de escaneo siguen corriendo.
- `test_20_ca10_risks_and_wiki_readme_updated` también lee `wiki/README.md`, que sí se versiona: en CI el test completo sale `skipped` porque `RISKS` falta, así que esa parte deja de comprobarse en CI. Se acepta: en local corre entera. Si se quiere en CI, separarla es una spec aparte.
- Los commits `[@NN]` ya no incluyen el plan: la tabla de Trazabilidad se actualiza solo en la copia local (CA11 lo deja escrito en `CLAUDE.md`). El último estado versionado de este plan es el commit `[@21]` del borrador, hecho antes de ignorar la carpeta.
- CA9 corre `git` local: si no hay `git` o el directorio no es un repositorio (p. ej. dentro de un contenedor), el test hace `pytest.skip`, no falla.
- Las nuevas líneas de `CLAUDE.md` mantienen en verde `test_20_ca4`/`test_20_ca5` (búsqueda de `docs/plans/` en "Mapa del repo" con `any`) y `test_18` (`OLD_PATH_RE` no debe coincidir: las notas no escriben `docs/plans/NN`).
- Los tests leen el `Makefile`, `.gitignore`, `.env.example`, `CLAUDE.md`, el manual y el informe como texto; el de CA5 ejecuta el hook con payloads en stdin; ninguno ejecuta make ni uv, ni abre `.env`.

### Fuera de alcance de este ticket
- Etapa 2 (sops + age) y etapas 3–4; cambiar `.claude/settings.json`; volver `uvicorn` dependencia; contenedores.
- Aviso de wiki activa (línea en consola al arrancar la API en dev/funcional; la vista de Admin muestra la wiki activa; un User sin privilegios ve "wiki no disponible" cuando la wiki sintética reemplaza a la oficial): spec futura `@30` (sugerida como `@new`).
- Reescribir la historia de git (filter-repo, force-push): spec aparte que ejecuta una persona (`R-docs-history`).
- Mover o renombrar `docs/manuals/`.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @21`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (que confirma también la excepción de CA9).
- [ ] Commit `[@21]` de este plan actualizado **antes** de ignorar `docs/plans/` (la persona hace el push).
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @21` (al menos uno por CA, etiquetados `@21 CAx`) — `make test` en verde en local, sin skips por docs; los tests de @01, @02, @07, @13, @14, @18, @19 (incluido `test_19_ca6` ajustado) y @20 siguen en verde.
- [ ] `test_21_ca9_local_docs_untracked` sale en rojo en local hasta correr `git rm -r --cached docs/plans docs/reports docs/RISKS.md`. Es lo esperado: ese paso se hace justo antes del commit de @21, y después el test queda en verde.
- [ ] Simular CI: clon limpio en el scratchpad (sin docs locales) y `make test`: los tests de la tabla de CA10 salen `skipped`, ninguno `failed`, y los tests de escaneo de `test_18` y `test_19` no salen `skipped`.
- [ ] `git ls-files docs/plans docs/reports docs/RISKS.md` vacío y `git status` no los muestra como sin seguimiento.
- [ ] `/eval-runner @21`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @21` sin hallazgos bloqueantes; `git diff` del commit no toca `.claude/settings.json`, y en `test_19_repo_layout.py` solo cambia lo declarado en CA8 y CA10.
- [ ] Prueba manual (persona): `make api-dev` levanta la API y `curl` a `/chat/stream` responde; con un `.env` de prueba con un valor sin comillas sale solo el mensaje fijo; `make web-dev` levanta la página.
- [ ] Tabla de Trazabilidad en `hecho` (copia local); commits con prefijo `[@21]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| plan (local) | `docs/plans/specs/beta-2-0/21-secretos-etapa-1.md` | este plan (cabecera `Spec: @21`) | todos | planificado |
| código | `Makefile` | objetivo `api-dev` (`# @21 CA1 CA2`) | CA1, CA2 | planificado |
| código | `Makefile` | objetivo `web-dev` (`# @21 CA3`) | CA3 | planificado |
| código | `Makefile` | línea `.PHONY` | CA4 | planificado |
| código | `.claude/hooks/protect-sensitive.sh` | regex `.env` de la sección 4 (`# @21 CA5`) | CA5 | planificado |
| config | `.gitignore` | bloque `# @21 CA8` (`docs/plans/`, `docs/reports/`, `docs/RISKS.md`) | CA8 | planificado |
| config | `.env.example` | comentarios de `KB_WIKI_DIR` | CA7 | planificado |
| git | índice del repo | `git rm -r --cached docs/plans docs/reports docs/RISKS.md` (sin fila de código; excepción aceptada por la persona, confirmada el 2026-12-08) | CA9 | planificado |
| código | `server/tests/conftest.py` | `require_local_doc(path)` (docstring `@21 CA10`) | CA10 | planificado |
| código | `server/tests/test_18_plan_paths.py` | `require_local_doc` al inicio de `test_18_ca2_plans_folder_layout`, `test_18_ca3_metareadme_historical_note`, `test_18_ca8_risks_updated`; la línea ~121 no cambia | CA10 | planificado |
| código | `server/tests/test_19_repo_layout.py` | `require_local_doc` al inicio de `test_19_ca13_settings_proposal_report`, `test_19_ca15_risks_updated`; la línea ~167 no cambia | CA10 | planificado |
| código | `server/tests/test_19_repo_layout.py` | `test_19_ca6_gitignore_lines`: constante `GITIGNORE_21` (`# @21 CA8`) y exclusión del bloque `# @21 CA8` de `rules` (excepción declarada) | CA8 | planificado |
| código | `server/tests/test_20_stage_beta_2_0.py` | `require_local_doc` al inicio de `test_20_ca8_metareadme_and_template`, `test_20_ca9_plan_lives_in_stage_folder` (antes de la línea 384), `test_20_ca10_risks_and_wiki_readme_updated` | CA10 | planificado |
| doc (local) | `docs/reports/2026-12-07-secretos-etapa-1-deny.md` | objetos JSON `{"deny": …}` y `{"allow": …}`; frase de aplicación | CA6 | planificado |
| doc | `docs/manuals/api.md` | §3 (`make api-dev`, aviso `KB_WIKI_DIR`, nota "gana sobre .env") y fila exacta de §9 (`@21`, `hecho`) | CA7 | planificado |
| doc (local) | `docs/RISKS.md` | fila `R-uvicorn` (las dos menciones a `server/pyproject.toml`) | CA7 | planificado |
| doc (local) | `docs/RISKS.md` | fila nueva `R-docs-history` | CA11 | planificado |
| doc | `CLAUDE.md` | "Mapa del repo": docs locales y no versionados | CA11 | planificado |
| doc | `CLAUDE.md` | "Trazabilidad por spec": tabla y `grep -rn "@NN"` de planes solo en la copia local | CA11 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca1_api_dev_recipe` | CA1 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca2_env_loaded_only_inside_recipe` (constante `ENV_TARGETS`; `\bcat\b`/`\btee\b`; reglas de `2>&1`/`$$out` solo en esas recetas) | CA2 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca3_web_dev_recipe` | CA3 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca4_phony_and_existing_recipes_intact` | CA4 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca5_hook_blocks_env_variants` (parametrizado: apertura × nombre × cierre + casos reales) | CA5 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca5_hook_allows_make_and_env_example` (parametrizado: make, `.env.example` en la matriz, palabras con `env`) | CA5 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca6_deny_proposal_report` (`EXPECTED_DENY`, `EXPECTED_ALLOW`; usa `require_local_doc`) | CA6 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca7_manual_env_example_and_risks` (fila §9 exacta; parte RISKS usa `require_local_doc`) | CA7 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca8_gitignore_local_docs` (bloque comentario + tres líneas en orden) | CA8 | planificado |
| test | `server/tests/test_19_repo_layout.py` | `test_19_ca6_gitignore_lines` ajustado (sigue en verde con el bloque; rojo si las líneas aparecen fuera del bloque) | CA8 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca9_local_docs_untracked` (`git ls-files` local; skip sin git; rojo hasta `git rm --cached`) | CA9 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca10_require_local_doc_skips_when_missing` (`tmp_path`, archivo y carpeta) | CA10 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca11_docs_history_risk_and_claude_map` (dos líneas de `CLAUDE.md`; parte RISKS usa `require_local_doc`) | CA11 | planificado |

## 5. Preguntas abiertas
- Ninguna de diseño (P1–P6 resueltas; ver "Decisiones" en §0).
- Ninguna pendiente: la persona confirmó el 2026-12-08 que CA9 queda solo con fila `git` y de test.
