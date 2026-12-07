# Estrategia de secretos: usar sin ver (2026-12-07)

Sigue a `2026-12-07-secretos-entorno.md`. Decisión de la persona: los agentes (Claude Code) **pueden usar** los secretos (levantar la app, correr jobs) **pero nunca ver** sus valores. Este documento baja esa decisión a etapas concretas; cada etapa será una spec en `docs/plans/specs/beta-2-0/`.

## 1. Modelo de amenazas
- **Qué protegemos:**
  - hoy, `GEMINI_API_KEY`;
  - con las sesiones (Beta 2.0), `DATABASE_URL` (con su contraseña) y la llave de firma de sesiones;
  - después, las llaves de proveedores pagos.
- **De qué:**
  1. Que un agente lea o imprima un valor y termine en el chat, en un log o en un commit.
  2. Que un secreto quede en git, en texto plano o en el historial.
  3. Que CI exponga secretos a código no confiable (PRs de forks, dependencias comprometidas).
- **Qué hay hoy:**
  - el hook `.claude/hooks/protect-sensitive.sh` bloquea rutas y comandos que **nombran** `.env`;
  - el `deny` de `.claude/settings.json` bloquea `Read(./.env)` y `Read(./.env.*)`;
  - el código solo lee `os.environ` (`server/config.py`, `server/bootstrap.py`) y nunca abre `.env`.
- **Límite real:** el hook es una baranda, no una frontera. Detecta texto, así que una ruta armada de forma indirecta (un script, un glob, `/proc/<pid>/environ`) lo salta. La única frontera sólida es que **no exista un secreto en texto plano que el proceso del agente pueda leer**.
- **Qué necesitan los agentes:**
  - levantar la API y el client para probar;
  - correr tests, que nunca usan secretos (regla 3);
  - nunca imprimir valores.

## 2. Etapas

### Etapa 1: inyección dentro de la receta (ahora, sin herramientas nuevas)
1. **Targets de make** (propuesta para el `Makefile`; va en su propia spec):
   ```make
   api-dev: # carga el entorno solo dentro de esta receta
   	@set -a; . ./.env; set +a; cd server && exec uv run --with uvicorn uvicorn main:app --port 8000
   web-dev:
   	cd client && pnpm dev
   ```
   - El agente corre `make api-dev`. El comando que ve no nombra `.env` y los valores solo existen en el proceso hijo.
   - Mientras `uvicorn` no sea dependencia (R-uvicorn), queda `--with uvicorn`. La spec de contenedores lo vuelve dependencia.
2. **Endurecer `settings.json`** (lo aplica una persona, como en @19):
   - `deny`: `Bash(printenv:*)`, `Bash(env)`, `Bash(env:*)`, `Bash(set)`, `Bash(export -p)`, `Read(/proc/**)`, `Bash(cat /proc/*:*)`;
   - cambiar `Read(./.env.*)` por reglas exactas (`Read(./.env.local)`, `Read(./.env.production)`…) para que `.env.example` se pueda leer (cierra R-env-example).
3. **El hook se mantiene** como baranda. Ya bloquea los comandos que nombran `.env`.
4. **Limitación:** `.env` sigue en texto plano en el disco. La etapa 1 reduce los accidentes, pero no detiene un intento deliberado.

### Etapa 2: `.env` cifrado en git con sops + age (recomendada a continuación)
- **Qué es:**
  - `sops` cifra los valores de un archivo con una llave `age`;
  - el archivo cifrado (`.env.enc`) **sí** va en git, así que el historial y la revisión de cambios funcionan;
  - la llave privada vive fuera del repo (`~/.config/sops/age/keys.txt`).
- **Uso:**
  ```make
  api-dev:
  	@sops exec-env .env.enc 'cd server && exec uv run --with uvicorn uvicorn main:app --port 8000'
  ```
  - `sops exec-env` descifra en memoria y pasa los valores **solo** al proceso hijo, sin escribir nada en el disco.
- **Para que el agente use sin ver** (lo aplica una persona en `settings.json`):
  - `deny Bash(sops:*)` (el agente solo llega a sops a través de `make`);
  - `deny Read(~/.config/sops/**)`.
- **Rotación:**
  1. Generar un valor nuevo en el proveedor.
  2. `sops .env.enc`, que lo edita cifrado.
  3. Hacer commit `[@NN]`.
  4. Revocar el valor viejo.
- **Si se filtra la llave age:** generar una llave nueva, recifrar con `sops updatekeys` y rotar **todos** los valores. Asumir que los viejos están comprometidos.
- **Alternativa equivalente:** `dotenvx`, que cifra `.env` y usa `dotenvx run -- <cmd>`. Elegir una sola; sops + age es más neutral y sirve también para archivos YAML o JSON.
- **Dependencias:** son binarios de sistema, no paquetes del proyecto. Su instalación se documenta en la spec y no toca `pyproject.toml` ni `package.json`.

### Etapa 3: CI con GitHub Environments
Detalle operativo en `docs/manuals/github-actions.md` §5.
- `ci.yml` **nunca** recibe secretos: `test_03` lo impide.
- Los secretos viven en Environments: `beta` con **required reviewers**, es decir, la persona aprueba cada job que los usa.
- Solo los workflows aparte (`deploy.yml`, `eval.yml`) declaran `environment: beta`, y se disparan a mano.
- No se usa `pull_request_target`; los PRs de forks no reciben secretos.
- GitHub oculta los valores en los logs, pero eso no reemplaza la regla de no imprimirlos.

### Etapa 4: OIDC y gestor de secretos (automático)
- El job de GitHub pide un token **efímero** al proveedor de la nube mediante OIDC, y con él lee los secretos del gestor. No quedan llaves de larga duración en GitHub.
- Opciones, sin elegir todavía (depende del hosting, R-hosting):
  - **GCP Secret Manager** con Workload Identity Federation, que encaja con la llave de Gemini;
  - **Doppler** o **1Password Secrets Automation**, neutrales respecto del proveedor de nube;
  - el gestor del hosting elegido (por ejemplo, Render o un VPS con sops).
- En local se puede usar el mismo gestor (`doppler run -- make …`) o seguir con sops (etapa 2).

## 3. Lado de la app (vale para todas las etapas)
- `server/config.py` y `server/bootstrap.py` siguen leyendo **solo** `os.environ`. Nunca se agrega un parser de `.env` al código.
- Los errores de arranque llevan solo el código (`BOOTSTRAP_CODES`), nunca el valor ni la ruta (memoria "errores sin rutas crudas").
- Los secretos nuevos de la Beta 2.0 siguen el mismo camino:
  - `DATABASE_URL`;
  - `SESSION_SECRET`, la llave de firma de cookies;
  - la contraseña inicial del Admin, que **no** es un secreto de entorno: se pide por prompt al crear el Admin.
- Los tests usan valores falsos generados en el test, nunca un `.env`.

## 4. Comparación

| Etapa | Esfuerzo | Seguridad frente a lectura del agente | Experiencia del agente | Bloquea |
| --- | --- | --- | --- | --- |
| 1. Inyección en receta + `deny` | Bajo | Media (baranda; el texto plano sigue en el disco) | Corre `make api-dev` | Nada |
| 2. sops + age | Medio | Alta (en el disco solo hay texto cifrado) | Igual que la etapa 1 | Instalar sops y age; crear la llave |
| 3. Environments + reviewers | Bajo, al subir a GitHub | Alta en CI | No aplica (CI) | Tener el repo en GitHub |
| 4. OIDC + gestor | Medio-alto | Muy alta (sin llaves de larga duración) | `make` sigue igual | Decisión de hosting |

**Orden propuesto:** etapa 1 junto con la primera spec de la Beta 2.0. La etapa 2, antes de agregar `DATABASE_URL` y `SESSION_SECRET`. La etapa 3, al subir a GitHub. La etapa 4, después de decidir el hosting.

## 5. Pendientes que resuelve una persona
- Revisar `.env.example` por rutas previas a @19 (R-env-stale).
- Aplicar los cambios de `settings.json` de las etapas 1 y 2 cuando lleguen sus specs.
- Elegir entre sops + age y dotenvx para la etapa 2.
