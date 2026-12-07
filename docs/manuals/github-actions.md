# Manual del pipeline de GitHub Actions

Manual vivo: se actualiza con cada spec que toque `.github/`. Explica qué corre hoy, cómo activarlo al subir el repo a GitHub y cómo hacerlo crecer sin perder las garantías actuales.

## 1. Qué corre hoy
Hay un solo workflow, `.github/workflows/ci.yml` (spec @03, con rutas ajustadas en @19). Lo que hace cada parte, y por qué:

| Parte de `ci.yml` | Qué hace | Por qué |
| --- | --- | --- |
| `on: push: branches: [main]` + `pull_request:` | Corre en cada push a `main` y en cada PR. | Ningún cambio llega a `main` sin pasar por lint y tests. |
| (no hay `pull_request_target` ni `workflow_run`) | — | Esos disparadores corren con permisos del repo base sobre código ajeno: son la vía clásica para robar secretos. |
| `permissions: contents: read` | El token del job solo puede leer. | Mínimo privilegio: aunque una dependencia maliciosa corra en CI, no puede escribir en el repo. |
| `uses: …@<SHA de 40 caracteres> # vX.Y.Z` | Cada acción está fijada por commit, no por etiqueta. | Una etiqueta (`v4`) se puede mover a código malicioso; un SHA no. |
| `persist-credentials: false` en checkout | No deja el token en `.git/config`. | Los pasos siguientes no pueden reusar el token para hacer push. |
| `enable-cache: false`, `package-manager-cache: false` | Sin caché entre corridas. | Una caché envenenada en una corrida contaminaría las siguientes. |
| `UV_PYTHON: "3.12"`, `UV_LOCKED: "1"`, versiones de node, pnpm y uv fijadas una sola vez | Toolchain reproducible. | El mismo commit da el mismo resultado hoy y en un mes. |
| `uv sync --locked` (en `server/`) · `pnpm install --frozen-lockfile` | Instala exactamente lo de `server/uv.lock` y `pnpm-lock.yaml`. | Si el lockfile no calza con los manifiestos, falla en vez de resolver versiones nuevas. |
| `make lint` → `make test` | Ruff + prettier + tsc, y luego pytest + Vitest. | Son los mismos comandos que corres en local: lo que pasa en tu máquina pasa en CI. |

Además, `pnpm-workspace.yaml` aplica políticas de cadena de suministro: `minimumReleaseAge`, `blockExoticSubdeps`, `trustPolicy`, `strictDepBuilds`, `allowBuilds: {}`. `server/pyproject.toml` aplica `exclude-newer = "3 days"`. CI hereda esas reglas porque instala con los mismos archivos.

### La baranda: `server/tests/test_03_ci_supply_chain.py`
El workflow está "congelado" por tests. `make test` falla si `ci.yml`:
- usa `pull_request_target` o `workflow_run`;
- pide permisos `write`, o menciona `secrets.`, `actions/cache`, `upload-artifact`, `wiki/`, `logs/` o `.env`;
- usa una acción sin SHA completo, o una acción distinta de `actions/checkout`, `pnpm/action-setup`, `actions/setup-node` y `astral-sh/setup-uv`;
- activa cachés, cambia el orden de `uv sync` → `pnpm install` → `make lint` → `make test`, o agrega comandos que regeneran lockfiles (`uv lock`, `pnpm add`, `--no-frozen-lockfile`…).

**Consecuencia práctica:** todo cambio a `ci.yml` es una spec con su ajuste de `test_03`. Cualquier cosa que necesite secretos (deploy, eval con modelos reales) va en **otro workflow**, nunca en `ci.yml`.

## 2. Primer push (checklist)
1. En GitHub, crea un repositorio **privado y vacío**, sin README ni `.gitignore`, para no crear un commit que choque.
2. En local, desde la raíz del repo:
   ```bash
   git remote add origin git@github.com:<tu-usuario>/<repo>.git
   git push -u origin main
   ```
3. En la pestaña **Actions**, la primera corrida de `ci` debe quedar verde: un job, `check`, de unos 2 a 4 minutos.
4. En cada clon nuevo del repo, activa el hook local de commits (rechaza mensajes sin `[@NN]`):
   ```bash
   git config core.hooksPath .githooks
   ```
5. En **Settings → Actions → General**, confirma "Workflow permissions: Read repository contents" como valor por defecto. El workflow ya lo pide, y esto lo hace explícito para workflows futuros.

## 3. Proteger `main`
En **Settings → Rules → Rulesets** (o "Branch protection rules"), crea una regla para `main`:
- **Require a pull request before merging.** Ya no hay pushes directos.
- **Require status checks to pass:** agrega el check `check`, que es el nombre del job de `ci.yml`. Aparece en la lista después de la primera corrida.
- **Block force pushes** y **Restrict deletions.**
- Opcional: **Require linear history**, que conserva un commit por spec.

Con un archivo `.github/CODEOWNERS`, los cambios en zonas sensibles piden tu revisión aunque el PR lo abra un agente:
```
/.claude/            @<tu-usuario>
/.github/            @<tu-usuario>
/docs/plans/specs/   @<tu-usuario>
/CLAUDE.md           @<tu-usuario>
```
Es el equivalente en GitHub del hook local que impide a Claude Code aprobar specs: la aprobación queda en una persona. Agregar `CODEOWNERS` es un cambio de `.github/`, así que va en su propia spec.

## 4. Uso diario
1. Crea una rama por spec: `git switch -c spec-21-<slug>`.
2. Haz commits con prefijo `[@NN]`. El hook local y `/code-reviewer @NN` lo verifican.
3. `git push -u origin spec-21-<slug>` y abre el PR. `ci` corre solo.
4. **Si falla:** abre el job → el paso en rojo → lee solo la falla. Reprodúcela en local con el mismo comando:
   ```bash
   make lint
   make test
   ```
   Si en local pasa y en CI falla, casi siempre es una de las causas de la sección 7.
5. **Re-run:** "Re-run failed jobs" solo sirve para fallas transitorias de red. Una falla determinista se arregla con un commit.
6. Haz el merge solo con `check` en verde. El mensaje del merge commit también debería llevar `[@NN]`.

## 5. Secretos en CI (sin tocar `ci.yml`)
Detalle y etapas en `docs/reports/2026-12-07-secretos-estrategia.md`. Resumen para el pipeline:
- Los **tests nunca reciben secretos.** Corren con dobles y sin red (regla 3 de `CLAUDE.md`), y `test_03` impide `secrets.` en `ci.yml`.
- Los secretos viven en **Environments** (Settings → Environments):
  - `ci`: sin secretos por ahora; queda reservado.
  - `beta`: con `GEMINI_API_KEY` y, más adelante, `DATABASE_URL` y la llave de sesiones. Lleva **Required reviewers**: tu aprobación manual antes de que el job vea los secretos.
- Un workflow aparte (por ejemplo `deploy.yml` o `eval.yml`) declara `environment: beta` en el único job que lo necesita, y se dispara con `workflow_dispatch` (botón manual) o con push a `main` después de CI.
- Los PRs que vienen de forks nunca reciben secretos: es el comportamiento por defecto de GitHub, y se mantiene al no usar `pull_request_target`.
- La etapa final es OIDC en vez de secretos guardados: el job pide un token efímero al proveedor de la nube. Depende de la decisión de hosting.

## 6. Actualizar las acciones fijadas por SHA
- Las acciones no se actualizan solas. **Propuesta**, todavía no creada porque va en su propia spec: `.github/dependabot.yml` con `package-ecosystem: github-actions`, `interval: weekly`.
- Antes de aceptar un SHA nuevo:
  1. Abre la release de la acción y confirma que el SHA corresponde a esa etiqueta (`git ls-remote https://github.com/<org>/<accion> refs/tags/vX.Y.Z`).
  2. Actualiza también el comentario `# vX.Y.Z`. `test_03` exige el formato `@<sha> # vX.Y.Z`.
  3. Corre `make test`.
- Los PRs de Dependabot no traen `[@NN]`: haz squash con un título `[@NN]` de la spec de mantenimiento, o agrúpalos en una spec periódica.

## 7. Problemas conocidos y cómo resolverlos

| Síntoma | Causa | Arreglo |
| --- | --- | --- |
| `pnpm install --frozen-lockfile` falla con "lockfile not up to date" | El importer del lockfile no calza con `pnpm-workspace.yaml` (pasó con `web:` → `client:` en @19). | Corrige la clave a mano y verifica con `pnpm install --frozen-lockfile --prefer-offline`. El diff del lockfile debe ser mínimo. |
| `--offline` falla con `ERR_PNPM_NO_OFFLINE_META` | Falta en la caché local la metadata de un paquete opcional (por ejemplo `@next/swc-linux-x64-musl`). | En local, usa `--prefer-offline`. En CI no aplica, porque CI tiene red. |
| pnpm rechaza un paquete recién publicado | `minimumReleaseAge` (3 días) en `pnpm-workspace.yaml`. | Espera el plazo. No edites `minimumReleaseAgeExclude` (regla 9): propón el cambio en una spec. |
| uv no encuentra una versión nueva | `exclude-newer = "3 days"` en `server/pyproject.toml`. | Igual que arriba; no edites `exclude-newer-package`. |
| `uv` advierte sobre `VIRTUAL_ENV` | La shell tiene activo un `.venv` viejo (por ejemplo `api/.venv`). | `deactivate` o una terminal nueva. En CI no pasa. |
| `test_03` falla tras editar `ci.yml` | El cambio rompe una de las reglas de la sección 1. | Revisa qué regla rompe. Si el cambio es deliberado, va con spec y ajuste del test. |

## 8. Próximas etapas del pipeline
Cada una es una spec propia, en orden:
1. **CODEOWNERS + reglas de `main`.** Sin código: lo de la sección 3.
2. **Dependabot para acciones**, lo de la sección 6.
3. **Build de imágenes** de `client/` y `server/` al tener Dockerfiles, en un workflow aparte, sin secretos.
4. **Deploy** con `environment: beta` y required reviewers, disparado a mano.
5. **Tests de integración con Postgres**: un job aparte con un `services: postgres` efímero, sin secretos reales (contraseña de prueba generada en el job).
6. **OIDC** hacia el gestor de secretos que corresponda al hosting elegido.
