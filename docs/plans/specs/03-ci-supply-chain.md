# Plan: @03 · CI y cadena de suministro
<!-- Archivo: docs/plans/03-ci-supply-chain.md · Plantilla v1.3 -->
Spec: @03 · Estado: aprobado  · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-01

## 0. Contexto
- Problema: después de @01 y @02, `make lint` y `make test` solo corren en la máquina de quien desarrolla. Nada impide que llegue a `main` un cambio que rompe el formato, los tipos o los tests, ni que se instale una dependencia distinta de la fijada en `api/uv.lock` o `pnpm-lock.yaml`. Además, el propio CI es una dependencia (acciones de terceros, versiones de herramientas) y debe cumplir las mismas reglas de cadena de suministro que `api/` y `web/` (versiones exactas, sin compilar ni ejecutar scripts no aprobados, antigüedad mínima).
- No sale de una pregunta de eval ni de `gaps.jsonl`: es infraestructura de desarrollo.
- Depende de: @01 (`make test`, `make lint` del API, `api/uv.lock`), @02 (`make lint` del web, `pnpm-lock.yaml`) · Toca contratos fijos: ninguno.
- Plataforma (P1, respondida): GitHub Actions. Se crea la carpeta `.github/` con todo lo necesario para correr en remoto, pero el repo **se mantiene local hasta nuevo aviso**. Por eso los CA (que solo leen archivos) se cierran en local y la ejecución real (sección 3) queda diferida hasta que exista el remoto.
- La persona aceptó P1–P4 "sujeto a cambios durante refactorizado": si el refactor cambia alguna respuesta, se actualiza este plan antes del código.
- Decisiones D1–D9 (sección 5): las marcadas "confirmada" vienen de respuestas de la persona; el resto son **propuestas por spec-creator** y se confirman o cambian al aprobar.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** que cada cambio que se sube se revise solo (formato, tipos y tests) instalando exactamente las versiones fijadas
- **Para** que a `main` no llegue nada roto ni ninguna pieza de terceros que no hayamos revisado

### Criterios de aceptación (cada uno debe poder probarse)
Todos los CA son **comprobaciones de configuración**: el test (pytest, en `tests/test_03_ci_supply_chain.py`, corrido por `make test`) lee `.github/workflows/ci.yml` y `api/pyproject.toml` como texto o con `tomllib`, sin parser YAML, y no ejecuta `git`, `uv`, `pnpm`, `make` ni la red.

Reglas de lectura comunes a todos los CA:
- "Línea recortada" = la línea sin espacios al inicio ni al final.
- **Requisitos positivos** (líneas exactas, expresiones que deben aparecer, conteos): se evalúan sobre las líneas recortadas que **no** empiezan con `#`.
- **Prohibiciones** ("no contiene el texto …", "ninguna línea …"): se buscan en **todo el archivo**, incluidas las líneas de comentario, como subcadena del texto completo salvo que el CA indique una expresión regular por línea.
- La ejecución real del flujo se verifica en la sección 3.

- [ ] CA1 · Dado el repo, cuando un test lee `.github/workflows/ci.yml`, entonces:
  - el archivo existe;
  - contiene, como líneas exactas (con su indentación), `on:`, `  push:`, `    branches: [main]` y `  pull_request:`;
  - en todo el archivo no aparecen los textos `pull_request_target` ni `workflow_run`.
- [ ] CA2 · Dado `.github/workflows/ci.yml`, cuando un test lo lee como texto, entonces:
  - contiene las líneas exactas `permissions:` (sin indentación) y `  contents: read`;
  - ninguna línea del archivo, recortada, coincide con la expresión regular `:\s*write\b`;
  - en todo el archivo no aparecen los textos `secrets.`, `actions/cache`, `upload-artifact`, `wiki/`, `logs/` ni `.env`;
  - ninguna línea del archivo, recortada, coincide con `^(- )?cache:` (la clave `cache:` aislada, p. ej. la de `setup-node`, está prohibida; `enable-cache:` y `package-manager-cache:` no coinciden con esta expresión);
  - hay exactamente una línea recortada igual a `persist-credentials: false`, exactamente una igual a `enable-cache: false` y exactamente una igual a `package-manager-cache: false`;
  - en todo el archivo no aparecen los textos `enable-cache: true` ni `package-manager-cache: true`.
- [ ] CA3 · Dado `.github/workflows/ci.yml`, cuando un test toma todas las líneas recortadas que empiezan con `uses:` o `- uses:`, entonces:
  - hay al menos una;
  - cada una coincide con `^(- )?uses: ([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@[0-9a-f]{40} # v\d+(\.\d+){0,2}$` (acción fijada por SHA completo de 40 caracteres, con la versión legible en el comentario);
  - el conjunto de nombres de acción (grupo 2) es exactamente `{"actions/checkout", "pnpm/action-setup", "actions/setup-node", "astral-sh/setup-uv"}`, y cada nombre aparece en una sola línea `uses:`.
- [ ] CA4 · Dados `.github/workflows/ci.yml` y `api/pyproject.toml`, cuando un test los lee, entonces entre las líneas recortadas del flujo hay **exactamente una** (una sola por dependencia; ver D9) de cada una de estas:
  - igual a `runs-on: ubuntu-24.04`;
  - que coincide con `^node-version: "24\.\d+\.\d+"$`;
  - que coincide con `^version: "(\d+)\.(\d+)\.(\d+)"$` (es la de uv; `pnpm/action-setup` no lleva `version:`, toma la versión de `packageManager`, D3); esa versión de uv, como tupla de enteros, es `>= (0, 9, 17)` (el mínimo de `[tool.uv].required-version` en `api/pyproject.toml`; el test compara contra la tupla fija y además comprueba que `required-version == ">=0.9.17"`);
  - igual a `UV_PYTHON: "3.12"`;
  - igual a `UV_LOCKED: "1"`;
  - y además, en todo el archivo no aparece el texto `corepack` (pnpm se instala solo con `pnpm/action-setup`, D3).
- [ ] CA5 · Dado `.github/workflows/ci.yml`, cuando un test busca las líneas recortadas exactas `run: uv sync --locked`, `run: pnpm install --frozen-lockfile`, `run: make lint` y `run: make test`, entonces:
  - las cuatro existen, una vez cada una, y aparecen en ese orden (índices de línea crecientes);
  - la línea recortada que sigue a `run: uv sync --locked` (sin contar comentarios) es `working-directory: api`;
  - en todo el archivo no aparecen los textos `--no-frozen-lockfile`, `uv lock`, `uv add`, `pnpm add`, `pnpm update`, `--frozen=false`, `allowBuilds` ni `cd api`.

### Qué NO debe ocurrir ni revelarse
- [ ] El flujo no usa secretos ni variables de proveedores de modelos: los tests corren sin red hacia proveedores y con el gateway simulado (CA2, regla 3 de CLAUDE.md).
- [ ] El flujo no muestra, empaqueta ni sube contenido de `wiki/`, `logs/` ni `.env`: no hay pasos de artefactos ni referencias a esas rutas (CA2, CA3). Nota: `actions/checkout` sí clona el repo completo, `wiki/` incluida, en el runner efímero; esto se acepta porque, hasta el final de esta implementación, `wiki/` es un **dummy** (contenido ficticio). Si se aprecia exposición de contenido real, la persona separará la wiki en un repositorio físicamente distinto del proyecto (decisión de la persona; no es parte de este plan).
- [ ] El flujo no puede escribir en el repo, abrir PR ni comentar (CA2: solo `contents: read`, credenciales no persistidas).
- [ ] El flujo no regenera ni modifica los archivos de bloqueo, no agrega dependencias y no toca `allowBuilds`, `no-build-package`, `minimumReleaseAgeExclude` ni `exclude-newer-package` (CA4 `UV_LOCKED`, CA5; los valores de esos ajustes ya los protegen @01 CA1 y @02 CA2).
- [ ] No se usa caché compartida entre ejecuciones (CA2, D5).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| PR con cambios que pasan `make lint` y `make test` | flujo en verde |
| PR con un `.py` mal formateado en `tests/` | paso `make lint` en rojo |
| PR que edita `web/package.json` sin actualizar `pnpm-lock.yaml` | paso `pnpm install --frozen-lockfile` en rojo |
| PR que edita `api/pyproject.toml` sin actualizar `api/uv.lock` | paso `uv sync --locked` en rojo |
| PR que agrega un test que intenta llamar a un proveedor real (sin cobertura: no hay credenciales en CI) | el test falla en CI; no aplica `no_answer` (no hay recuperación ni textos al usuario en este plan) |
| Alguien cambia `uses: actions/checkout@<sha>` por `@v5` | `test_03_ca3_…` falla en `make test` |
| Alguien agrega `cache: pnpm` bajo `setup-node` | `test_03_ca2_…` falla en `make test` |
| Alguien agrega un segundo paso con otra `version:` de uv | `test_03_ca4_…` falla en `make test` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- `.github/workflows/ci.yml` (forma esperada; los `<SHA>` y versiones `X.Y.Z` los resuelve el dev al implementar, ver Dependencias; la indentación son espacios):
  ```yaml
  # @03 CA1 CA2 CA3 CA4 CA5
  name: ci
  on:
    push:
      branches: [main]
    pull_request:
  permissions:
    contents: read
  jobs:
    check:
      runs-on: ubuntu-24.04
      env:
        UV_PYTHON: "3.12"
        UV_LOCKED: "1"
      steps:
        - uses: actions/checkout@<SHA> # vX.Y.Z
          with:
            persist-credentials: false
        - uses: pnpm/action-setup@<SHA> # vX.Y.Z
        - uses: actions/setup-node@<SHA> # vX.Y.Z
          with:
            node-version: "24.X.Y"
            package-manager-cache: false
        - uses: astral-sh/setup-uv@<SHA> # vX.Y.Z
          with:
            version: "X.Y.Z"
            enable-cache: false
        - run: uv sync --locked
          working-directory: api
        - run: pnpm install --frozen-lockfile
        - run: make lint
        - run: make test
  ```
  - Caché (D5, P4 respondida): se desactiva de forma explícita en las dos acciones que la ofrecen (`enable-cache: false`, `package-manager-cache: false`) aunque la versión resuelta no la active por defecto; la clave `cache:` aislada y `actions/cache` quedan prohibidas (CA2).
  - pnpm (D3, P3 respondida): lo instala `pnpm/action-setup` leyendo `packageManager: "pnpm@12.11.2"` del `package.json` raíz; no se le pasa `version:` para que la versión tenga una sola fuente (CA4). `engines.pnpm` sigue haciendo fallar la instalación si no coincide.
  - Comandos nativos de GitHub Actions (P3 respondida): el directorio se fija con `working-directory:` en vez de `cd …&&` (CA5). `make lint` y `make test` siguen siendo los objetivos de @01/@02 sin cambios.
  - `UV_LOCKED: "1"` (D9 propuesta): hace que también los `uv run` dentro de `make lint`/`make test` fallen si `api/uv.lock` no está al día, no solo el `uv sync --locked`.
- `tests/test_03_ci_supply_chain.py`: cinco tests, uno por CA, que leen archivos con rutas relativas a la raíz del repo (mismo patrón que `tests/test_01_api_base.py` y `tests/test_02_web_base.py`).

### Archivos a crear / modificar
- `.github/workflows/ci.yml` (crear). Es el único archivo de `.github/` que este plan requiere (P1: "todo lo requerido para implementar en remoto"); no se crean `CODEOWNERS`, `dependabot.yml` ni plantillas de PR.
- `tests/test_03_ci_supply_chain.py` (crear)

No se modifican `Makefile`, `api/pyproject.toml`, `package.json`, `pnpm-workspace.yaml` ni archivos de bloqueo.

### Dependencias (completar o escribir "ninguna")
No se agregan paquetes a `api/` ni a `web/`. Sí se agregan dependencias del CI, que siguen las mismas reglas: versión exacta (acciones por SHA de 40 caracteres, herramientas por `X.Y.Z`) y publicada hace más de 3 días (D6, mismo criterio que `exclude-newer` y `minimumReleaseAge`).

Las columnas "Versión" y "Publicado" **aún no tienen valores concretos** (la revisión lo marcó y no hubo respuesta de la persona; ver P5). Propuesta: el dev las completa con el SHA, la etiqueta y la fecha de publicación resueltos al implementar, antes del commit `[@03]`, y `/code-reviewer @03` comprueba que coincidan con `ci.yml`.

| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `actions/checkout` (acción) | pendiente: SHA + `vX.Y.Z` de la última estable > 3 días | Clonar el repo en el runner | `git clone` a mano | MIT | No aplica (acción JS de GitHub) | pendiente (> 3 días) |
| `pnpm/action-setup` (acción) | pendiente: ídem | Instalar pnpm según `packageManager` (P3) | `corepack enable` (descartado por P3) | MIT | No aplica | pendiente (> 3 días) |
| `actions/setup-node` (acción) | pendiente: ídem | Instalar Node 24 exacto | imagen con Node preinstalado | MIT | No aplica | pendiente (> 3 días) |
| `astral-sh/setup-uv` (acción) | pendiente: ídem | Instalar uv con versión exacta | `curl \| sh` del instalador (descartado: script remoto sin fijar) | MIT | No aplica | pendiente (> 3 días) |
| `uv` (herramienta) | pendiente: `X.Y.Z` exacta, `>= 0.9.17` | Sincronizar `api/` con `api/uv.lock` y correr `make lint`/`make test` | — | MIT / Apache-2.0 | No | pendiente (> 3 días) |
| Node.js (herramienta) | pendiente: `24.X.Y` exacta | Requerido por `engines` (`>=24 <25`) | — | MIT | No | pendiente (> 3 días) |
| pnpm (herramienta) | `12.11.2` (de `packageManager`, sin cambios) | Instalar `web/` con `pnpm-lock.yaml` | — | MIT | No | ya fijada en @00 |
| Python (herramienta) | `3.12` vía uv (D4) | Intérprete del API | `actions/setup-python` | PSF | No | — |

### Casos borde
- No existe remoto en GitHub (P1: se mantiene local hasta nuevo aviso) → `ci.yml` y sus tests se implementan y pasan `make test` localmente; la ejecución real de la sección 3 queda diferida hasta que exista el remoto.
- `pnpm/action-setup` no logra leer `packageManager` o falla al descargar pnpm 12 → el dev se detiene y lo reporta; no agrega `version:` (rompería la "una sola por dependencia" de CA4) sin actualizar el plan.
- La versión resuelta de `actions/setup-node` no reconoce `package-manager-cache` (aviso "Unexpected input") → el dev lo reporta; no quita la línea sin actualizar CA2.
- `uv sync --locked` encuentra un paquete sin wheel para `ubuntu-24.04` → falla por `no-build = true`; no se habilita compilación, se reporta.
- `pnpm install --frozen-lockfile` reporta un script de instalación no aprobado (`strictDepBuilds`) → el flujo queda en rojo; el dev no edita `allowBuilds`, lo reporta (igual que @02 D5).
- `make lint` corre `tsc --noEmit` sin haber corrido `next build` → funciona sin `next-env.d.ts` (ver @02 Casos borde).
- `make test` sin archivos `tests/test_*.py` → imprime `sin tests todavía` y termina en 0; no aplica en la práctica porque @01–@03 ya traen tests.
- Una acción fijada por SHA publica una corrección de seguridad → la actualización es manual, en un plan o commit `[@03]` que respete los 3 días (D7: sin bot de actualizaciones en este plan).
- Un fork abre un PR → corre con `pull_request` (sin secretos y con permisos de solo lectura); nunca con `pull_request_target` (CA1).
- Se necesita un fallback de herramienta (`dep1 | dep2`) → hoy no existe; si se crea, se actualiza CA4 para permitir una línea por alternativa (D9).

### Fuera de alcance de este ticket
- Protección de rama en `main` exigiendo `ci / check` (P2): fuera de alcance hasta que haya despliegue real; hoy el proyecto es local.
- Auditoría de vulnerabilidades (`pnpm audit`, auditoría de `uv.lock`) → D8; sugerido `@new` "Auditoría de vulnerabilidades en CI".
- Bot de actualizaciones (Dependabot / Renovate con espera de 3 días) → D7; sugerido `@new` "Actualización asistida de dependencias".
- Verificar en CI el prefijo `[@NN]` de los commits (hoy lo hace `.githooks/commit-msg` localmente) → sugerido `@new` si la persona lo quiere.
- Separar `wiki/` en un repositorio aparte → decisión de la persona solo si se aprecia exposición (ver "Qué NO debe ocurrir").
- `pnpm run build` de `web/` en CI, imágenes Docker, despliegue al VPS, staging → fuera (staging está fuera de la Beta; Docker va a su propio plan).
- `make eval` en CI: usa modelos reales y gasta tokens; solo vía `/eval-runner`.
- Objetivo `make install`/`make ci` compartido entre dev y CI → no se crea (los comandos viven en el flujo, CA5).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @03`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (que confirma o cambia D1–D9 y responde P5).
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @03` (al menos uno por CA, etiquetados `@03 CAx`) — `make test` en verde.
- [ ] Ejecución real (complementa CA1–CA5, que solo leen archivos). **Diferida**: requiere el remoto en GitHub, que no existe por decisión de la persona (P1). El plan puede pasar a `hecho` en lo local; estos puntos quedan abiertos hasta el primer push al remoto:
  - [ ] Un PR sin cambios funcionales deja el flujo en verde.
  - [ ] Un PR temporal con un `.py` mal formateado deja `make lint` en rojo (no se fusiona).
  - [ ] Un PR temporal que cambia `api/pyproject.toml` sin `uv lock` deja `uv sync --locked` en rojo (no se fusiona).
  - [ ] En el registro de la ejecución, la pestaña de permisos del token muestra solo `Contents: read`.
  - [ ] Los registros de `pnpm/action-setup`, `setup-node` y `setup-uv` no muestran restauración ni guardado de caché.
- [ ] `/eval-runner @03`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @03` sin hallazgos bloqueantes (incluye cotejar la tabla de Dependencias con `ci.yml`).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@03]`.
- [ ] Aceptación del funcional: no aplica en el ambiente beta (no cambia la app); se acepta con la ejecución real anterior cuando exista el remoto.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| config | `.github/workflows/ci.yml` | `on` (`# @03 CA1 …`) | CA1 | hecho |
| config | `.github/workflows/ci.yml` | `permissions`, `persist-credentials`, `enable-cache: false`, `package-manager-cache: false`, sin secretos ni rutas de datos | CA2 | hecho |
| config | `.github/workflows/ci.yml` | pasos `uses:` fijados por SHA (4 acciones) | CA3 | hecho |
| config | `.github/workflows/ci.yml` | `runs-on`, `node-version`, `version` de uv, `UV_PYTHON`, `UV_LOCKED`, sin `corepack` | CA4 | hecho |
| config | `.github/workflows/ci.yml` | pasos `uv sync --locked` (`working-directory: api`), `pnpm install --frozen-lockfile`, `make lint`, `make test` | CA5 | hecho |
| test | `tests/test_03_ci_supply_chain.py` | `test_03_ca1_triggers` | CA1 | hecho |
| test | `tests/test_03_ci_supply_chain.py` | `test_03_ca2_read_only_no_secrets_no_cache` | CA2 | hecho |
| test | `tests/test_03_ci_supply_chain.py` | `test_03_ca3_actions_pinned_by_sha` | CA3 | hecho |
| test | `tests/test_03_ci_supply_chain.py` | `test_03_ca4_tool_versions_pinned_once` | CA4 | hecho |
| test | `tests/test_03_ci_supply_chain.py` | `test_03_ca5_frozen_installs_then_checks` | CA5 | hecho |

Notas:
- Un solo comentario `# @03 CA1 CA2 CA3 CA4 CA5` al inicio de `ci.yml` cubre todo el archivo. Los requisitos positivos ignoran líneas que empiezan con `#`; las prohibiciones se buscan en todo el archivo, por lo que los comentarios tampoco pueden contener textos prohibidos.
- No hay código de la app, prompts, claves de mensajes ni preguntas de eval en este plan.

## 5. Preguntas abiertas
Respondidas por la persona (aceptadas "sujeto a cambios durante refactorizado"):
- P1 · Plataforma → GitHub Actions; crear `.github/` con lo necesario para remoto; el repo se mantiene local hasta nuevo aviso. Aplicado en sección 0, Archivos, Casos borde y Verificación.
- P2 · Protección de rama → fuera de alcance hasta el despliegue real (hoy local). Aplicado en "Fuera de alcance".
- P3 · Instalación de pnpm → usar lo reconocible por GitHub Actions: `pnpm/action-setup` fijada por SHA (no `corepack`) y `working-directory:` en vez de `cd`. Aplicado en CA3, CA4, CA5 e Interfaz.
- P4 · Caché → aplicar las correcciones de CA2: prohibir `actions/cache` y la clave `cache:` aislada; exigir `enable-cache: false` y `package-manager-cache: false`. Aplicado en CA2.
- Alcance de las prohibiciones → todo el archivo (CA1–CA5).
- Líneas `version:` → una sola por dependencia, salvo un fallback `dep1 | dep2` creado o existente. Aplicado en CA4 y D9.

Pendientes:
- [PREGUNTA P5: Columnas "Versión" y "Publicado" de Dependencias: ¿se acepta que el dev las complete con SHA, etiqueta y fecha al implementar (y que `/code-reviewer` las coteje), o la persona quiere fijar las versiones antes de aprobar?]

Decisiones:
- D1 · Plataforma: GitHub Actions, archivo `.github/workflows/ci.yml`, un solo job `check` (confirmada por P1).
- D2 · Disparadores: `push` a `main` y `pull_request`; nunca `pull_request_target` ni `workflow_run` (propuesta).
- D3 · pnpm vía `pnpm/action-setup` sin `version:`, leyendo `packageManager` (confirmada por P3; el detalle "sin `version:`" es propuesta).
- D4 · Python `3.12` (mínimo de `requires-python`) vía `UV_PYTHON`, sin `actions/setup-python`; sin `.python-version` (coherente con @01 D2) (propuesta).
- D5 · Sin caché entre ejecuciones, desactivada de forma explícita (confirmada por P4).
- D6 · Acciones y herramientas del CI: versión exacta y publicada hace más de 3 días, igual que paquetes de `api/` y `web/` (propuesta).
- D7 · Sin Dependabot/Renovate en este plan (propuesta).
- D8 · Sin auditoría de vulnerabilidades en este plan (depende de la red y de avisos nuevos, lo que haría el CI no determinista); va a un `@new` (propuesta).
- D9 · Una sola versión declarada por dependencia (confirmada por la persona) y `UV_LOCKED: "1"` en `env` del job (propuesta, sugerida en la revisión).
