# Plan: @27 · Límite de intentos de login
<!-- Archivo: docs/plans/specs/beta-2-0/27-limite-intentos-login.md · Plantilla v1.3 -->
Spec: @27 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-08

## 0. Contexto
- Origen: @23 (`docs/plans/specs/beta-2-0/23-login-sesiones.md`, §0 "División", §2 "IP para `ip_hash`", §Fuera de alcance y P4) separó el **límite de intentos por IP y por cuenta** como "@27 sugerido". Diseño: `docs/reports/2026-12-07-plan-sesiones-roles.md` §5.1 ("límite de intentos por IP y por cuenta") y §4 (`audit_events.ip_hash`). La revisión `docs/reports/2026-12-08-revision-specs-21-26.md` (@23, P4) recomienda confiar en `X-Forwarded-For` solo desde loopback y deja la decisión a esta spec. @24 (§Fuera de alcance) y @25 (§Fuera de alcance) también lo remiten a @27.
- Estado del código (grep `@23`, `@27` en `server/` y `client/`): **nada implementado**. Todo lo de @22/@23 que se cita aquí (`Auth`, `Auth.login`, `hash_ip`, `AUDIT_EVENTS`, `AuditRepo.record`, `build_auth`, `normalize_email`, `InMemory*Repo`, `auth_invalid_credentials`) está **planificado en @22/@23**. Sí existen hoy: `BOOTSTRAP_CODES` y `build_service` en `server/bootstrap.py`, `create_app` en `server/main.py`, el rewrite de `/chat/stream` en `client/next.config.ts` y la regex `_YAML_SUBSET_LINE` de `server/tests/test_17_chat_screen.py`.
- Depende de: **@23** (login, `Auth`, `hash_ip`, `audit_events`), @22 (`normalize_email`). Los contadores **no** viven en Postgres (ver Decisiones), así que no hay migración nueva.
- Toca contratos fijos: **ninguno**. El SSE y `POST /chat/stream` no cambian. Amplía, de forma aditiva y con valores por defecto, interfaces planificadas en @23 (`Auth.__init__`, `AUDIT_EVENTS`, `BOOTSTRAP_CODES`, respuestas de `POST /v1/auth/login`); si @23 se implementa con otras firmas, este plan se ajusta (P8).

### Decisiones propuestas (las confirma la persona)
- **D1 · Contadores en memoria del proceso.** Hoy la API corre como un solo proceso `uvicorn` (`make api-dev` planificado en @21, sin `--workers`). Un diccionario con candado (`threading.Lock`) es lo más simple, no agrega consultas a Postgres en cada login ni migración, y se prueba sin base de datos. Costo aceptado: al reiniciar la API los contadores vuelven a cero, y con más de un worker cada uno cuenta por separado. Se registra como riesgo `R-login-limiter-memory` (CA11). Postgres se justifica recién con varios procesos o réplicas.
- **D2 · IP real = "la de más a la derecha que no sea un proxy de confianza".** Si el par TCP (`request.client.host`) no está en `KB_TRUSTED_PROXIES`, se usa el par y se **ignora** `X-Forwarded-For`. Si el par es de confianza, se recorre `X-Forwarded-For` de derecha a izquierda saltando las IP de confianza; la primera que no lo es, es la del cliente. Por defecto `KB_TRUSTED_PROXIES = 127.0.0.1,::1` (loopback: el rewrite de Next en local). Funciona igual si un proxy anexa o reemplaza el encabezado.
- **D3 · Umbrales (propuesta, P1):** por cuenta 5 fallos en 15 min → bloqueo de 15 min; por IP 20 fallos en 15 min → bloqueo de 15 min. Ventana fija por clave: empieza con el primer fallo y se reinicia al vencer.
- **D4 · Respuesta al exceder:** 429 `{"error":"too_many_attempts","message":<auth_too_many_attempts>}` con `Retry-After` en segundos. Mismo cuerpo si el bloqueo es por IP o por cuenta, y si el email existe o no: el contador por cuenta se lleva igual para emails inexistentes.
- **D5 · Login correcto** reinicia solo el contador de **esa cuenta**. El de la IP **no** se reinicia; si no, quien tenga una cuenta válida podría alternar su propio login para seguir probando contra otras (P2).
- **D6 · Claves sin datos crudos:** la clave por IP es `hash_ip(SESSION_SECRET, ip)` (planificado en @23) y la clave por cuenta es `account_key(SESSION_SECRET, email)` (HMAC del email normalizado). En memoria, en `audit_events` y en los logs nunca quedan la IP ni el email.

## 1. Historia de usuario (Funcional)
- **Como** responsable del asistente
- **Quiero** que, después de varios intentos fallidos de entrar, el sistema deje de aceptar intentos por un rato, tanto para esa cuenta como para el equipo desde donde se intenta
- **Para** que nadie pueda adivinar contraseñas probando muchas veces, sin revelar si una cuenta existe

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado `resolve_client_ip(peer, forwarded_for, trusted)` con `trusted = parse_trusted_proxies("127.0.0.1,::1,10.0.0.0/8")`, cuando se llama, entonces: (a) `peer="203.0.113.7"`, `forwarded_for="198.51.100.1"` → `"203.0.113.7"` (par no confiable: se ignora el encabezado); (b) `peer="127.0.0.1"`, `forwarded_for="198.51.100.1, 10.0.0.5"` → `"198.51.100.1"`; (c) `peer="127.0.0.1"`, `forwarded_for="192.0.2.9, 198.51.100.1"` → `"198.51.100.1"` (la de más a la izquierda la pudo inventar el cliente); (d) `peer="127.0.0.1"` y `forwarded_for` `None`, `""`, solo IP de confianza, o con una entrada que no es IP (`"x"`, `"198.51.100.1:80"`) al recorrer → `"127.0.0.1"`; (e) `peer=None` → `None`; (f) `peer="testclient"` (no es IP) → `"testclient"`; (g) el resultado es la forma canónica de `ipaddress` (`"::1"` para `"0:0:0:0:0:0:0:1"`).
- [ ] CA2 · Dado `parse_trusted_proxies(value)`, cuando `value` es `None` o `""`, entonces devuelve las redes de `127.0.0.1/32` y `::1/128`; con `"127.0.0.1, 172.16.0.0/12"` devuelve esas dos redes (espacios ignorados); y con una entrada inválida (`"abc"`, `"10.0.0.0/33"`, `"127.0.0.1,,"` con elemento vacío) levanta `ValueError` sin incluir el valor en el mensaje.
- [ ] CA3 · Dado un `LoginLimiter` con reloj inyectado y los umbrales de D3, cuando se registran fallos para la misma clave de cuenta, entonces `check(account, ip)` devuelve `None` tras 4 fallos y tras el 5.º devuelve un entero `retry_after` entre 1 y 900; `record_failure` devuelve `True` solo en el fallo que inicia el bloqueo; pasados 900 s desde el inicio del bloqueo, `check` vuelve a `None` y el contador parte de cero; y 5 fallos separados por más de 15 min (ventana vencida entre medio) no bloquean.
- [ ] CA4 · Dado el mismo `LoginLimiter`, cuando una misma clave de IP acumula 20 fallos repartidos en 20 cuentas distintas dentro de 15 min, entonces `check` devuelve `retry_after` para cualquier cuenta (incluida una nueva) desde esa IP, y `None` para la misma cuenta desde otra IP que no está bloqueada; y con `ip=None` solo se aplica el límite por cuenta.
- [ ] CA5 · Dados 3 fallos de una cuenta y 3 fallos de la IP, cuando ocurre `record_success(account)`, entonces el contador de esa cuenta vuelve a cero (hacen falta otros 5 fallos para bloquearla) y el de la IP no cambia (sigue en 3).
- [ ] CA6 · Dado `POST /v1/auth/login` con `Origin` permitido y la cuenta o la IP bloqueadas, cuando llega un intento (incluso con la contraseña correcta), entonces responde 429 con cuerpo exactamente `{"error":"too_many_attempts","message":<texto de auth_too_many_attempts>}` y encabezado `Retry-After` con un entero ≥ 1; sin `Set-Cookie` de sesión; un espía cuenta **0** llamadas a `verify_password` y **0** a `UserRepo.get_by_email`; y el cuerpo es idéntico para un email existente y uno inexistente, y para bloqueo por IP o por cuenta. El orden de respuestas es: auth no disponible → 503; origen → 403; cuerpo → 422; límite → 429; credenciales → 401/200.
- [ ] CA7 · Dado el login por la ruta, cuando la respuesta es 401 `invalid_credentials` (email inexistente, contraseña incorrecta o cuenta deshabilitada), entonces se registra un fallo en la clave de la cuenta y en la de la IP, y el 6.º intento sobre esa cuenta responde 429 igual en los tres casos; cuando la respuesta es 403, 422 o 503 (`AuthUnavailable`), entonces no se registra ningún fallo.
- [ ] CA8 · Dado un login con el par `127.0.0.1` (de confianza) y `X-Forwarded-For: 198.51.100.1`, cuando se registra `login_ok` o `login_failed`, entonces `ip_hash == hash_ip(SESSION_SECRET, "198.51.100.1")` (no el hash del proxy); cuando un fallo inicia un bloqueo, se registra **una sola vez** `login_throttled` con `actor_id=None`, `target=None` e `ip_hash` del cliente, y los intentos bloqueados siguientes no agregan filas; `"login_throttled" in AUDIT_EVENTS`; y ninguna fila de auditoría, ninguna línea de log capturada (`caplog`) ni ninguna clave interna del limitador contiene el email, la IP en claro ni la contraseña.
- [ ] CA9 · Dado un `LoginLimiter` con `max_keys=100`, cuando se registran fallos para 250 claves distintas, entonces el número de claves guardadas nunca supera 100; primero se descartan las claves con ventana y bloqueo vencidos y, si aún no alcanza, las de actualización más antigua; y una clave bloqueada que siga dentro de su bloqueo se descarta solo si todas las demás también están bloqueadas.
- [ ] CA10 · Dado `build_auth(env, ...)` (planificado en @23), cuando el entorno es válido, entonces el `Auth` devuelto tiene `limiter` no nulo y `trusted_proxies` igual a `parse_trusted_proxies(env.get("KB_TRUSTED_PROXIES"))`; cuando `KB_TRUSTED_PROXIES` es inválido, devuelve `None` y registra solo `bootstrap_failed code=trusted_proxies_invalid` (sin el valor); cuando falta o está vacía la clave `auth_too_many_attempts`, devuelve `None` con `code=messages_invalid`; y `"trusted_proxies_invalid" in BOOTSTRAP_CODES`. Un `Auth` construido sin `limiter` (como en los tests de @23) no limita, y los tests de @23 pasan sin cambios.
- [ ] CA11 · Dados `server/messages/es-CL.yaml`, `docs/manuals/api.md` y `docs/RISKS.md`, cuando se leen, entonces `auth_too_many_attempts` es texto no vacío, su línea anterior empieza con `# @27 CA6` y cumple `_YAML_SUBSET_LINE` de `test_17`; `api.md` documenta el 429 de `POST /v1/auth/login`, `Retry-After`, `KB_TRUSTED_PROXIES` y `trusted_proxies_invalid`, y §8 deja de decir que no hay ningún límite (precisa que el chat sigue sin límite por IP); `RISKS.md` tiene la fila `R-login-limiter-memory` con estado `abierto`; y `make test` pasa con 0 skipped.

### Qué NO debe ocurrir ni revelarse
- [ ] Que el 429 (cuerpo, encabezados o tiempo de respuesta por verificación argon2) distinga si el email existe o si el bloqueo es por IP o por cuenta.
- [ ] Que un intento bloqueado llegue a verificar la contraseña o a consultar el repositorio (si no, el bloqueo no frena la adivinanza).
- [ ] Que la IP en claro, el email o la contraseña queden en memoria como clave, en `audit_events`, en logs o en trazas.
- [ ] Que un `X-Forwarded-For` enviado por un cliente que no pasa por un proxy de confianza cambie la IP usada.
- [ ] Que el límite se decida en el client: el client solo muestra el mensaje.
- [ ] Que cambie `POST /chat/stream` o el SSE.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| 1.º a 5.º login con contraseña incorrecta para la misma cuenta | 401 `invalid_credentials` (mismo cuerpo de @23) |
| 6.º intento, contraseña correcta, dentro de 15 min | 429 `{"error":"too_many_attempts","message":"<auth_too_many_attempts>"}` + `Retry-After` |
| 6.º intento con un email que **no** existe tras 5 fallos | el mismo 429 |
| 21 intentos fallidos desde una IP sobre cuentas distintas | desde el 21.º, 429 para cualquier cuenta desde esa IP |
| Cliente directo (sin proxy de confianza) envía `X-Forwarded-For: 1.2.3.4` | se usa la IP del par; el encabezado se ignora |
| Cuerpo mal formado con la IP bloqueada | 422 `invalid_login` (el cuerpo se valida antes del límite) |
| Caso "sin cobertura" | no aplica: esta spec no toca el chat; una pregunta sin cobertura sigue dando `no_answer` por `POST /chat/stream` como en @23 |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```text
POST /v1/auth/login   (además de lo de @23)
  429 {"error":"too_many_attempts","message": str}   + Retry-After: <int segundos ≥ 1>
```
```python
# server/ratelimit.py (nuevo, @27)
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
DEFAULT_TRUSTED_PROXIES = "127.0.0.1,::1"                          # D2
ACCOUNT_MAX_FAILURES = 5; IP_MAX_FAILURES = 20                     # D3 / P1
FAILURE_WINDOW = timedelta(minutes=15); BLOCK_DURATION = timedelta(minutes=15)
MAX_TRACKED_KEYS = 10_000                                          # CA9 (propuesta)
def parse_trusted_proxies(value: str | None) -> tuple[IPNetwork, ...]          # CA2
def resolve_client_ip(peer: str | None, forwarded_for: str | None,
                      trusted: tuple[IPNetwork, ...]) -> str | None            # CA1
class LoginLimiter:                                                          # CA3–CA5, CA9
    def __init__(self, *, now=None, account_max=ACCOUNT_MAX_FAILURES, ip_max=IP_MAX_FAILURES,
                 window=FAILURE_WINDOW, block=BLOCK_DURATION, max_keys=MAX_TRACKED_KEYS) -> None
    def check(self, account: str, ip: str | None) -> int | None        # retry_after (s, ceil) o None
    def record_failure(self, account: str, ip: str | None) -> bool     # True si inicia un bloqueo
    def record_success(self, account: str) -> None                      # solo la cuenta (D5)

# server/auth.py (amplía lo planificado en @23)
def account_key(secret: str, email: str) -> str   # hmac-sha256("acct:"+normalize_email(email)) hex[:32]
class LoginThrottled(Exception):
    retry_after: int
class Auth:
    def __init__(self, ..., limiter: LoginLimiter | None = None,
                 trusted_proxies: tuple[IPNetwork, ...] = <parse_trusted_proxies(None)>,
                 too_many_attempts_message: str = "") -> None
    # login(...) de @23: misma firma y retorno; levanta LoginThrottled antes de tocar repos
    def client_ip(self, request: Request) -> str | None   # resolve_client_ip(peer, XFF unidos con ",", trusted)

# server/repos.py: AUDIT_EVENTS agrega "login_throttled"
# server/bootstrap.py: BOOTSTRAP_CODES agrega "trusted_proxies_invalid"; build_auth lee KB_TRUSTED_PROXIES
```
- Flujo de `Auth.login(email, password, previous_token=..., ip=...)`:
  1. `acct = account_key(secret, email)`, `ipk = hash_ip(secret, ip)`.
  2. Si `limiter` y `limiter.check(acct, ipk)` → `raise LoginThrottled(retry_after)`. No se llama `get_by_email` ni `verify_password`.
  3. Flujo de @23.
  4. Si el resultado es `None` (credenciales inválidas): `limiter.record_failure(acct, ipk)`; si devuelve `True`, `audit.record("login_throttled", actor_id=None, target=None, ip_hash=ipk)`.
  5. Si es correcto: `limiter.record_success(acct)`.
  6. `AuthUnavailable` no registra fallo.
- La ruta `POST /v1/auth/login` pasa `ip=auth.client_ip(request)` (también `POST /v1/auth/logout`, para que `ip_hash` sea coherente). Captura `LoginThrottled` y responde 429 con `auth.too_many_attempts_message`.
- `X-Forwarded-For` repetido: se unen todos los valores con `","` en el orden recibido (`request.headers.getlist`).
- `Retry-After` = `ceil` del máximo entre el resto del bloqueo de la cuenta y el de la IP, con mínimo 1.

### Archivos a crear / modificar
- `server/ratelimit.py` (nuevo)
- `server/auth.py` (`account_key`, `LoginThrottled`, `Auth.client_ip`, parámetros nuevos de `Auth`, pasos 2, 4 y 5 en `login`)
- `server/main.py` (429 en `POST /v1/auth/login`; `ip` resuelta en login y logout)
- `server/bootstrap.py` (`build_auth`: `KB_TRUSTED_PROXIES`, `LoginLimiter()`, clave `auth_too_many_attempts`; `BOOTSTRAP_CODES`)
- `server/repos.py` (`AUDIT_EVENTS`)
- `server/messages/es-CL.yaml` (`auth_too_many_attempts`)
- `server/tests/test_27_login_limiter.py` (nuevo)
- `docs/manuals/api.md`, `docs/RISKS.md`. `.env.example` (`KB_TRUSTED_PROXIES=` sin valor) **lo edita una persona**, porque Claude no puede leerlo (revisión 2026-12-08, @22).
- **Tamaño:** mediano. Solo backend, 5 archivos de código, sin migración ni dependencia. Cabe en 1 sesión.

### Dependencias (completar o escribir "ninguna")
ninguna (`ipaddress`, `hmac`, `hashlib`, `math`, `threading` y `datetime` son de la biblioteca estándar).

### Casos borde
- **uvicorn y `--proxy-headers`:** uvicorn trae `proxy_headers` activo y confía por defecto en `127.0.0.1` (`FORWARDED_ALLOW_IPS`), así que puede reescribir `request.client.host` con `X-Forwarded-For` antes de que llegue a la app (verificar en la versión que resuelva `uv run --with uvicorn`). Si ya lo reescribió, el par queda como una IP no confiable y `resolve_client_ip` la devuelve tal cual: el resultado es el mismo. P5 propone fijar `--forwarded-allow-ips` explícitamente en la spec de contenedores.
- **Docker en el VPS:** el par visto por la API será la IP del contenedor de Caddy o de Next en la red de Compose, no loopback. Si `KB_TRUSTED_PROXIES` no incluye esa red, todas las peticiones cuentan como una sola IP y el límite por IP bloquearía a todos juntos (P4).
- **Tests de ruta:** `TestClient` usa el par `"testclient"` (no es IP). Para CA8, el test fija el par con `TestClient(app, client=("127.0.0.1", 50000))`. Si la versión de Starlette del lock no acepta `client=`, se usa un middleware de test que reescribe `scope["client"]`.
- **Concurrencia:** las rutas síncronas corren en el pool de hilos. `check` y `record_*` toman el mismo `threading.Lock`. Dos intentos simultáneos pueden pasar ambos el `check` antes del 5.º fallo: se acepta un exceso de a lo más los intentos en vuelo.
- **Reloj que retrocede:** con `now` inyectado, un bloqueo nunca dura más que `BLOCK_DURATION` desde su inicio registrado; si `now` es anterior al inicio, se considera vigente.
- **Bloqueo por cuenta como molestia:** un tercero puede bloquear la cuenta de otra persona fallando 5 veces. Dura 15 min y no revela nada; se acepta en la Beta (P3).
- **Reinicio de la API:** los contadores se pierden (D1, `R-login-limiter-memory`).

### Fuera de alcance de este ticket
- Límite por IP en `POST /chat/stream` u otras rutas; CAPTCHA; avisos por email; desbloqueo manual por el Admin; vista de `login_throttled` (vista de auditoría, sin id).
- Contadores en Postgres o compartidos entre workers.
- Config de Caddy, Compose y flags de uvicorn (spec de contenedores o despliegue).
- Manejo del 429 en el client (@25 lo trata como `unavailable`, P6).

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @27`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] @23 implementado (y @22) antes de empezar.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @27` (al menos uno por CA, etiquetados `@27 CAx`) — `make test` en verde, 0 skipped, sin red ni base de datos.
- [ ] `/eval-runner @27`: **no obligatorio** (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `/code-reviewer @27` sin hallazgos bloqueantes.
- [ ] Prueba manual (persona): con `make api-dev` + `make web-dev`, 6 logins fallidos por `curl` con `Origin` permitido: el 6.º da 429 con `Retry-After`. Verificar qué `X-Forwarded-For` envía el rewrite de Next (P7).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@27]`.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/ratelimit.py` | `resolve_client_ip()` | CA1 | planificado |
| código | `server/ratelimit.py` | `parse_trusted_proxies()`, `DEFAULT_TRUSTED_PROXIES` | CA2 | planificado |
| código | `server/ratelimit.py` | `LoginLimiter.check()`, `record_failure()`, constantes de umbral | CA3, CA4 | planificado |
| código | `server/ratelimit.py` | `LoginLimiter.record_success()` | CA5 | planificado |
| código | `server/ratelimit.py` | poda en `LoginLimiter` (`max_keys`) | CA9 | planificado |
| código | `server/auth.py` | `account_key()`, `LoginThrottled`, pasos 2/4/5 de `Auth.login()` | CA6, CA7, CA8 | planificado |
| código | `server/auth.py` | `Auth.client_ip()`, parámetros `limiter`, `trusted_proxies`, `too_many_attempts_message` | CA8, CA10 | planificado |
| endpoint | `server/main.py` | `POST /v1/auth/login` (429, `Retry-After`, `ip` resuelta) | CA6, CA7, CA8 | planificado |
| endpoint | `server/main.py` | `POST /v1/auth/logout` (`ip` resuelta) | CA8 | planificado |
| código | `server/repos.py` | `AUDIT_EVENTS` + `login_throttled` | CA8 | planificado |
| código | `server/bootstrap.py` | `build_auth()` (`KB_TRUSTED_PROXIES`, `LoginLimiter`), `BOOTSTRAP_CODES` + `trusted_proxies_invalid` | CA10 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `auth_too_many_attempts` (`# @27 CA6`) | CA6, CA11 | planificado |
| doc | `docs/manuals/api.md` | 429, `Retry-After`, `KB_TRUSTED_PROXIES`, `trusted_proxies_invalid`, §8, §9 | CA11 | planificado |
| doc | `docs/RISKS.md` | fila `R-login-limiter-memory` | CA11 | planificado |
| doc | `.env.example` | `KB_TRUSTED_PROXIES=` (lo edita una persona) | CA10 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca1_resolve_client_ip_rightmost_untrusted` | CA1 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca2_parse_trusted_proxies` | CA2 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca3_account_threshold_window_and_block` | CA3 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca4_ip_threshold_across_accounts` | CA4 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca5_success_resets_account_only` | CA5 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca6_login_429_without_verify_or_repo` | CA6 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca7_only_invalid_credentials_count` | CA7 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca8_ip_hash_real_client_and_throttled_once` | CA8 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca9_limiter_memory_bounded` | CA9 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca10_build_auth_limiter_and_codes` | CA10 | planificado |
| test | `server/tests/test_27_login_limiter.py` | `test_27_ca11_message_key_docs_and_risk` | CA11 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: ¿se confirman los umbrales de D3 (5 fallos por cuenta y 20 por IP en 15 min, bloqueo de 15 min) y `MAX_TRACKED_KEYS = 10_000`? Son propuesta del plan, no dato del diseño.]
- [PREGUNTA P2: ¿se confirma que un login correcto reinicia solo el contador de la cuenta y no el de la IP (D5)?]
- [PREGUNTA P3: ¿se acepta que un tercero pueda bloquear por 15 min la cuenta de otra persona? La alternativa es contar por par (cuenta, IP), que es más débil frente a ataques desde muchas IP.]
- [PREGUNTA P4 (responde @23 P4): ¿se confirma confiar en `X-Forwarded-For` solo desde `KB_TRUSTED_PROXIES` (por defecto loopback)? En el VPS, ¿qué red de Compose usarán Caddy y Next? Se fija en la spec de despliegue, que hoy no existe (`deploy/` vacío).]
- [PREGUNTA P5: ¿la spec de contenedores fija `--forwarded-allow-ips` de uvicorn con el mismo valor que `KB_TRUSTED_PROXIES`, o lo desactiva con `--no-proxy-headers` para que solo decida la app?]
- [PREGUNTA P6: texto de `auth_too_many_attempts` (lo redacta el dueño de la KB; genérico, sin decir si la cuenta existe). Además, @25 CA4 trata un 429 como `unavailable` y mostraría `login_unavailable`, no este texto: ¿se ajusta @25 (o una spec nueva del client) para mostrar el `message` del 429? Este plan no modifica @25.]
- [PREGUNTA P7: ¿el rewrite de Next hacia `KB_API_URL` agrega `X-Forwarded-For` con la IP del navegador? Si no, en local todos los logins cuentan como `127.0.0.1` (sin efecto en el VPS si Caddy va directo a la API). Se verifica en la prueba manual.]
- [PREGUNTA P8 (sobre @23, sin modificarlo): este plan agrega a `Auth.__init__` los parámetros `limiter`, `trusted_proxies` y `too_many_attempts_message`, y a `Auth` el método `client_ip`; la ruta de login captura `LoginThrottled`. ¿@23 prefiere dejar ese punto de extensión ya previsto? Además, la revisión de @23 pide la fila `R-login-ratelimit` y la condición "no se despliega sin @27": si @23 la crea, ¿@27 la pasa a `cerrado` en vez de abrir `R-login-limiter-memory` aparte?]
