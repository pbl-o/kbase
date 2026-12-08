# Plan: @26 · CLI de alta de usuarios (`create-user --role admin|user`)
<!-- Archivo: docs/plans/specs/beta-2-0/26-cli-alta-usuarios.md · Plantilla v1.3 -->
Spec: @26 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-07

## 0. Contexto
- No hay registro abierto ni gestión de usuarios por API en esta etapa. El primer Admin y el User de prueba los crea una persona desde la terminal (`docs/reports/2026-12-07-plan-sesiones-roles.md` §7), con la contraseña pedida por prompt. La contraseña inicial del Admin **no** es un secreto de entorno (`docs/reports/2026-12-07-secretos-estrategia.md` §3).
- Depende de: @22 (`UserRepo`, `PostgresUserRepo`, `DATABASE_URL`), @23 (`hash_password`, `AuditRepo`, `derive_access_id`, `SESSION_SECRET`). El diseño §12 indicaba solo @22; el evento de auditoría y el hash argon2id vienen de @23. · Toca contratos fijos: ninguno.

## 1. Historia de usuario (Funcional)
- **Como** persona responsable del despliegue
- **Quiero** crear el primer Admin y un User de prueba con un comando que me pida la contraseña sin mostrarla
- **Para** poder entrar a la Beta sin que existan contraseñas por defecto ni contraseñas escritas en archivos, comandos o el historial de la terminal

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado el parser de `server/admin_cli.py`, cuando se inspecciona, entonces tiene el subcomando `create-user` con `--email` (obligatorio) y `--role` (obligatorio, `choices = ("admin", "user")`), usa `allow_abbrev=False`, y ninguna opción ni subcomando contiene `pass`, `pwd` o `secret`; `create-user --email a@b.test --role admin --password x` termina con exit 2 sin pedir contraseña ni tocar repositorios; un `--role` fuera de `admin|user` también da exit 2.
- [ ] CA2 · Dado `main(argv, ...)` con `prompt` e `isatty` inyectados, cuando `isatty()` es falso (stdin redirigido desde archivo o tubería), entonces termina con exit 2, imprime solo `create_user_failed code=tty_required` y no llama a `prompt` ni a repositorios.
- [ ] CA3 · Dado un TTY, cuando se ejecuta `create-user`, entonces pide la contraseña dos veces con `prompt` (textos `cli_password_prompt` y `cli_password_confirm_prompt` de `server/messages/es-CL.yaml`); si no coinciden, exit 1 con `code=password_mismatch`; si tiene menos de `MIN_PASSWORD_CHARS` o más de 1024 caracteres, exit 1 con `code=password_length`; y variables de entorno como `KB_ADMIN_PASSWORD`, `PASSWORD` o `ADMIN_PASSWORD` definidas en `env` no se leen (el prompt se llama igual y se usa solo su valor).
- [ ] CA4 · Dados datos válidos y los dobles en memoria, cuando se crea un usuario, entonces `UserRepo.create` recibe el email normalizado, un hash que empieza con `$argon2id$` y `roles == {"<rol>"}`; se registra `user_created` con `actor_id=None`, `target = derive_access_id(SESSION_SECRET, user.id)` e `ip_hash=None`; `AUDIT_EVENTS` incluye `user_created`; sale con exit 0 e imprime exactamente `user_created access_id=<access_id> role=<rol>`.
- [ ] CA5 · Dado un email ya registrado (sin distinguir mayúsculas), cuando se ejecuta, entonces exit 1 con `code=email_taken` y no se registra auditoría; dado un email sin `@` o de más de 254 caracteres, exit 2 con `code=invalid_email` antes de pedir contraseña.
- [ ] CA6 · Dado cualquier camino (éxito o error), cuando se captura stdout, stderr y los logs, entonces no aparecen la contraseña, el hash, el email, `DATABASE_URL` ni `SESSION_SECRET` (el test usa valores falsos con marcas únicas y busca las marcas).
- [ ] CA7 · Dado `env` sin `DATABASE_URL` o sin `SESSION_SECRET`, cuando se ejecuta, entonces exit 2 con `code=missing_database_url` o `code=missing_session_secret`, antes de pedir contraseña; y si la base no responde, exit 1 con `code=database_unavailable`.
- [ ] CA8 · Dado el `Makefile`, cuando se lee el objetivo `create-user`, entonces su cabecera lleva `# @26 CA8`; su receta comprueba `EMAIL` y `ROLE` (si faltan, `uso: make create-user EMAIL=<email> ROLE=admin|user` y exit 2), sigue el patrón de entorno de @21 y termina en `cd server && exec uv run python -m admin_cli create-user --email "$(EMAIL)" --role "$(ROLE)"`; no menciona `PASSWORD`; `.PHONY` lo incluye y `ENV_TARGETS` de `test_21` se amplía.
- [ ] CA9 · Dado el repo, cuando se buscan credenciales por defecto, entonces `server/migrations/*.sql` no tiene `INSERT INTO users` ni `INSERT INTO user_roles`, `deploy/compose.yaml` y el `Makefile` no definen usuarios ni contraseñas de la app, y ningún test crea usuarios fuera de los dobles en memoria o del esquema temporal de `make test-integration`.
- [ ] CA10 · Dado `docs/manuals/api.md`, cuando se lee, entonces explica cómo crear el primer Admin y el User de prueba con `make create-user`, y la fila de la CLI en §9 dice `@26`.

### Qué NO debe ocurrir ni revelarse
- [ ] Contraseña por argumento, variable de entorno, archivo, tubería o eco en pantalla.
- [ ] Usuarios o contraseñas por defecto en migraciones, compose, Makefile, fixtures o documentación.
- [ ] Email, hash o contraseña en la salida, en logs o en `audit_events`.
- [ ] Que la CLI cree un rol fuera de `admin|user` o asigne más de un rol por llamada.
- [ ] Que un agente ejecute `make create-user` (lo corre una persona, porque requiere TTY).

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `make create-user EMAIL=admin@example.test ROLE=admin`, contraseña válida dos veces | `user_created access_id=<32 hex> role=admin`, exit 0 |
| Mismo email otra vez | `create_user_failed code=email_taken`, exit 1 |
| `... --password x` | error de argparse, exit 2, sin prompt |
| `echo clave \| python -m admin_cli create-user ...` | `create_user_failed code=tty_required`, exit 2 |
| Contraseñas distintas | `create_user_failed code=password_mismatch`, exit 1 |
| Caso "sin cobertura" (no aplica: la CLI no toca el chat, `retrieve` ni `no_answer`) | — |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# server/admin_cli.py  (@26)
MIN_PASSWORD_CHARS: int        # P1
MAX_PASSWORD_CHARS = 1024      # = auth.MAX_PASSWORD_CHARS
CLI_CODES = ("tty_required", "password_mismatch", "password_length", "email_taken", "invalid_email",
             "missing_database_url", "missing_session_secret", "database_unavailable", "audit_failed")
def build_parser() -> argparse.ArgumentParser
def main(argv: Sequence[str] | None = None, *,
         env: Mapping[str, str] | None = None,
         prompt: Callable[[str], str] = getpass.getpass,
         isatty: Callable[[], bool] = sys.stdin.isatty,
         users: UserRepo | None = None, audit: AuditRepo | None = None,
         out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int
```
- Salidas: éxito `user_created access_id=<id> role=<rol>` en stdout; error `create_user_failed code=<código>` en stderr.
- `server/repos.py`: `AUDIT_EVENTS` agrega `user_created`.
- `server/messages/es-CL.yaml`: `cli_password_prompt`, `cli_password_confirm_prompt` (`# @26 CA3`); ver P2.
- `Makefile`:
  ```make
  create-user: # @26 CA8
  	@test -n "$(EMAIL)" -a -n "$(ROLE)" || (echo "uso: make create-user EMAIL=<email> ROLE=admin|user" && exit 2)
  	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
  	@set -a; . ./.env; set +a; cd server && exec uv run python -m admin_cli create-user --email "$(EMAIL)" --role "$(ROLE)"
  ```

### Archivos a crear / modificar
- `server/admin_cli.py` (nuevo) · `server/repos.py` (`AUDIT_EVENTS`)
- `server/messages/es-CL.yaml` (2 claves)
- `Makefile` (`create-user`, `.PHONY`) · `server/tests/test_21_secrets_stage1.py` (`ENV_TARGETS`)
- `server/tests/test_26_admin_cli.py` (nuevo)
- `docs/manuals/api.md`

### Dependencias (completar o escribir "ninguna")
ninguna (`argparse` y `getpass` son de la biblioteca estándar; `argon2-cffi` y `psycopg` ya vienen de @23 y @22).

### Casos borde
- El usuario se crea pero el registro de auditoría falla → exit 1 con `code=audit_failed`; el usuario queda creado (no hay borrado en `UserRepo`). Se documenta; ver P3.
- `getpass` sin terminal real emite una advertencia y lee de stdin: por eso se exige `isatty()` antes de llamar al prompt.
- Ctrl+C durante el prompt → exit 130 sin traza ni datos.
- Email con mayúsculas o espacios → se normaliza (`normalize_email` de @22) antes de buscar duplicados.
- `make create-user` sin TTY (por ejemplo, desde un agente) → `tty_required`.

### Fuera de alcance de este ticket
- Deshabilitar, borrar o cambiar la contraseña de usuarios; varios roles por usuario; gestión por API o UI.
- Registro abierto y recuperación de contraseña.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @26`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @26` (al menos uno por CA, etiquetados `@26 CAx`) — `make test` en verde, sin red ni base de datos.
- [ ] `/eval-runner @26`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @26` sin hallazgos bloqueantes.
- [ ] Prueba manual (persona): `make create-user` crea un Admin y un User en la base local; ambos entran por `/v1/auth/login` (@23).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@26]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/admin_cli.py` | `build_parser()` | CA1 | planificado |
| código | `server/admin_cli.py` | `main()` (TTY, prompt, validaciones) | CA2, CA3, CA5, CA7 | planificado |
| código | `server/admin_cli.py` | `main()` (alta y auditoría), `CLI_CODES` | CA4, CA6 | planificado |
| código | `server/repos.py` | `AUDIT_EVENTS` + `user_created` | CA4 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `cli_password_prompt`, `cli_password_confirm_prompt` (`# @26 CA3`) | CA3 | planificado |
| código | `Makefile` | objetivo `create-user` | CA8 | planificado |
| doc | `docs/manuals/api.md` | alta del primer Admin, §9 | CA10 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca1_parser_has_no_password_option` | CA1 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca2_requires_tty` | CA2 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca3_prompt_twice_ignores_env` | CA3 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca4_creates_user_and_audit_event` | CA4 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca5_duplicate_and_invalid_email` | CA5 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca6_no_secrets_in_output` | CA6 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca7_missing_env_and_db_down` | CA7 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca8_make_create_user_target` | CA8 | planificado |
| test | `server/tests/test_21_secrets_stage1.py` | `ENV_TARGETS` ampliado | CA8 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca9_no_default_credentials` | CA9 | planificado |
| test | `server/tests/test_26_admin_cli.py` | `test_26_ca10_manual_documents_cli` | CA10 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: largo mínimo de contraseña (`MIN_PASSWORD_CHARS`) y si hay otras reglas (no se inventan aquí).]
- [PREGUNTA P2: ¿los textos del prompt de la CLI van en `server/messages/es-CL.yaml` (plan) aunque los lea quien opera la terminal y no quien usa el chat? Textos a redactar por el dueño de la KB.]
- [PREGUNTA P3: si falla el registro de auditoría después de crear el usuario, ¿basta con informar `audit_failed`, o se quiere crear usuario y evento en una sola transacción (cambia la interfaz de los repositorios de @22/@23)?]
