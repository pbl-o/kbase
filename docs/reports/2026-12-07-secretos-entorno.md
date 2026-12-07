# Secretos y entorno: revisión y propuesta por etapas (2026-12-07)

## 1. Situación actual
- **Único secreto de la Beta:** `GEMINI_API_KEY`. `bootstrap.build_components` lo lee de `os.environ` a través de `ADAPTERS`. El código nunca abre `.env` (`api/config.py`).
- **Plantilla:** `.env.example` documenta los nombres de las variables, sin valores. `.gitignore` excluye `.env` y `.env.*`, salvo `.env.example`.
- **Barreras para Claude Code:**
  1. **Hook `.claude/hooks/protect-sensitive.sh` (PreToolUse):**
     - bloquea las rutas `.env` y `.env.*` (salvo `.env.example`), `*.pem`, `*.key` y `secrets/`;
     - en Bash, bloquea los comandos que nombran `.env`;
     - impide escribir `logs/traces.jsonl` y `logs/gaps.jsonl`;
     - impide escribir `Estado: aprobado` en los planes;
     - exige el prefijo `[@NN]` en los commits.
  2. **`deny` en `.claude/settings.json`:** `Read(./.env)`, `Read(./.env.*)`, `Read(./**/secrets/**)`, `Read(./logs/traces.jsonl)`, `rm -rf`, `curl` y `wget`.
  3. **`.githooks/commit-msg`:** repite la regla de `[@NN]` para los commits hechos a mano.

## 2. Diagnóstico
- **El hook es una baranda, no un límite de seguridad.** Detecta patrones de texto, así que un comando que construye la ruta de forma indirecta lo salta: `python3 -c` con la ruta armada por partes, comillas partidas o un glob. Sirve para evitar errores honestos, no para contener a un agente adversario.
- **El límite real es que el secreto no exista en texto plano legible por el agente.** Mientras haya un `.env` en claro en el disco, cualquier proceso del usuario puede leerlo.
- **Las barreras son inconsistentes:**
  - El `deny` `Read(./.env.*)` también bloquea `.env.example`, que el hook sí permite (R-env-example).
  - No hay `deny` para `printenv` ni `env`, que mostrarían la llave si estuviera exportada en la shell de la sesión.
- **CI** (`.github/workflows/ci.yml`) no usa secretos hoy: los tests corren sin red. Eso es correcto y conviene mantenerlo.

## 3. Propuesta por etapas
Cada etapa es una spec aparte. La elección de herramienta queda como decisión abierta.

1. **Ahora (local): inyectar en la receta, no en la shell.**
   - Agregar targets `make api-dev` y `make web-dev`. La receta carga el entorno solo dentro del subproceso, por ejemplo con `set -a; . ./.env; set +a; exec uv run …`, dentro de la receta y nunca desde Claude. Así Claude puede levantar la app sin ver la llave.
   - Agregar `deny` para `Bash(printenv:*)` y `Bash(env:*)`. Permitir explícitamente la lectura de `.env.example`, o cambiar el `deny` por la ruta exacta `./.env`.
   - Documentar en `CLAUDE.md` que la app se levanta solo con esos targets.
2. **Mejor (local y equipo): archivo cifrado en el repo.**
   - Usar sops + age, o dotenvx, para versionar `.env.enc`. La llave privada vive fuera del repo (`~/.config/sops/age/keys.txt` o el llavero del sistema) y el descifrado ocurre solo dentro de la receta del Makefile.
   - Aunque el agente lea el archivo, lo que ve es texto cifrado.
3. **CI (GitHub Actions): Environments con aprobación humana.**
   - Crear los Environments `ci` y `beta`, con secretos por entorno y **required reviewers**: un job que necesita la llave queda en pausa hasta que una persona lo aprueba.
   - Los jobs de test siguen sin secretos, y solo deploy o eval usan el Environment.
4. **Automático después: OIDC hacia Secret Manager.**
   - GitHub OIDC → Workload Identity Federation de GCP → Secret Manager, donde vive la llave de Gemini y las de pago.
   - Usa tokens efímeros por job, sin llaves de larga duración guardadas en GitHub. Encaja con un proveedor de Google.

## 4. Decisiones abiertas
- La herramienta de la etapa 2: sops + age o dotenvx.
- Si la etapa 4 usa GCP Secret Manager u otro gestor, según el hosting del MVP, que también está abierto (R-hosting).
- Si el `deny` de `.env.*` se afina en `settings.json`. Lo hace una persona, porque Claude no edita los permisos de seguridad sin un plan aprobado.
