# Plan: @01 · Base de herramientas del API (FastAPI + uv)
<!-- Archivo: docs/plans/01-api-tooling-base.md · Plantilla v1.3 -->
Spec: @01 · Estado: Aprobado · Autor funcional: dev-p Dev: dev-p  Fecha: 2026-12-01

## 0. Contexto
- Problema: después de `@00`, `api/` tiene solo un `pyproject.toml` sin dependencias. `make test` no puede correr pytest, `make lint` solo imprime un aviso y no existe la app FastAPI. Ningún plan posterior (gateway, navigator, coverage, `/chat/stream`) puede implementarse ni probarse sin esta base.
- No sale de una pregunta de eval ni de `gaps.jsonl`: es infraestructura de desarrollo.
- Depende de: ninguno · Toca contratos fijos: ninguno (no crea `POST /chat/stream`, ni gateway, ni SSE).
- Decisiones por defecto: las preguntas abiertas de la revisión anterior se resolvieron con decisiones por defecto **propuestas por spec-creator, no por la persona** (D1–D5, sección 5). La persona las confirma o cambia al aprobar.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** tener el API con sus herramientas listas (dependencias fijadas, una app mínima, tests y revisión de estilo que se corren con un solo comando)
- **Para** que los próximos planes se puedan programar y probar de la misma forma, sin configurar nada a mano

### Criterios de aceptación (cada uno debe poder probarse)
Los CA1, CA4 y CA5 son **comprobaciones de configuración**: el test lee archivos (con `tomllib` o como texto) y no ejecuta `uv`, `make` ni la red. La ejecución real de esos comandos se verifica en la sección 3.

- [x] CA1 · Dados `api/pyproject.toml` y `api/uv.lock`, cuando un test lee `api/pyproject.toml` con `tomllib`, entonces:
  - los nombres de paquete de `[project].dependencies` (ignorando especificadores de versión) son exactamente `{"fastapi"}`;
  - los nombres de `[dependency-groups].dev` son exactamente `{"pytest", "httpx", "ruff"}`;
  - `[tool.uv]` conserva `no-build = true`, `no-build-package = []`, `exclude-newer-package = {}` y `exclude-newer = "3 days"`;
  - el archivo `api/uv.lock` existe.
- [x] CA2 · Dado el entorno de tests, cuando un test importa `main` y lee `main.app`, entonces obtiene una instancia de `fastapi.FastAPI`.
- [x] CA3 · Dada la app, cuando se hace `POST /chat/stream` con `fastapi.testclient.TestClient`, entonces responde `404` (este plan no implementa el endpoint de chat).
- [x] CA4 · Dado el repo, cuando un test lee `api/pyproject.toml` y el `Makefile` de la raíz, entonces:
  - `[tool.pytest.ini_options].pythonpath == ["."]`;
  - la receta del objetivo `test` contiene el texto exacto `uv run pytest -q -c pyproject.toml --rootdir=. ../tests` y el texto `sin tests todavía`.
- [x] CA5 · Dado el repo, cuando un test lee `api/pyproject.toml` y el `Makefile` de la raíz, entonces:
  - `[tool.ruff].target-version == "py312"`;
  - la receta del objetivo `lint` contiene el texto exacto `uv run ruff check --config pyproject.toml . ../tests` y el texto exacto `uv run ruff format --check --config pyproject.toml . ../tests`.

### Qué NO debe ocurrir ni revelarse
- [x] La app no lee `wiki/`, `.env` ni `logs/`, y no escribe en `logs/` en este plan.
- [x] La app no expone rutas propias en este plan (ni `/health` ni otras): cualquier ruta responde `404` salvo las que FastAPI crea por defecto (`/docs`, `/redoc`, `/openapi.json`).
- [x] No se importa ningún SDK de proveedor de modelos ni se agrega dependencia fuera de la tabla de Dependencias.
- [x] No se editan `no-build-package`, `exclude-newer-package`, `exclude-newer` ni `allowBuilds` (CA1 lo comprueba para los tres primeros).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `import main; main.app` | instancia de `fastapi.FastAPI` |
| `POST /chat/stream` (sin cobertura: el endpoint aún no existe) | `404` (no aplica `no_answer`: no hay recuperación ni mensajes al usuario en este plan) |
| `GET /health` | `404` (decisión por defecto D1: el endpoint de salud va al plan de Docker) |
| `make test` sin archivos `tests/test_*.py` | imprime `sin tests todavía`, código 0 |
| `make lint` con un archivo mal formateado en `tests/` | código de salida distinto de 0 |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- `api/main.py`: `app: fastapi.FastAPI` a nivel de módulo, creado con `FastAPI()` sin rutas propias; comentario `# @01 CA2`.
- `Makefile` (recetas exactas; la indentación es un tabulador):
  - `test` (conserva la guarda actual; solo cambia el comando de pytest para que tome la configuración de `api/pyproject.toml` aunque el argumento sea `../tests`):
    ```make
    test: # @01 CA4
    	@if [ -d tests ] && ls tests/test_*.py >/dev/null 2>&1; then cd api && uv run pytest -q -c pyproject.toml --rootdir=. ../tests; else echo "sin tests todavía"; fi
    ```
  - `lint` (la configuración de ruff vive en `api/pyproject.toml` y se pasa explícita con `--config` porque `../tests` está fuera de `api/`):
    ```make
    lint: # @01 CA5
    	cd api && uv run ruff check --config pyproject.toml . ../tests && uv run ruff format --check --config pyproject.toml . ../tests
    ```
  - `eval`: sin cambios.
- `api/pyproject.toml`:
  - `[project].dependencies`: `fastapi` (sin límite superior, D5).
  - `[dependency-groups].dev`: `pytest`, `httpx` (requerido por `fastapi.testclient`), `ruff` (sin límite superior, D5).
  - `[tool.pytest.ini_options]`: `pythonpath = ["."]` (relativo a `--rootdir=.`, es decir `api/`, para que `import main` funcione).
  - `[tool.ruff]`: `target-version = "py312"`; resto con valores por defecto de ruff (D3).
  - `[tool.uv]`: sin cambios en `required-version`, `exclude-newer`, `no-build`, `no-build-package`, `exclude-newer-package`.
  - `requires-python` sin cambios (`>=3.12,<3.14`); no se crea `.python-version` (D2).
  - Comentario `# @01 CA1` sobre `[project]`, `# @01 CA4` sobre `[tool.pytest.ini_options]`, `# @01 CA5` sobre `[tool.ruff]`.

### Archivos a crear / modificar
- `api/pyproject.toml` (modificar)
- `api/uv.lock` (crear, generado por `uv lock`; no se edita a mano)
- `api/main.py` (crear)
- `Makefile` (modificar `test` y `lint`)
- `tests/test_01_api_base.py` (crear)

### Dependencias (completar o escribir "ninguna")
Versiones: la última estable que `uv lock` resuelva respetando `exclude-newer = "3 days"`; el número exacto queda fijado solo en `api/uv.lock` (D5: sin límite superior en `pyproject.toml`).

| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `fastapi` | la que resuelva `uv lock` | Framework del API (definido en CLAUDE.md) | Starlette sola, Litestar | MIT | No (wheel) | > 3 días (por `exclude-newer`) |
| `pytest` (dev) | la que resuelva `uv lock` | Corredor de tests de `make test` | unittest | MIT | No (wheel) | > 3 días |
| `httpx` (dev) | la que resuelva `uv lock` | Requerido por `fastapi.testclient.TestClient` (CA3) | ninguna práctica | BSD-3-Clause | No (wheel) | > 3 días |
| `ruff` (dev) | la que resuelva `uv lock` | Lint y formato de `make lint` | flake8 + black | MIT | No (wheel binario por plataforma) | > 3 días |

`uvicorn` no se agrega: ningún CA de este plan lo ejercita; va al plan de Docker, donde se usa para servir `main:app`.
Dependencias transitivas (p. ej. `pydantic`, `starlette`) quedan fijadas en `api/uv.lock`; si alguna no tiene wheel para la plataforma del VPS, detenerse y proponer el cambio, sin editar `no-build-package`.

### Casos borde
- Una dependencia sin wheel para Python/plataforma → `uv sync` falla; no se habilita compilación, se reporta y se ajusta el plan.
- Una versión publicada hace menos de 3 días → `uv lock` la ignora; no se edita `exclude-newer-package`.
- `make test` sin archivos `tests/test_*.py` → imprime `sin tests todavía` y termina con código 0 (guarda conservada; CA4 comprueba que el texto sigue en la receta).
- `make lint` necesita que `tests/` exista; este plan lo garantiza al crear `tests/test_01_api_base.py`.
- Correr `make test` o `make lint` sin `uv` instalado → falla con el error de la shell; no se agrega instalador.
- CA3 (`POST /chat/stream` → `404`) dejará de ser cierto cuando se implemente el endpoint de chat: **el plan del chat debe retirar o reemplazar `test_01_ca3_chat_stream_not_implemented`** y marcar esa fila de Trazabilidad de @01 como retirada.

### Fuera de alcance de este ticket
- `POST /chat/stream`, eventos SSE, `api/gateway.py`, `api/chains.yaml`, `navigator`, `coverage`, `gaplog`, `messages/es-CL.yaml`.
- `GET /health` y `uvicorn` → sugerido `@new` "Imagen Docker del API y servicio en compose" (junto con Dockerfile, Compose y Caddy, que son quienes los usan).
- Herramientas de `web/` (Next.js, prettier, Vitest) → sugerido `@new` "Base de herramientas del frontend".
- `make eval` y su arnés → sugerido `@new` "Arnés de evaluación".
- Bloqueo automático de red en tests (p. ej. `pytest-socket`) → D4; si se quiere, sugerido `@new` propio.
- Fijar versión exacta de Python con `.python-version` (D2) y reglas de ruff adicionales (D3).

## 3. Verificación
- [x] Plan revisado con `/spec-reviewer @01`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (que confirma o cambia D1–D5).
- [x] Ejecución real (complementa CA1, CA4 y CA5, que solo leen configuración):
  - [ ] `cd api && uv sync --locked` termina con código 0 en un clon limpio, sin compilar paquetes.
  - [x] `make test` desde la raíz corre pytest sobre `tests/` y termina con código 0, sin red ni proveedores de modelos.
  - [x] `make lint` desde la raíz termina con código 0; y con un archivo mal formateado temporal en `tests/`, termina con código distinto de 0 (prueba manual, el archivo no se commitea).
- [x] Tests escritos con `/test-writer @01` (al menos uno por CA, etiquetados `@01 CAx`) — `make test` en verde.
- [ ] `/eval-runner @01`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [x] `/code-reviewer @01` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@01]`.
- [ ] Aceptación del funcional en el ambiente beta: no aplica hasta el plan de Docker; se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| config | `api/pyproject.toml` | `[project].dependencies`, `[dependency-groups].dev`, `[tool.uv]` (`# @01 CA1`) | CA1 | hecho |
| config | `api/uv.lock` | archivo de bloqueo (generado, sin etiqueta) | CA1 | hecho |
| config | `api/pyproject.toml` | `[tool.pytest.ini_options]` (`# @01 CA4`) | CA4 | hecho |
| config | `api/pyproject.toml` | `[tool.ruff]` (`# @01 CA5`) | CA5 | hecho |
| código | `api/main.py` | `app` (`# @01 CA2`) | CA2, CA3 | hecho |
| código | `Makefile` | objetivo `test` (`# @01 CA4`) | CA4 | hecho |
| código | `Makefile` | objetivo `lint` (`# @01 CA5`) | CA5 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca1_dependencies_and_uv_settings` | CA1 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca2_app_is_fastapi` | CA2 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca3_chat_stream_not_implemented` | CA3 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca4_pytest_config_and_make_test` | CA4 | hecho |
| test | `tests/test_01_api_base.py` | `test_01_ca5_ruff_config_and_make_lint` | CA5 | hecho |

Notas:
- `api/uv.lock` es generado y no lleva etiqueta `@01`: su vínculo con el plan vive en esta tabla y en el comentario `# @01 CA1` de `api/pyproject.toml`.
- No hay prompts, claves de mensajes ni preguntas de eval en este plan.
- `test_01_ca3_…` se retira o reemplaza en el plan del chat (ver Casos borde).

## 5. Preguntas abiertas
Sin preguntas bloqueantes. Las siguientes son **decisiones por defecto propuestas por spec-creator**, pendientes de confirmación por una persona al aprobar; si alguna cambia, se ajustan CA y Trazabilidad:
- D1 · `GET /health`: no se incluye en este plan (no está en el mapa de CLAUDE.md y solo lo necesita el healthcheck de Docker/Caddy); va al plan de Docker. Si la persona lo quiere aquí, se agrega un CA con `200` y `{"status": "ok"}`.
- D2 · Python: se deja solo `requires-python = ">=3.12,<3.14"`, sin `.python-version`.
- D3 · Ruff: reglas por defecto más `target-version = "py312"`; sin largo de línea ni conjuntos extra (`I`, `UP`, `B`…).
- D4 · Red en tests: sin `pytest-socket`; la regla 3 de CLAUDE.md se hace cumplir por revisión (`/code-reviewer`). Bloqueo automático queda como `@new` opcional.
- D5 · Versiones: sin límite superior en `pyproject.toml`; las versiones exactas se fijan solo en `api/uv.lock`.
