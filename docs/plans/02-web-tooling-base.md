# Plan: @02 · Base de herramientas web (Next.js + pnpm)
<!-- Archivo: docs/plans/02-web-tooling-base.md · Plantilla v1.3 -->
Spec: @02 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-01

## 0. Contexto
- Problema: después de `@00`, `web/package.json` tiene solo nombre y versión, sin dependencias. No existe la app Next.js, `pnpm-lock.yaml` no existe y `make lint` no revisa `web/`. Ningún plan de interfaz (pantalla de chat, consumo del SSE) puede implementarse ni revisarse sin esta base.
- No sale de una pregunta de eval ni de `gaps.jsonl`: es infraestructura de desarrollo.
- Depende de: @01 (reutiliza el `Makefile` y el corredor `make test` con pytest) · Toca contratos fijos: ninguno (no consume `POST /chat/stream`, no muestra textos al usuario, no usa `messages/es-CL.yaml`).
- Decisiones por defecto: las dudas se resolvieron con decisiones **propuestas por spec-creator, no por la persona** (D1–D7, sección 5). La persona las confirma o cambia al aprobar.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** tener el frontend con sus herramientas listas (dependencias fijadas, una app Next.js mínima que compila, y revisión de formato y tipos que se corre con el mismo `make lint` del API)
- **Para** que los próximos planes de interfaz se puedan programar y revisar de la misma forma, sin configurar nada a mano

### Criterios de aceptación (cada uno debe poder probarse)
Todos los CA son **comprobaciones de configuración**: el test (pytest, en `tests/test_02_web_base.py`, corrido por `make test`) lee archivos con `json` o como texto y no ejecuta `pnpm`, `node`, `next`, `make` ni la red. La ejecución real (`pnpm install`, `pnpm run build`, `make lint`) se verifica en la sección 3.

- [x] CA1 · Dados `web/package.json` y `pnpm-lock.yaml` (en la raíz), cuando un test lee `web/package.json` con `json`, entonces:
  - las claves de `dependencies` son exactamente `{"next", "react", "react-dom"}`;
  - las claves de `devDependencies` son exactamente `{"typescript", "@types/node", "@types/react", "@types/react-dom", "prettier"}`;
  - cada versión en ambos bloques es exacta: coincide con la expresión regular `^\d+\.\d+\.\d+$` (sin `^`, `~`, rangos ni etiquetas; consecuencia de `saveExact: true`);
  - `name == "web"` y `private is True`;
  - el archivo `pnpm-lock.yaml` existe en la raíz del repo.
- [x] CA2 · Dado el repo, cuando un test lee `pnpm-workspace.yaml` como texto (línea a línea, sin parser YAML) y el `package.json` de la raíz con `json`, entonces:
  - `pnpm-workspace.yaml` contiene, cada una como línea exacta, `minimumReleaseAge: 4320`, `minimumReleaseAgeExclude: []`, `blockExoticSubdeps: true`, `trustPolicy: no-downgrade`, `strictDepBuilds: true`, `saveExact: true`, `engineStrict: true` y `  - web`;
  - el `package.json` de la raíz conserva `packageManager == "pnpm@12.11.2"` y `engines == {"node": ">=24 <25", "pnpm": "12.11.2"}`, y no tiene clave `dependencies` ni `devDependencies`.
- [x] CA3 · Dado `web/package.json`, cuando un test lee `scripts`, entonces es exactamente:
  `{"dev": "NEXT_TELEMETRY_DISABLED=1 next dev", "build": "NEXT_TELEMETRY_DISABLED=1 next build", "start": "NEXT_TELEMETRY_DISABLED=1 next start", "typecheck": "tsc --noEmit", "format:check": "prettier --check ."}`.
- [x] CA4 · Dado `web/tsconfig.json` (JSON estricto, sin comentarios), cuando un test lo lee con `json`, entonces:
  - `compilerOptions.strict is True` y `compilerOptions.noEmit is True`;
  - `compilerOptions.plugins` contiene `{"name": "next"}`;
  - `include` contiene `"next-env.d.ts"`, `"**/*.ts"` y `"**/*.tsx"`; `exclude` contiene `"node_modules"`.
- [x] CA5 · Dados `web/app/layout.tsx` y `web/app/page.tsx`, cuando un test los lee como texto, entonces:
  - `layout.tsx` contiene `<html lang="es-CL">` y `{children}`, y no contiene `metadata` (D3);
  - `page.tsx` contiene `<main />`;
  - ninguno de los dos contiene `fetch(`, `/chat/stream`, `wiki` ni `logs` (la app no consume el API ni lee contenido en este plan).
- [x] CA6 · Dado el repo, cuando un test lee el `Makefile` de la raíz, entonces la receta del objetivo `lint` contiene:
  - el texto exacto `cd web && pnpm run format:check && pnpm run typecheck`;
  - y sigue conteniendo los textos exactos de @01 CA5 (`uv run ruff check --config pyproject.toml . ../tests` y `uv run ruff format --check --config pyproject.toml . ../tests`).
- [x] CA7 · Dado el repo, cuando un test lee `.gitignore` y `web/.prettierignore` como texto, entonces:
  - `.gitignore` contiene las líneas exactas `node_modules/`, `web/.next/`, `web/next-env.d.ts` y `*.tsbuildinfo`;
  - `web/.prettierignore` contiene las líneas exactas `.next/` y `next-env.d.ts`.

### Qué NO debe ocurrir ni revelarse
- [x] La app web no muestra ningún texto al usuario en este plan (sin título, sin `metadata`, sin textos en `page.tsx`): todo texto visible llegará desde `messages/es-CL.yaml` en el plan de interfaz (CA5). (Superado por @17: la pantalla de chat muestra textos de `messages/es-CL.yaml`.)
- [x] La app web no llama al API, no lee `wiki/`, `.env` ni `logs/` (CA5).
- [x] No se agrega ninguna dependencia fuera de la tabla de Dependencias, ni en `web/` ni en la raíz (CA1, CA2).
- [x] No se editan `minimumReleaseAge`, `minimumReleaseAgeExclude`, `strictDepBuilds`, `trustPolicy`, `blockExoticSubdeps`, `saveExact`, `engineStrict`, `packageManager` ni `engines` (CA2). `allowBuilds` no se edita por el dev; si hace falta, lo propone (D5).
- [x] Next.js no envía telemetría desde los scripts del proyecto (CA3, D4).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `cd web && pnpm run build` | compila sin errores y termina con código 0 (sección 3) |
| `GET /` en `pnpm run start` | HTML con `<html lang="es-CL">` y un `<main>` vacío, sin texto visible |
| `GET /chat` u otra ruta (sin cobertura: no hay interfaz de chat todavía) | `404` por defecto de Next.js (no aplica `no_answer`: no hay recuperación ni mensajes al usuario en este plan) |
| `make lint` con un `.tsx` mal formateado en `web/app/` | código de salida distinto de 0 (prettier) |
| `make lint` con un error de tipos en `web/app/page.tsx` | código de salida distinto de 0 (tsc) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- `web/package.json` (resultado esperado; las versiones las escribe `pnpm add` en forma exacta):
  ```json
  {
    "name": "web",
    "private": true,
    "version": "0.0.0",
    "scripts": {
      "dev": "NEXT_TELEMETRY_DISABLED=1 next dev",
      "build": "NEXT_TELEMETRY_DISABLED=1 next build",
      "start": "NEXT_TELEMETRY_DISABLED=1 next start",
      "typecheck": "tsc --noEmit",
      "format:check": "prettier --check ."
    },
    "dependencies": { "next": "X.Y.Z", "react": "X.Y.Z", "react-dom": "X.Y.Z" },
    "devDependencies": { "@types/node": "X.Y.Z", "@types/react": "X.Y.Z", "@types/react-dom": "X.Y.Z", "prettier": "X.Y.Z", "typescript": "X.Y.Z" }
  }
  ```
  JSON no admite comentarios: el vínculo `@02` de este archivo vive en la tabla de Trazabilidad.
- `web/tsconfig.json`: configuración base de Next.js con `strict: true`, `noEmit: true`, `plugins: [{"name": "next"}]`, `include: ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"]`, `exclude: ["node_modules"]`. Si `next build` reescribe el archivo (p. ej. `jsx`, `include`), se commitea la versión reescrita siempre que siga cumpliendo CA4.
- `web/app/layout.tsx` (sin `metadata`, D3):
  ```tsx
  // @02 CA5
  export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
      <html lang="es-CL">
        <body>{children}</body>
      </html>
    );
  }
  ```
- `web/app/page.tsx`:
  ```tsx
  // @02 CA5
  export default function Page() {
    return <main />;
  }
  ```
- `Makefile` (receta exacta de `lint`; la indentación es un tabulador; cada línea corre en su propia shell, por eso el segundo `cd` parte desde la raíz):
  ```make
  lint: # @01 CA5 @02 CA6
  	cd api && uv run ruff check --config pyproject.toml . ../tests && uv run ruff format --check --config pyproject.toml . ../tests
  	cd web && pnpm run format:check && pnpm run typecheck
  ```
  `test` y `eval`: sin cambios (los tests de @02 son pytest y entran por el `make test` de @01).
- `.gitignore`: agrega `web/next-env.d.ts` y `*.tsbuildinfo` (ya contiene `node_modules/` y `web/.next/`). Comentario `# @02 CA7` sobre las líneas nuevas.
- `web/.prettierignore`: líneas `.next/` y `next-env.d.ts`, con comentario `# @02 CA7`. Prettier usa su configuración por defecto (sin `.prettierrc`, D2).

### Archivos a crear / modificar
- `web/package.json` (modificar, vía `pnpm add` / `pnpm add -D` desde `web/`)
- `pnpm-lock.yaml` (crear en la raíz, generado por pnpm; no se edita a mano)
- `web/tsconfig.json` (crear)
- `web/app/layout.tsx`, `web/app/page.tsx` (crear)
- `web/.prettierignore` (crear)
- `.gitignore` (modificar)
- `Makefile` (modificar `lint`)
- `tests/test_02_web_base.py` (crear)

### Dependencias (completar o escribir "ninguna")
Versiones: la última estable que pnpm resuelva respetando `minimumReleaseAge: 4320` (3 días); queda fijada en forma exacta en `web/package.json` (`saveExact: true`) y en `pnpm-lock.yaml`. `react`/`react-dom` en la versión que exija como par la versión de `next` resuelta.
Resueltas al implementar (2026-12-01): `next` 16.4.6 · `react` 19.3.1 · `react-dom` 19.3.1 · `typescript` 7.0.2 · `@types/node` 26.6.11 · `@types/react` 19.3.3 · `@types/react-dom` 19.3.0 · `prettier` 3.10.1. `pnpm install` no bloqueó ningún script de instalación (`sharp` 0.35 usa binarios precompilados `@img/*`), así que D5 no se activó.

| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |
| `next` | la que resuelva pnpm | Framework del frontend (definido en CLAUDE.md) | Vite + React Router | MIT | No propios; sus binarios `@next/swc-*` son opcionales por plataforma. Posible dependencia opcional con script (`sharp`): ver D5 | > 3 días |
| `react` | par de `next` | Requerido por Next.js | — | MIT | No | > 3 días |
| `react-dom` | par de `next` | Requerido por Next.js | — | MIT | No | > 3 días |
| `typescript` (dev) | la que resuelva pnpm | Revisión de tipos (`pnpm run typecheck`) | JS sin tipos | Apache-2.0 | No | > 3 días |
| `@types/node` (dev) | la que resuelva pnpm | Tipos que Next.js exige con TypeScript | — | MIT | No | > 3 días |
| `@types/react` (dev) | la que resuelva pnpm | Tipos de React | — | MIT | No | > 3 días |
| `@types/react-dom` (dev) | la que resuelva pnpm | Tipos de React DOM | — | MIT | No | > 3 días |
| `prettier` (dev) | la que resuelva pnpm | Formato en `make lint` | Biome | MIT | No | > 3 días |

No se agregan ESLint ni corredor de tests JS (D1, D6): ninguno es necesario para los CA de este plan.

### Casos borde
- `pnpm install` con `strictDepBuilds: true` y `allowBuilds: {}` reporta una dependencia (directa o transitiva) con script de instalación no aprobado → el dev **se detiene**, no edita `allowBuilds` y lista el paquete y su script en el resumen; la persona decide (D5).
- Una versión publicada hace menos de 3 días → pnpm la ignora; no se edita `minimumReleaseAgeExclude`.
- Node fuera de `>=24 <25` o pnpm distinto de `12.11.2` → `engineStrict` hace fallar la instalación; no se relajan `engines`.
- `next build` reescribe `web/tsconfig.json` → se acepta y commitea si sigue cumpliendo CA4.
- `next build` genera `web/next-env.d.ts` → ignorado por git y por prettier (CA7); `tsc --noEmit` funciona aunque aún no exista, porque `include` admite patrones sin coincidencias.
- `prettier --check .` falla sobre `web/package.json` o `web/tsconfig.json` recién escritos por pnpm/Next → se corre `pnpm exec prettier --write` una vez sobre esos archivos y se commitea el resultado.
- `make lint` sin `pnpm` instalado o sin `pnpm install` previo → falla con el error de la shell; no se agrega instalador.
- CA5 (`page.tsx` con `<main />` vacío) dejará de ser cierto cuando exista la interfaz de chat: **el plan de interfaz debe retirar o reemplazar `test_02_ca5_app_shell_is_empty`** y marcar esa fila de Trazabilidad de @02 como retirada. Plan de interfaz: @17 "Pantalla de chat y textos" (borrador; sus comprobaciones de `layout.tsx` pasan a `test_17_ca12_…`).

### Fuera de alcance de este ticket
- Interfaz de chat, consumo de eventos SSE, textos al usuario y su carga desde `messages/es-CL.yaml` → sugerido `@new` "Interfaz de chat mínima".
- ESLint (`eslint-config-next`) → D1; sugerido `@new` "Lint de React/Next en web" si la persona lo quiere.
- Corredor de tests JS (Vitest, Testing Library, jsdom) → D6; entra en el primer plan que pruebe componentes.
- Dockerfile de `web/`, servicio en Compose y Caddy → sugerido `@new` "Imagen Docker del web y servicio en compose".
- Proxy o variable de entorno hacia el API (`/chat/stream`).

## 3. Verificación
- [x] Plan revisado con `/spec-reviewer @02`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona (que confirma o cambia D1–D7).
- [x] Ejecución real (complementa CA1–CA7, que solo leen archivos):
  - [ ] `pnpm install --frozen-lockfile` desde la raíz termina con código 0 en un clon limpio, sin aprobar scripts de instalación nuevos (o con la decisión de D5 aplicada por la persona).
  - [x] `cd web && pnpm run build` termina con código 0.
  - [ ] `cd web && pnpm run start` y `GET /` devuelven HTML con `<html lang="es-CL">` y `<main>` vacío (prueba manual).
  - [x] `make lint` desde la raíz termina con código 0; con un `.tsx` mal formateado temporal en `web/app/` termina con código distinto de 0; con un error de tipos temporal en `web/app/page.tsx` termina con código distinto de 0 (pruebas manuales, nada se commitea).
  - [x] `make test` desde la raíz termina con código 0 (incluye los tests de @01 y @02), sin red.
- [x] Tests escritos con `/test-writer @02` (al menos uno por CA, etiquetados `@02 CAx`) — `make test` en verde.
- [ ] `/eval-runner @02`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [x] `/code-reviewer @02` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@02]`.
- [ ] Aceptación del funcional en el ambiente beta: no aplica hasta el plan de Docker del web; se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| config | `web/package.json` | `dependencies`, `devDependencies`, `name`, `private` (JSON, sin etiqueta) | CA1 | hecho |
| config | `pnpm-lock.yaml` | archivo de bloqueo (generado, sin etiqueta) | CA1 | hecho |
| config | `pnpm-workspace.yaml`, `package.json` (raíz) | ajustes de seguridad y versión de pnpm, sin cambios | CA2 | hecho |
| config | `web/package.json` | `scripts` (JSON, sin etiqueta) | CA3 | hecho |
| config | `web/tsconfig.json` | `compilerOptions`, `include`, `exclude` (JSON, sin etiqueta) | CA4 | hecho |
| código | `web/app/layout.tsx` | `RootLayout` (`// @02 CA5`) | CA5 | hecho |
| código | `web/app/page.tsx` | `Page` (`// @02 CA5`) | CA5 | reemplazado por @17 |
| código | `Makefile` | objetivo `lint` (`# @01 CA5 @02 CA6`) | CA6 | hecho |
| config | `.gitignore` | líneas `web/next-env.d.ts`, `*.tsbuildinfo` (`# @02 CA7`) | CA7 | hecho |
| config | `web/.prettierignore` | líneas `.next/`, `next-env.d.ts` (`# @02 CA7`) | CA7 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca1_web_dependencies_pinned` | CA1 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca2_pnpm_settings_unchanged` | CA2 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca3_web_scripts` | CA3 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca4_tsconfig_strict` | CA4 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca5_app_shell_is_empty` | CA5 | retirado por @17 |
| test | `tests/test_02_web_base.py` | `test_02_ca6_make_lint_includes_web` | CA6 | hecho |
| test | `tests/test_02_web_base.py` | `test_02_ca7_ignore_files` | CA7 | hecho |

Notas:
- Los archivos JSON (`web/package.json`, `web/tsconfig.json`) y `pnpm-lock.yaml` no admiten o no llevan etiqueta `@02`: su vínculo con el plan vive en esta tabla y en los tests.
- No hay prompts, claves de mensajes ni preguntas de eval en este plan.
- `test_02_ca5_…` se retira o reemplaza en el plan de interfaz (ver Casos borde): @17 "Pantalla de chat y textos".

## 5. Preguntas abiertas
Sin preguntas bloqueantes. Las siguientes son **decisiones por defecto propuestas por spec-creator**, pendientes de confirmación por una persona al aprobar; si alguna cambia, se ajustan CA y Trazabilidad:
- D1 · Lint de código web: solo `prettier --check` + `tsc --noEmit`; sin ESLint (evita `eslint-config-next` y sus dependencias transitivas, algunas con scripts de instalación). Si la persona lo quiere aquí, se agrega un CA de configuración y su fila de Dependencias.
- D2 · Prettier: configuración por defecto, sin `.prettierrc`.
- D3 · Sin `metadata` (título de la página) en `layout.tsx`: es texto visible y debe salir de `messages/es-CL.yaml`, que llega con el plan de interfaz.
- D4 · Telemetría de Next.js desactivada con `NEXT_TELEMETRY_DISABLED=1` en los scripts `dev`, `build` y `start` (sintaxis POSIX; el desarrollo y el VPS son Linux).
- D5 · Scripts de instalación: no se aprueba ninguno. Si `pnpm install` reporta alguno (p. ej. `sharp`, dependencia opcional de `next`), el dev se detiene y lo reporta; la propuesta por defecto es que la persona lo agregue a `allowBuilds` con valor `false` (no ejecutar el script; Next.js funciona sin optimización de imágenes nativa). Claude Code no edita `allowBuilds`.
- D6 · Sin corredor de tests JS en este plan: los CA se prueban con pytest leyendo archivos (igual que @01). Vitest + Testing Library entran en el primer plan que pruebe componentes.
- D7 · Los tests de @02 viven en `tests/` (Python) y corren con el `make test` de @01; no se crea un objetivo `make test-web`.
