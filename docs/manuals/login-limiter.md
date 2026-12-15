# Manual: límite de intentos de login
<!-- @28 CA12 -->

Manual vivo. Explica cómo usar de forma segura el límite de intentos de `POST /v1/auth/login` (@28): qué protege, cómo se configura, cómo se decide la IP real detrás de proxies, qué controles no se deben tocar, los casos borde y una guía paso a paso para la prueba manual.

Todas las direcciones de este manual son de ejemplo: loopback (`127.0.0.1`, `::1`), los rangos reservados para documentación (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`, `2001:db8::/32`) y bloques privados genéricos (`10.0.0.0/8`, `172.16.0.0/12`). El VPS aparece solo como referencia de arquitectura: este manual no describe la infraestructura real.

## 1. Qué hace y qué no hace

**Qué hace**
- Cuenta los logins fallidos (401 `invalid_credentials`) con dos contadores:
  - **por cuenta:** 5 fallos en 15 minutos bloquean esa cuenta por 15 minutos;
  - **por IP:** 20 fallos en 15 minutos, aunque sean contra cuentas distintas, bloquean esa IP por 15 minutos.
- La ventana es fija: empieza con el primer fallo y se reinicia al vencer.
- Mientras hay bloqueo, la API responde **429** con cuerpo `{"error":"too_many_attempts","message":"Hubo demasiados intentos. Espera unos minutos y vuelve a intentarlo."}` y el encabezado `Retry-After` (segundos que faltan, mínimo 1). No verifica la contraseña ni consulta la base: el bloqueo frena de verdad la adivinanza.
- La respuesta bloqueada es la misma si el email existe o no y si el bloqueo es por cuenta o por IP. Solo cambia el valor de `Retry-After`.
- Un login correcto deja en cero el contador de **esa cuenta**. El de la IP no se reinicia: así nadie puede "limpiar" su IP entrando con una cuenta propia.
- Cuando un fallo inicia un bloqueo se registra una sola fila `login_throttled` en `audit_events` (con `ip_hash`, sin email).

**Qué no hace**
- No limita el chat (`POST /chat/stream`): ahí solo existe el tope de 1000 caracteres por pregunta.
- No guarda los contadores en Postgres: viven en la memoria del proceso y se pierden al reiniciar la API (`R-login-limiter-memory`).
- No tiene CAPTCHA, avisos por email ni desbloqueo manual por el Admin.
- El client (@27) todavía no muestra un aviso propio: ante un 429 muestra el texto de "no disponible, intenta en unos minutos" (`login_unavailable`).

## 2. Configuración

| Variable | Qué es | Valor por defecto |
| --- | --- | --- |
| `KB_TRUSTED_PROXIES` | IP o redes (CIDR) de los proxies de confianza, separadas por coma. Solo si la conexión llega desde una de ellas se lee `X-Forwarded-For`. | `127.0.0.1,::1` (sin valor o vacía) |

- Va en `.env` como el resto de las variables; en `.env.example` aparece sin valor.
- Formato aceptado: IPv4 o IPv6 sueltas (`127.0.0.1`, `::1`) o redes con su dirección base (`10.0.0.0/8`, `172.16.0.0/12`, `2001:db8::/32`).
- Formato rechazado: redes con bits de host (`192.0.2.1/24`), corchetes (`[::1]`), zonas (`fe80::1%eth0`), IPv4 escritas como IPv6 (`::ffff:127.0.0.1`: se escribe `127.0.0.1`) o entradas vacías (`127.0.0.1,,`).
- Si una entrada es inválida, `build_auth` no arma la autenticación y el log dice `bootstrap_failed code=trusted_proxies_invalid` (sin mostrar el valor). Todas las rutas de sesión responden 503 `auth_unavailable` hasta corregirla.
- El texto del 429 sale de la clave `auth_too_many_attempts` de `server/messages/es-CL.yaml`. Si falta o está vacía, el arranque falla con `messages_invalid`.
- Los umbrales (5, 20, 15 minutos y el tope de 10 000 claves en memoria) son constantes de `server/ratelimit.py`; cambiarlos requiere una spec.
- **uvicorn:** trae `proxy_headers` activo y confía por defecto en loopback, así que puede reescribir la IP de la conexión con `X-Forwarded-For` antes de que llegue a la app. Para que la IP la decida un solo lugar (la app), la recomendación para la spec de despliegue es levantar uvicorn con `--no-proxy-headers`. @28 no cambia `make api-dev`.

## 3. Proxies e IP real

El navegador casi nunca habla directo con la API. En local pasa por el rewrite de Next; en la arquitectura de referencia del VPS pasaría por Caddy:

```text
navegador (203.0.113.7)
   │
   ▼
proxy (por ejemplo Caddy)   agrega  X-Forwarded-For: 203.0.113.7
   │  la conexión TCP llega desde la IP del proxy
   ▼
API (FastAPI)  ──►  ¿la conexión viene de KB_TRUSTED_PROXIES?
                     sí → lee X-Forwarded-For de derecha a izquierda
                     no → usa la IP de la conexión e ignora el encabezado
```

**El rewrite de Next no agrega ese encabezado** (revisado el 2026-12-15 con Next 16.4.6: solo manda `x-forwarded-host`). Si Next es el único proxy delante de la API:
- todos los visitantes cuentan como la IP de Next, es decir, comparten un solo contador de IP;
- por cómo funciona el rewrite, un `X-Forwarded-For` escrito por el visitante llegaría a la API sin cambios y, como Next es de confianza, la API le creería. Eso permitiría esquivar el límite por IP; el límite por cuenta sigue vigente.

En local no importa, porque hay un solo equipo. Fuera de local, `/v1/*` debe llegar a la API por un proxy que escriba `X-Forwarded-For` él mismo y descarte el que traiga el visitante.

Regla (D2): la IP del cliente es **la de más a la derecha en `X-Forwarded-For` que no sea un proxy de confianza**.

| Conexión desde | `X-Forwarded-For` | IP que usa la API | Por qué |
| --- | --- | --- | --- |
| `203.0.113.7` (no confiable) | `198.51.100.1` | `203.0.113.7` | Cualquiera puede escribir el encabezado: se ignora. |
| `127.0.0.1` (confiable) | `198.51.100.1, 192.0.2.5` | `198.51.100.1` | `192.0.2.5` es un proxy de confianza (si `192.0.2.0/24` está en la lista) y se salta. |
| `127.0.0.1` | `203.0.113.9, 198.51.100.1` | `198.51.100.1` | Lo de la izquierda lo pudo inventar el cliente. |
| `127.0.0.1` | `x, 198.51.100.1` | `198.51.100.1` | La basura de la izquierda nunca se lee. |
| `127.0.0.1` | `198.51.100.1:80` | `127.0.0.1` | Entrada mal formada: se corta el recorrido y se usa la conexión. |

**Riesgo principal (`R-login-trusted-proxies`).** Si la API ve como origen a un proxy que **no** está en `KB_TRUSTED_PROXIES` (por ejemplo, el contenedor de Caddy en una red de Docker), todas las peticiones cuentan como la IP de ese proxy: 20 fallos de cualquier persona bloquean a todos por 15 minutos. Lo mismo pasa si el proxy de confianza manda un `X-Forwarded-For` mal formado. Antes de desplegar fuera de local, la spec de despliegue debe:
1. agregar la red de los contenedores a `KB_TRUSTED_PROXIES` (por ejemplo `KB_TRUSTED_PROXIES` con `127.0.0.1,::1,172.16.0.0/12`, usando la red real solo en `.env`, nunca en este manual);
2. levantar uvicorn con `--no-proxy-headers`;
3. comprobar que el proxy envía la IP del cliente sola, sin puerto ni corchetes, y que descarta el `X-Forwarded-For` que traiga el visitante;
4. no dejar a Next como único proxy delante de `/v1/*`.

## 4. Controles que no se deben desactivar

- **Revisar el límite antes de la contraseña.** El 429 se decide antes de consultar la base y de llamar a argon2. Si se movieran, el bloqueo no frenaría nada y el tiempo de respuesta revelaría si el email existe.
- **Un solo cuerpo de 429.** No agregar al 429 detalles como "bloqueado por IP" o "la cuenta existe".
- **Contar emails inexistentes.** El contador por cuenta también corre para emails que no existen; si no, la diferencia entre 401 y 429 revelaría qué cuentas hay.
- **No confiar en `X-Forwarded-For` de cualquiera.** No agregar `0.0.0.0` ni redes amplias "para que funcione": con eso cualquier cliente elige su IP y esquiva el límite por IP.
- **Sin datos crudos.** Las claves del limitador son HMAC (`account_key` y `hash_ip` con `SESSION_SECRET`). Ni la memoria, ni `audit_events`, ni los logs guardan el email, la IP en claro o la contraseña. No agregar logs que los impriman.
- **La decisión vive en el servidor.** El client solo muestra un aviso; nunca decide si bloquear (regla 10 de `CLAUDE.md`).
- **Un solo proceso.** Con varios workers cada uno cuenta por separado y el límite efectivo se multiplica (`R-login-limiter-memory`).

## 5. Casos borde

- **Reinicio de la API:** los contadores vuelven a cero. Sirve para destrabar una prueba en local, pero también borra un bloqueo legítimo.
- **Bloqueo por un tercero:** quien conozca un email puede fallar 5 veces y bloquear esa cuenta por 15 minutos. No revela nada y se aceptó para la Beta.
- **IPv4 escrita como IPv6:** `::ffff:127.0.0.1` se trata como `127.0.0.1`, para que un mismo equipo no tenga dos contadores.
- **IPv6 con zona:** `fe80::1%eth0` se trata como "no es IP": en `X-Forwarded-For` corta el recorrido; como conexión se usa tal cual; en `KB_TRUSTED_PROXIES` es inválida.
- **Encabezado mal formado:** puertos, corchetes, entradas vacías o texto que no es IP cortan el recorrido y se usa la IP de la conexión.
- **Varios encabezados `X-Forwarded-For`:** se unen con coma en el orden recibido y se leen como uno solo.
- **Varios workers o réplicas:** cada proceso tiene sus propios contadores (ver §4).
- **Intentos simultáneos:** dos intentos que llegan juntos pueden pasar ambos antes del 5.º fallo; el exceso es como mucho el número de intentos en vuelo.
- **Base de datos caída:** si falla la consulta del usuario, el intento no cuenta (503). Si la contraseña ya resultó incorrecta y lo que falla es la escritura de auditoría, el fallo sí cuenta.
- **Memoria acotada:** como máximo 10 000 claves (cuenta e IP juntas). Primero se descartan las vencidas, después las que llevan más tiempo sin uso; una clave bloqueada se descarta solo si todas las demás también lo están. Una avalancha de claves nuevas puede sacar el contador de una cuenta que aún no llega al bloqueo (las bloqueadas se conservan), y con el tope lleno cada clave nueva recorre la tabla: costo bajo, aceptado en la Beta.
- **IPv6 por dirección, no por prefijo:** cada dirección IPv6 es una clave distinta. Quien controle un bloque IPv6 completo (por ejemplo un /64) puede repartir sus intentos y esquivar el límite por IP; el límite por cuenta sigue frenándolo (`R-login-ipv6-prefix`).

## 6. Prueba manual paso a paso

Requisitos: `.env` completo, Postgres local arriba (`make db-up`) y un usuario de prueba creado con `make create-user EMAIL=ana@example.com ROLE=user` (contraseña de prueba, nunca una real). En otra terminal, `make api-dev`.

En los comandos, `$PW` es la contraseña de prueba de ese usuario; defínela en la terminal sin dejarla en el historial (por ejemplo, `read -rs PW`).

**Paso 1: 5 fallos dan 401.**
```bash
for i in 1 2 3 4 5; do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/v1/auth/login \
    -H "Origin: http://localhost:3000" -H "Content-Type: application/json" \
    -d '{"email":"ana@example.com","password":"clave-incorrecta"}'
done
```
Esperado: cinco líneas `401`.

**Paso 2: el 6.º intento, aun con la contraseña correcta, da 429.**
```bash
curl -s -i -X POST http://localhost:8000/v1/auth/login \
  -H "Origin: http://localhost:3000" -H "Content-Type: application/json" \
  -d "{\"email\":\"ana@example.com\",\"password\":\"$PW\"}"
```
Esperado: `HTTP/1.1 429`, un encabezado `Retry-After` con un número entre 1 y 900, el cuerpo `{"error":"too_many_attempts","message":"Hubo demasiados intentos. Espera unos minutos y vuelve a intentarlo."}` y **sin** `set-cookie`.

**Paso 3: un email inexistente recibe el mismo trato.** Repite los pasos 1 y 2 con `nadie@example.com`. Esperado: cinco 401 y luego el mismo 429 (mismo cuerpo; solo cambia el número de `Retry-After`).

**Paso 4: el orden de respuestas se mantiene.** Con `curl`, Postman o Thunder Client: `POST http://localhost:8000/v1/auth/login`, encabezados `Content-Type: application/json` y `Origin: http://localhost:3000`. Con la cuenta todavía bloqueada:

| Caso | Cambio | Esperado |
| --- | --- | --- |
| a | Cuerpo de texto `x` (no es JSON) | 422 `{"error":"invalid_login"}` |
| b | Cuerpo válido, sin el encabezado `Origin` | 403 `{"error":"csrf_rejected"}` |
| c | Cuerpo válido y con `Origin` | 429 `too_many_attempts` (401 o 200 si ya pasaron los 15 minutos) |

**Paso 5: volver a cero.** En la terminal de `make api-dev`, Ctrl+C y otra vez `make api-dev`. Postgres y el client siguen arriba; no uses `make db-reset`, que borra los usuarios. El login con la contraseña correcta debe dar 200.

**Paso 6: límite por IP con un proxy de confianza.** `curl` se conecta desde `127.0.0.1`, que es de confianza, así que la API toma la IP de `X-Forwarded-For`. Con 20 emails distintos y `X-Forwarded-For: 198.51.100.1`:
```bash
for i in $(seq 1 20); do
  curl -s -o /dev/null -w "%{http_code} " -X POST http://localhost:8000/v1/auth/login \
    -H "Origin: http://localhost:3000" -H "Content-Type: application/json" \
    -H "X-Forwarded-For: 198.51.100.1" \
    -d "{\"email\":\"prueba$i@example.com\",\"password\":\"clave-incorrecta\"}"
done; echo
```
Esperado: veinte `401`. El intento 21 con `X-Forwarded-For: 198.51.100.1` (cualquier email, incluso `ana@example.com` con la contraseña correcta) da 429. El mismo login con `X-Forwarded-For: 198.51.100.2` da 200, porque es otra IP. Reinicia la API al terminar.

**Paso 7: el encabezado se ignora si la conexión no es de confianza.** Detén la API y levántala sin la reescritura de uvicorn y con una lista que no incluya loopback:
```bash
cd server && KB_TRUSTED_PROXIES=192.0.2.1 uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000 --no-proxy-headers
```
Repite el paso 6. Esperado: el intento 21 da 429 también con `X-Forwarded-For: 198.51.100.2`, porque ahora la API usa la IP de la conexión (`127.0.0.1`) y no el encabezado. Sin `--no-proxy-headers`, uvicorn reescribiría la IP antes de la app y el resultado no mostraría la regla. Vuelve a `make api-dev` al terminar.

**Paso 8: revisar qué `X-Forwarded-For` manda el rewrite de Next (P7).** Sirve para detectar si una versión nueva de Next cambia lo descrito en §3. No usa contraseñas:
1. Detén `make web-dev`. En una terminal: `nc -l 127.0.0.1 8001` (ocupa el lugar de la API y muestra la petición que llegue).
2. En otra: `cd client && KB_API_URL=http://127.0.0.1:8001 pnpm dev`.
3. En una tercera: `curl --max-time 5 http://localhost:3000/v1/me`. Termina con error de tiempo de espera, porque `nc` no responde: es lo esperado.
4. En la terminal de `nc`, mira los encabezados. Esperado con Next 16.4.6: aparece `x-forwarded-host` y **no** aparece `x-forwarded-for`. Si aparece, revisa que traiga una IP sola, sin puerto ni corchetes, y actualiza §3 y `R-login-trusted-proxies`. No copies la línea `cookie:` si la petición vino del navegador.
5. Detén `nc` y el client, y vuelve a `make web-dev`.

**Paso 9: auditoría sin datos crudos (opcional).** Usa el comando `psql` de `docs/manuals/api.md` §3 (Postgres local) y cambia `'\dt'` por esta consulta:
```sql
select at, event, target, ip_hash from audit_events order by id desc limit 30
```
Esperado: filas `login_failed` y una `login_throttled` por cada bloqueo, con `ip_hash` (32 caracteres hexadecimales) y sin email ni IP en claro.

## 7. Diagnóstico de problemas frecuentes

| Síntoma | Causa probable | Qué hacer |
| --- | --- | --- |
| Todas las rutas de sesión dan 503 `auth_unavailable` y el log dice `bootstrap_failed code=trusted_proxies_invalid` | Una entrada de `KB_TRUSTED_PROXIES` es inválida. | Corrígela según §2 o deja la variable vacía. |
| El log dice `bootstrap_failed code=messages_invalid` | Falta o está vacía `auth_too_many_attempts` (o `auth_invalid_credentials`) en `server/messages/es-CL.yaml`. | Restaura la clave; `make test` señala el archivo. |
| Muchos usuarios reciben 429 a la vez | Todos cuentan como una sola IP: el proxy no está en `KB_TRUSTED_PROXIES` o manda un `X-Forwarded-For` mal formado (`R-login-trusted-proxies`). | Revisa la lista y el encabezado (§3 y paso 8). Reiniciar la API destraba, pero no corrige la causa. |
| Una cuenta queda bloqueada sin que su dueño haya fallado | Un tercero falló 5 veces con ese email. | Esperar `Retry-After` (como máximo 15 minutos). Si se repite, revisar `audit_events` por `ip_hash`. |
| Tras reiniciar, una cuenta bloqueada vuelve a aceptar intentos | Los contadores viven en memoria (`R-login-limiter-memory`). | Es lo esperado en la Beta. |
| El client muestra "no disponible" en vez del aviso de demasiados intentos | El client de @27 trata todo 429 como `login_unavailable`. | Es lo esperado; el aviso propio va en una spec de client posterior. |
| En la prueba del paso 7 el encabezado no se ignora | uvicorn reescribió la IP antes de la app. | Levanta la API con `--no-proxy-headers`, como indica el paso 7. |
| La prueba del paso 6 no bloquea a los 20 fallos | Se reinició la API entre medio, o algunos intentos dieron 422/403 (esos no cuentan). | Revisa que los veinte den 401 y que la API no se haya reiniciado. |
