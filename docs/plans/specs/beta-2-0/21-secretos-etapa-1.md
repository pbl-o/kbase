# Plan: @21 · Secretos etapa 1: `make api-dev` / `make web-dev` y propuesta de `deny`
<!-- Archivo: docs/plans/specs/beta-2-0/21-secretos-etapa-1.md · Plantilla v1.3 -->
Spec: @21 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- Hoy, para levantar la API, una persona carga `.env` en su terminal (`docs/manuals/api.md` §3). Un agente no puede hacerlo sin nombrar `.env`, y el hook lo bloquea. La decisión "usar sin ver" (`docs/reports/2026-12-07-secretos-estrategia.md` §2, etapa 1) pide que el entorno se cargue solo dentro de una receta de make, y que una persona endurezca `.claude/settings.json` con reglas `deny`.
- Las sesiones (@22, @23) agregan secretos nuevos (`DATABASE_URL`, `SESSION_SECRET`, `POSTGRES_PASSWORD`), así que este camino debe existir antes.
- Depende de: @20 · Toca contratos fijos: ninguno.
- Recetas fijadas por tests existentes que **no** deben cambiar: `test` (`test_01_ca4`, `test_13_ca14`, `test_19_ca7`), `lint` (`test_01_ca5`, `test_19_ca7`), `eval` (`test_07_ca15`, `test_19_ca7`), incluidas sus etiquetas de cabecera.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador (o agente que trabaja por mí)
- **Quiero** levantar la API y la página de chat con un solo comando, sin ver ni escribir las llaves
- **Para** probar la Beta sin que una llave termine en el chat, en un log o en un commit

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el `Makefile`, cuando se lee el objetivo `api-dev`, entonces su cabecera contiene `# @21 CA1`, su receta tiene exactamente dos líneas y son, en orden: `\t@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)` y `\t@set -a; . ./.env; set +a; cd server && exec uv run --with uvicorn uvicorn main:app --port 8000`.
- [ ] CA2 · Dado el `Makefile` completo, cuando se busca dónde se carga el entorno, entonces `. ./.env` aparece solo en recetas de objetivos listados en la constante `ENV_TARGETS` del test (en @21, `{"api-dev"}`; cada plan posterior que agregue un objetivo con entorno la amplía en su propio commit), siempre como `@set -a; . ./.env; set +a;` y precedido en la receta por la línea `@test -f .env || …`; no hay directivas `include .env`, `-include .env`, `export` sueltas ni `.EXPORT_ALL_VARIABLES`; y ninguna línea de receta contiene `printenv`, `export -p`, `set -x`, `echo $$`, `cat ` ni `tee`, ni empieza un comando con `env`.
- [ ] CA3 · Dado el `Makefile`, cuando se lee el objetivo `web-dev`, entonces su cabecera contiene `# @21 CA3` y su receta es exactamente `\tcd client && pnpm dev` (el client no recibe secretos).
- [ ] CA4 · Dado el `Makefile`, cuando se lee la línea `.PHONY`, entonces contiene `test`, `lint`, `eval`, `api-dev` y `web-dev`; y las recetas y cabeceras de `test`, `lint` y `eval` quedan idénticas a las de hoy (los tests de @01, @07, @13 y @19 siguen en verde sin cambios).
- [ ] CA5 · Dado el hook `.claude/hooks/protect-sensitive.sh` (sin cambios), cuando recibe un payload `Bash` con `make api-dev` o `make web-dev`, entonces termina con exit 0; y cuando recibe `Bash` con `set -a; . ./.env; set +a`, entonces sigue terminando con exit 2.
- [ ] CA6 · Dado el informe nuevo `docs/reports/2026-12-07-secretos-etapa-1-deny.md`, cuando se lee, entonces contiene literalmente las reglas `Bash(printenv:*)`, `Bash(env)`, `Bash(env:*)`, `Bash(set)`, `Bash(export -p)`, `Read(/proc/**)` y `Bash(cat /proc/*:*)`; propone reemplazar `Read(./.env.*)` por una lista de reglas exactas (cada una con la forma `Read(./.env.<variante>)`) que no incluye `.env.example`; trae el bloque `deny` completo propuesto en un bloque JSON que se puede parsear; y dice que lo aplica una persona.
- [ ] CA7 · Dado `docs/manuals/api.md`, cuando se lee, entonces la sección `## 3. Cómo levantarla` indica `make api-dev` y `make web-dev` como camino principal, y la fila `make api-dev` / `make web-dev` de la sección 9 dice `@21` en la columna Spec. Dado `docs/RISKS.md`, la fila `R-uvicorn` menciona `make api-dev` en "Cómo se cierra" y sigue `abierto`.

### Qué NO debe ocurrir ni revelarse
- [ ] Que un objetivo de make imprima, copie o registre valores del entorno (ni siquiera en error).
- [ ] Que esta spec edite `.claude/settings.json` (solo se propone; lo aplica una persona).
- [ ] Que el código de la app (`server/config.py`, `server/bootstrap.py`) empiece a abrir `.env` o a usar un parser de `.env`.
- [ ] Que el informe, el plan, los tests o el manual contengan un valor real o de ejemplo de una llave.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make api-dev` con `.env` presente | la API arranca en el puerto 8000; la línea de comando visible no nombra `.env` (receta con `@`) |
| `make api-dev` sin `.env` | `falta .env en la raíz (ver .env.example)` y exit 2; no arranca nada |
| `make web-dev` | `pnpm dev` en `client/`, sin cargar entorno |
| Caso "sin cobertura" (no aplica: esta spec no toca el chat ni `no_answer`) | — |
| Payload `Bash` del agente con `. ./.env` | el hook bloquea (exit 2, `BLOQUEADO:`) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```make
.PHONY: test lint eval api-dev web-dev
api-dev: # @21 CA1 CA2 carga el entorno solo dentro de esta receta
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@set -a; . ./.env; set +a; cd server && exec uv run --with uvicorn uvicorn main:app --port 8000
web-dev: # @21 CA3
	cd client && pnpm dev
```
- `--with uvicorn` sigue hasta la spec de contenedores (R-uvicorn); no entra a `server/pyproject.toml` (el sha de `test_19_ca7` no cambia).
- Patrón reutilizable: los objetivos de @22 (`db-up`, `migrate`, `test-integration`) y @26 (`create-user`) usan las mismas dos líneas y amplían `ENV_TARGETS`.
- Bloque `deny` propuesto (en el informe; las variantes exactas de `.env.*` dependen de P1):
  ```json
  "deny": [
    "Read(./.env)", "Read(./.env.local)", "Read(./.env.production)",
    "Read(./**/secrets/**)", "Read(./server/logs/traces.jsonl)",
    "Bash(rm -rf:*)", "Bash(curl:*)", "Bash(wget:*)",
    "Bash(printenv:*)", "Bash(env)", "Bash(env:*)", "Bash(set)", "Bash(export -p)",
    "Read(/proc/**)", "Bash(cat /proc/*:*)"
  ]
  ```

### Archivos a crear / modificar
- `Makefile` (`.PHONY`, objetivos `api-dev` y `web-dev`)
- `docs/reports/2026-12-07-secretos-etapa-1-deny.md` (nuevo: propuesta para `settings.json`)
- `docs/manuals/api.md` (§3 y §9) · `docs/RISKS.md` (fila `R-uvicorn`)
- `server/tests/test_21_secrets_stage1.py` (nuevo)
- Sin cambios: `.claude/settings.json`, `.claude/hooks/protect-sensitive.sh`, código de la app, `client/`, `server/messages/es-CL.yaml`.

### Dependencias (completar o escribir "ninguna")
ninguna (`uvicorn` se sigue trayendo con `uv run --with` solo para la corrida, como hoy en el manual; no entra a `pyproject.toml` ni a `uv.lock`).

### Casos borde
- `.env` sin `KB_WIKI_DIR` → la API usa el valor por defecto del código (wiki sintética de tests); ver P2.
- Un valor de `.env` con espacios sin comillas → `. ./.env` falla en la shell. Se documenta en el manual: valores siempre entre comillas.
- `make api-dev VAR=x`: las variables de la línea de make llegan al proceso, pero `. ./.env` las pisa si `.env` las define. Se documenta.
- `Bash(env)` en `deny` también bloquea usos legítimos como `env FOO=1 cmd`; el informe lo advierte.
- Los tests leen el `Makefile` y el informe como texto; no ejecutan make, uv ni la shell, y no abren `.env`.

### Fuera de alcance de este ticket
- Etapa 2 (sops + age) y etapas 3–4; cambiar `.claude/settings.json`; volver `uvicorn` dependencia; contenedores.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @21`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @21` (al menos uno por CA, etiquetados `@21 CAx`) — `make test` en verde.
- [ ] `/eval-runner @21`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @21` sin hallazgos bloqueantes; `git diff` del commit no toca `.claude/settings.json`.
- [ ] Prueba manual (persona): `make api-dev` levanta la API y `curl` a `/chat/stream` responde; `make web-dev` levanta la página.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@21]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `Makefile` | objetivo `api-dev` (`# @21 CA1 CA2`) | CA1, CA2 | planificado |
| código | `Makefile` | objetivo `web-dev` (`# @21 CA3`) | CA3 | planificado |
| código | `Makefile` | línea `.PHONY` | CA4 | planificado |
| doc | `docs/reports/2026-12-07-secretos-etapa-1-deny.md` | propuesta `deny` | CA6 | planificado |
| doc | `docs/manuals/api.md` | §3 y fila de §9 | CA7 | planificado |
| doc | `docs/RISKS.md` | fila `R-uvicorn` | CA7 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca1_api_dev_recipe` | CA1 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca2_env_loaded_only_inside_recipe` (constante `ENV_TARGETS`) | CA2 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca3_web_dev_recipe` | CA3 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca4_phony_and_existing_recipes_intact` | CA4 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca5_hook_allows_make_blocks_env` | CA5 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca6_deny_proposal_report` | CA6 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `test_21_ca7_manual_and_risks` | CA7 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: ¿qué variantes exactas de `.env.*` se niegan (`.env.local`, `.env.production`, `.env.development`, `.env.test`…)?]
- [PREGUNTA P2: ¿`make api-dev` debe fijar `KB_WIKI_DIR=wiki/demo` por defecto, o se deja al `.env` / valor del código?]
- [PREGUNTA P3: ¿el informe propone además `Bash(make api-dev)` y `Bash(make web-dev)` en `allow` o en `ask`?]
