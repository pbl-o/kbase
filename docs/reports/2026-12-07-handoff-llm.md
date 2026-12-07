# Informe de traspaso al diseñador del plan (2026-12-07)

Es para el LLM que diseñó el plan original (`../extras/KB_Assistant_Master_Document_EN.pdf`, secciones 1, 1.1 y 1.2) y sirve para rediseñar los pasos siguientes. Las rutas son las del repo actual, tras @19.

Para el detalle:
- **Cómo funciona hoy:** `docs/reports/2026-12-07-beta-estado.md` y `docs/manuals/api.md`.
- **Secretos:** `docs/reports/2026-12-07-secretos-entorno.md`.
- **Riesgos:** `docs/RISKS.md`.

## 1. Estructura actual
```
client/   Next.js: página de chat con stream SSE y chips de cita
server/   FastAPI y recursos compartidos: chains.yaml, prompts/, messages/, eval/, logs/, tests/ (pytest y wiki sintética)
wiki/     unidad aparte: demo/ (ficticia), demo-source/, official/ (local, no versionada), README.md
docs/     plans/{METAREADME.md, _TEMPLATE.md, specs/NN-*.md} · reports/ · RISKS.md
deploy/   vacío
```
Hay un commit por spec en git, de `[@00]` a `[@19]`, sin push. Corren 625 tests de pytest y 92 de Vitest, sin red.

## 2. Plan original frente a lo hecho, spec por spec

| Spec | Qué entregó | Relación con el maestro |
| --- | --- | --- |
| @01 | Base del API (FastAPI, uv, ruff, pytest) | Base de `api/main.py`. `uvicorn` quedó para el plan de Docker. |
| @02 | Base web (Next.js, pnpm, prettier, tsc) | Base de `web/`. |
| @03 | CI y cadena de suministro (acciones fijadas por hash, lockfiles congelados, edad mínima de paquetes) | Va más allá del maestro: endurece la cadena de suministro. |
| @04 | Configuración `KB_*`, catálogo `messages/es-CL.yaml` y `FakeGateway` | Textos al usuario centralizados. Riesgos R1–R3 diferidos por decisión de la persona. |
| @05 | Gateway con cadena de respaldo y `RESTART` | Coincide con el maestro (falla por 429, 5xx y timeout). Sin circuit breaker ni timeouts por capas. |
| @06 | Lectura de la wiki: índice, listado y páginas | Herramientas `read_index` y `read_page`. No existe `grep`. |
| @07 | Harness de evaluación (`make eval CHAIN= SPEC=`) | Listo, pero `eval/questions.jsonl` está vacío. |
| @08 | Navegador en 2 pasos: select y assess | **Se desvía** del bucle de herramientas del maestro (8 lecturas, 6 turnos). Es más barato y predecible. |
| @09 | Logs de vacíos y trazas (solo metadatos) | Coincide, pero `provider` queda en `None` y no se registran tokens. |
| @10 | Decisión de cobertura en código y mensaje "sin respuesta" | Coincide (regla 4). El texto final sigue provisorio. |
| @11 | Respuesta con citas `[[p:id]]` validadas | Coincide. Es más estricto: toda cita debe ser a una página leída. |
| @12 | `POST /chat/stream` SSE | Coincide en el contrato. **No tiene tests propios** (`test_12_chat_stream.py` está planificado y no existe, R-12-tests). Faltan el rate limit por IP y el tope de largo de la Beta: solo hay un tope de 1000 caracteres. |
| @13 | Lógica del chat web: stream, estado, citas | Coincide. |
| @14 | Adaptador Gemini y cadena `beta_free` | **Decisión nueva:** el free tier se declara `no_training: false` de forma honesta, y la cadena es un toggle de la misma lógica de @05. |
| @15 | Armado real del servicio y guard de la regla 8 | Con una cadena que entrena, la app solo arranca sobre una wiki sintética. |
| @16 | Wiki demo ficticia (razas de perros) | **Decisión nueva:** permite probar la Beta sin exponer contenido real. |
| @17 | Pantalla de chat y textos | Coincide (una página, sin cuentas ni historial). |
| @18 | Planes en `docs/plans/specs/` y hook con `SPECS_DIR` | Ordena la capa meta. |
| @19 | Reestructura en `client/`, `server/` y `wiki/` | Prepara la wiki como unidad separada (en el maestro, `wiki/` era una copia de kb-repo dentro del monorepo). |

### Decisiones de la persona que modificaron el plan (memoria del proyecto)
- **2026-12-01, prioridad a la demo funcional:** primero una experiencia básica que el funcional pueda probar. Los riesgos R1–R3 de @04 quedan diferidos.
- **2026-12-01, modelos referenciales:** nombres y proveedores en `chains.yaml` son marcadores. La elección real se hace cerca de las pruebas. Las evals se corren por spec, solo cuando haya una prueba manual mínima.
- **2026-12-02, errores saneados:** no se exponen rutas ni códigos crudos; siempre se muestran mensajes prefabricados.
- **2026-12-02, toggle `beta_free` (@14) frente a `dev` (@05):** misma lógica de gateway, distinta configuración. Hay que pasar a `dev` antes de usar la wiki real.
- **2026-12-02 y 03, pendientes juntados para una revisión general con eval:**
  - textos provisorios;
  - fusionar `no_answer` con `no_answer_placeholder`;
  - las preguntas de eval de @10, @11 y @12;
  - corregir la skill `citation-guard`.
- **2026-12-07, decisiones de este cierre:**
  - un commit por spec;
  - wiki como unidad aparte;
  - la wiki por defecto sigue siendo la fixture (D-a);
  - `wiki/official` fuera de git (D-b);
  - división en @18 y @19 (D-c);
  - los permisos de `settings.json` los cambia una persona (D-d);
  - CA12 se verificó con `--prefer-offline`.

## 3. Brechas frente a la salida de la Beta (maestro §1.1)

| Criterio o pieza del maestro | Estado | Brecha |
| --- | --- | --- |
| Set de eval de ≥100 preguntas reales con páginas esperadas | ❌ | `server/eval/questions.jsonl` vacío. Faltan testers y una wiki con contenido real. |
| Cero respuestas con contenido fuera de las páginas citadas | ⚠️ | Hay validación de citas en código, pero no un muestreo del funcional. |
| Log de vacíos revisado con especialistas | ❌ | No hay testers todavía. |
| Comparación de modelos gratis y pagos | ❌ | La cadena `dev` no tiene adaptador real. |
| Puerta de acceso, HTTPS, rate limit por IP | ❌ | `deploy/` vacío; no hay Caddy ni Compose. |
| Proveedor que respondió, en las trazas | ❌ | `provider=None` (R-trace-provider). |
| Ollama de último recurso | ❌ | No hay adaptador. |
| Deploy (GitHub Action o script) y snapshots | ❌ | No hay remoto ni pipeline de deploy. |
| Wiki oficial con contenido | ❌ | `kb-repo` casi vacío (solo índice y glosario). |

## 4. Decisiones abiertas para el diseñador
1. **Hosting del MVP:** VPS + Docker Compose + Caddy (lo que el maestro propone para la Beta) o Vercel + Render + Postgres (lo que propone para el MVP). No está decidido y bloquea los pasos 5 a 8 de la hoja de ruta.
2. **Herramienta de secretos:** sops + age o dotenvx (etapa 2 de `2026-12-07-secretos-entorno.md`), y qué gestor usar para el OIDC.
3. **Contrato HTTP del servicio wiki** (@20): endpoints y si el manifiesto declara `synthetic`, lo que reemplazaría la regla por ruta de `SYNTHETIC_WIKI_DIRS`.
4. **Cuándo pasar de `beta_free` a `dev`:** requiere elegir proveedores pagos con `no_training: true` y tener contenido real.
5. **Navegador:** mantener select + assess o volver al bucle de herramientas del maestro, según lo que muestre el set de eval.

## 5. Hoja de ruta propuesta
> **Actualización (2026-12-07, más tarde):** la persona reordenó la hoja de ruta y abrió la **Beta 2.0**.
> - Specs en `docs/plans/specs/beta-2-0/`, desde @20.
> - Postgres ya, sesiones con Admin y User, secretos "usar sin ver".
> - Orden vigente: GitHub + Actions y secretos (etapas 1–3) → @20 cambio de etapa en `CLAUDE.md` → sesiones y roles (@21–@26) → wiki como servicio (próximo id libre) → refactor, contenedores y endurecimiento → registro.
> - Detalle en `docs/reports/2026-12-07-plan-sesiones-roles.md`, `docs/reports/2026-12-07-secretos-estrategia.md` y `docs/manuals/github-actions.md`.
> - La lista de abajo queda como la propuesta original.

Cada paso va con su propia spec `@NN`, aprobada por una persona.
1. **@20 Wiki como servicio:**
   - Protocolo `WikiSource` en el server: sistema de archivos hoy, cliente HTTP después.
   - Servidor de wiki de solo lectura (`GET /index`, `/pages`, `/pages/{id}`, manifiesto).
   - El guard de la regla 8 pasa a leer el manifiesto.
2. **GitHub y Actions:** subir el repo, con el CI actual más Environments y secretos con required reviewers.
3. **Repos separados:** `git subtree split -P wiki` lleva `wiki/` a su propio repo, que la app consume por URL.
4. **Refactor de la API y toggle gratis/pago:**
   - proveedor, modelo y tokens en las trazas;
   - timeouts por capas;
   - circuit breaker y pacing por cuota;
   - tests de `POST /chat/stream` (R-12-tests);
   - failover pago verificado con un proveedor simulado y llaves falsas (tests de contrato, sin llamadas reales).
5. **Contenedores y CI de imágenes:** Dockerfiles de client, server y wiki, compose, y `uvicorn` como dependencia (R-uvicorn).
6. **Endurecimiento:**
   - FastAPI: CORS, límites de body, rate limit por IP, cabeceras.
   - Caddy: TLS, puerta de acceso, cabeceras, SSE sin buffering.
7. **Sesiones de usuario.**
8. **Registro y acceso.**

Los pasos 7 y 8 son del MVP y la Beta los deja fuera de alcance (`CLAUDE.md`, "Fuera de alcance en la Beta"). Antes hay que cerrar la Beta y pasar `CLAUDE.md` a la etapa MVP con su propio plan. Además dependen de la decisión de hosting y de Postgres, lo que es **bloqueante** para el diseñador.
