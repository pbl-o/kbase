# Revisión pendiente de los planes @21–@26 (2026-12-08)

Resultado de `/spec-reviewer` sobre los seis borradores de `docs/plans/specs/beta-2-0/`, guardado para las próximas revisiones. La persona decidió revisar **una spec a la vez**, empezando por @21. Nada de esto está aplicado a los planes todavía, y las respuestas a las preguntas son **recomendaciones del revisor**, no decisiones.

## Hallazgo transversal: hueco en el hook
- La regla Bash de `.env` en `.claude/hooks/protect-sensitive.sh` (sección 4) usa `(^|[\s/])\.env(\s|$|\.(?!example))`.
- Deja pasar `.env` seguido de `;`, `|`, `&`, `)`, `<`, `>` o comillas: `. ./.env;`, `cat .env|…`, `source ".env"`.
- El `deny Read(./.env)` de `settings.json` sigue bloqueando la lectura directa. Es un hueco de la baranda, no una exposición ocurrida.
- Recomendación: cerrarlo en @21 (ampliar el grupo de cierre con `[;|&)<>'"]`, agregar el hook a Archivos y Trazabilidad, y probar esas variantes).

## @21 · secretos etapa 1: cambios requeridos
- **Aplicado (2026-12-08):** todo lo de esta sección quedó en el plan @21 (aprobado), con P1–P5 decididas por la persona.
- **Bloqueante, CA5:** el plan dice que el hook bloquea `set -a; . ./.env; set +a`, y no lo hace (ver arriba).
- **Menores:**
  - si `. ./.env` falla por un valor sin comillas, la shell imprime un fragmento del valor por stderr: silenciarlo o validar antes;
  - CA5 no tiene fila de código (se resuelve con el arreglo del hook);
  - `R-uvicorn` cita `api/pyproject.toml`: corregir la ruta;
  - la propuesta `deny` debería sumar `Bash(docker inspect:*)`, `Bash(docker exec:*)`, `Bash(docker compose config:*)`, `Bash(ps:*)` y `Bash(make create-user:*)`.
- **Preguntas (recomendación):**
  - P1: negar `.env`, `.env.local`, `.env.development`, `.env.development.local`, `.env.test`, `.env.production` y `.env.production.local`;
  - P2: no fijar `KB_WIKI_DIR` en make; documentarlo en `.env.example`;
  - P3: `make api-dev` y `make web-dev` en `allow`.

## @22 · Postgres, repositorio y migraciones: cambios requeridos
- **Bloqueantes:**
  - Claude no puede editar `.env.example` (el `deny Read(./.env.*)` lo cubre). Dependencia: una persona aplica antes la propuesta de @21, o edita el archivo a mano. Igual en @23.
  - `POSTGRES_PASSWORD` se ve con `docker inspect` o `docker compose config`: declararlo como riesgo y sumar los `deny`.
- **Menores:**
  - CA8: dar la regex exacta (la regla "ni `%`" choca con los parámetros `%s`);
  - CA6: decir stdout o stderr, el separador de `applied=` y el código de salida de cada error;
  - CA3: regla de comparación del SQL (minúsculas y espacios normalizados);
  - cómo `tests_integration/` importa `tests/repo_contract.py` (sin `__init__.py`; vía `pythonpath`);
  - tamaño (~17 archivos): confirmar con la persona;
  - el informe de secretos pedía la etapa 2 (sops + age) antes de `DATABASE_URL`: la persona decide si basta la etapa 1.
- **Preguntas:** P1 `psycopg[binary]` por ahora · P2 la licencia LGPL-3.0 la decide la persona · P3 `postgres:17`, digest en la spec de contenedores · P4 emails con `strip().lower()`.

## @23 · login y sesiones: dividir
- 15 CA, ~20 archivos, una dependencia nueva y un cambio de contrato.
- Propuesta del revisor:
  - parte base: migración 0002, repos de sesión y auditoría, `auth.py` (hash, `derive_access_id`, `hash_ip`) y `build_auth` (CA1–3, CA12, CA13 parcial);
  - parte de rutas: `/v1/auth/*`, `/v1/me`, CSRF y el cambio de `/chat/stream` (CA4–11, CA14, CA15).
  - Los ids de la división están por decidir.
- **Bloqueantes:**
  - CA2 no se puede probar: definir `get` de una sesión revocada o inexistente, `touch` sobre una sesión inexistente y si `revoke` es idempotente;
  - sin el límite de intentos (sugerido aparte), falta la fila `R-login-ratelimit` y la condición "no se despliega sin esa spec";
  - el problema de `.env.example`, igual que @22.
- **Menores:** las claves nuevas de `es-CL.yaml` respetan el subconjunto de `test_17_ca3` (también @25 y @26) · los tests de `AUDIT_EVENTS` comprueban pertenencia, no igualdad · `login_failed` con `actor_id` y `target` nulos.
- **Preguntas:** P1 8 h de inactividad y 24 h de tope · P2 argon2 · P3 basta verificar `Origin` · P4 `X-Forwarded-For` solo desde loopback (se decide con el límite de intentos) · P5 varias sesiones por usuario · P6 texto genérico, lo redacta la persona.

## @24 · roles y vistas de Admin: cambios requeridos (solo menores)
- **Menores:**
  - CA10: `WikiReader.skipped` es una propiedad (`server/wiki_tools.py`), y el índice faltante se detecta capturando `WikiIndexMissing`;
  - CA4: qué pasa si `audit.record` falla durante un 403;
  - CA13: qué loguea `build_admin` cuando devuelve `None`;
  - declarar las vistas de Admin como excepción acotada a "no exponer rutas ni ids" (memoria "errores sin rutas crudas");
  - CA6 y CA7 se apoyan en código de @23: anotarlo en la tabla;
  - la capacidad "ver auditoría" del diseño §3 no tiene spec.
- **Preguntas:** P1 aceptar `/v1/admin/wiki` · P2 recorrer todo el archivo basta para la Beta · P3 excluir títulos · P4 vista de auditoría como spec aparte.

## @25 · client de login y sesión: cambios requeridos
- **Bloqueantes:**
  - el encabezado (`client/app/Header.tsx`) es hermano de `<ChatScreen>` en `page.tsx`: definir de dónde saca la sesión (por ejemplo, `SessionGate` envolviendo a los dos);
  - "llama una vez al montar" y "redirige" no se prueban sin DOM: dar aserciones de texto exactas;
  - falta la clave del texto para `invalid_input` (422).
- **Menores:**
  - citar las restricciones de `test_17` (`page.tsx` conserva `<ChatScreen texts=` y no usa `fetch(`; `ChatScreen.tsx` sin `href`, `onClick` ni `fetch(`);
  - "salir" no tiene CA;
  - la fila de RISKS está atada a CA8 sin que CA8 la mencione;
  - quedan textos en inglés en el encabezado (`aria-label`, marca);
  - Caddy en el VPS solo reenvía `/chat/stream`; `/v1/*` no tiene dueño en el despliegue;
  - la prueba manual necesita @26 (un usuario creado).
- **Preguntas:** P1 textos de la persona · P2 quitar los enlaces fijos del encabezado · P3 `/login` muestra el formulario aunque haya sesión.

## @26 · CLI de alta de usuarios: cambios requeridos
- **Bloqueante:** CA3 no tiene valor para `MIN_PASSWORD_CHARS`.
- **Menores:**
  - falta `session_secret_invalid` en `CLI_CODES` (coherencia con @23 CA13);
  - CA9 solo tiene fila de test, sin fila de código;
  - riesgo bajo de inyección con `--email "$(EMAIL)"` en make: anotarlo;
  - el caso borde de `getpass` está mal explicado: lee de `/dev/tty`, no de stdin.
- **Preguntas:** P1 12 caracteres como mínimo, sin reglas de composición (NIST 800-63B) · P2 textos en `es-CL.yaml` · P3 basta informar `audit_failed`.

## Coherencia entre planes
- Las dependencias declaradas son coherentes: @22→@21, @23→@22/@21, @24→@23, @25→@23, @26→@22/@23. En la práctica, @25 también depende de @26 para su prueba manual.
- Los nombres compartidos coinciden: `UserRepo`, `SessionRepo`, `AuditRepo.record`, `access_id`, migraciones 0001 y 0002. La semántica de `target` varía (en @24 es una ruta, en @26 un `access_id`): documentarla en un solo lugar.
- Solo @23 cambia un contrato (el acceso a `/chat/stream`), y lo declara. El SSE no cambia.
- **R-chat-401:** lo abre @23 y lo cierra @25, pero hace falta @26 para tener un usuario. Implementar @23, @26 y @25 seguidos, sin desplegar entre medio.
- Ideas sin id todavía: límite de intentos de login, vista de Admin en el client (debe heredar el test de Vitest "User no ve entradas de admin"), vista de auditoría, y el reenvío de `/v1/*` en Caddy.
