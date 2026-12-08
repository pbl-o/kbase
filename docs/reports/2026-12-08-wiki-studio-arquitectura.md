# Wiki studio: arquitectura (2026-12-08)

Informe de diseño. Describe cómo el funcional convierte un Excel en páginas de wiki, cómo se revisan y cómo llegan a la app. No es un plan aprobado: la parte que vive en este repo es la spec **@29 · contrato de la wiki** (`docs/plans/specs/beta-2-0/29-contrato-wiki.md`), y las specs del studio (W01–W04) se escriben en otra sesión dentro del repo privado de la wiki.

## 1. Resumen y alcance
- La wiki oficial vive en un repo privado aparte (`Pbd26/kbase-wiki`). Este repo solo tiene su copia local en `wiki/official/`, que no se versiona (ver `wiki/README.md`).
- El **wiki studio** es una herramienta local de ese repo privado. El funcional:
  1. arrastra o elige un Excel;
  2. lo transforma en páginas de wiki;
  3. revisa una previsualización rigurosa;
  4. pulsa **Aceptar**, que abre una rama y un PR, o **Rechazar**, que descarta todo.
- La app recibe solo la wiki terminada y mergeada, nunca el Excel ni los borradores.
- Este repo entrega el **contrato de la wiki** (@29). Es un chequeo sin red ni LLM que aplican por igual la CI del repo de la wiki, el studio antes de Aceptar y la app al recibir una wiki.
- La regla "dashboards fuera de alcance" de `CLAUDE.md` aplica a la app. La tabla de previsualización del studio es otra cosa: es parte de una herramienta de autoría del repo privado, no un dashboard de la app (ver riesgo R5).

## 2. Flujo

```mermaid
flowchart TD
  X[Excel del funcional] --> I[Ingesta aislada<br/>openpyxl read-only, sin macros, límites]
  I --> V[Validación contra la plantilla fija]
  V -- filas con error --> P
  V --> B[Borrador<br/>código: ids, frontmatter, _index.md<br/>LLM no_training: solo prosa]
  B --> C[Chequeo de contrato<br/>python -m wiki_contract]
  C --> P[Previsualización<br/>tabla + diff contra main + texto]
  P -- Rechazar --> D[Descarta el área de trabajo]
  P -- Aceptar, con 0 errores --> G[gh con la sesión del funcional<br/>rama studio/... + PR]
  G --> CI[CI wiki-ci.yml<br/>contrato, sin LLM ni secretos]
  CI --> R[Revisión y merge del dev]
  R --> M[main de kbase-wiki]
  M -- git pull con deploy key de solo lectura --> O[wiki/official/ en el VPS]
  O --> W[WikiReader] --> N[navigator] --> GW[gateway<br/>solo proveedores no_training, regla 8]
```

## 3. Estructura del repo de la wiki
| Ruta | Contenido |
| --- | --- |
| `raw/` | Excel fuente aceptados, que las páginas citan en `sources`. Nunca llegan a la app. |
| `wiki/` | Páginas `.md` y `_index.md` en la raíz. Es lo único que la app copia en `wiki/official/`. |
| `studio/` | Código del studio: ingesta, validación, borrador, previsualización y Aceptar/Rechazar. |
| `contract/` | Copia vendorizada de `wiki_contract.py` (y de lo que importa de `wiki_tools.py`) con su `CONTRACT_VERSION` y sha256 (sección 8). |
| `.github/workflows/wiki-ci.yml` | CI: solo el chequeo de contrato. |
| `CLAUDE.md`, `.claude/` | Flujo de specs propio (D3): agentes, comandos y hook copiados de este repo, con ids `@W01…`. |

- La app hace pull solo de `wiki/`. Si mañana la wiki pasa a servicio, el servicio expone solo esa carpeta.

## 4. Etapas del studio

### 4.1 Ingesta (entrada no confiable)
- El Excel se trata como entrada no confiable, igual que en @16 D4:
  - proceso aparte con `python -I`;
  - la ruta va como argumento;
  - el archivo se copia a una carpeta de trabajo propia y vacía.
- openpyxl con `load_workbook(path, read_only=True, data_only=True)`: no evalúa fórmulas y lee solo los valores guardados.
- Solo `.xlsx`. `.xlsm`, `.xls` y `.xlsb` se rechazan por extensión y por firma (zip con `[Content_Types].xml`, sin `vbaProject.bin`).
- Límites antes de abrir el archivo y mientras se lee, con valores iniciales para fijar en W02:
  - tamaño del archivo (p. ej. 5 MiB);
  - tamaño descomprimido total, como defensa contra bombas zip;
  - número de hojas;
  - filas y columnas por hoja;
  - largo de cada celda.
- Sin red durante la ingesta. Hipervínculos, comentarios, imágenes y objetos incrustados se ignoran.

### 4.2 Validación (D2)
- Plantilla fija con columnas obligatorias: `tema`, `pregunta`, `respuesta`, `fuente`, `dominio`, `acceso`. La lista exacta se define en W02.
- Cada fila mala se marca en la previsualización con hoja, fila y código de error. Ejemplos: columna faltante, celda vacía obligatoria, `acceso` fuera de `public|staff|specialist:<dominio>`, `dominio` que no es kebab-case.
- Mientras haya un error, Aceptar queda deshabilitado.

### 4.3 Borrador (D1, híbrido)
- **Código, determinista:**
  - agrupa filas en páginas (una página por `tema`);
  - genera el `id` kebab-case (`PAGE_ID_RE`);
  - arma el frontmatter: `id`, `title`, `domain`, `access`, `status: draft`, `sources`, `updated`;
  - escribe `_index.md` con el formato del contrato.
- **LLM, solo la prosa:**
  - recibe únicamente las filas de esa página;
  - redacta las secciones `##` como preguntas;
  - cita cada celda como `raw/<archivo>.xlsx#<hoja>!<fila>`;
  - marca los vacíos con `> PENDIENTE: …`.
- No inventa ids, metadatos ni páginas. Si su salida no cumple el contrato, la página queda con error y no se acepta.
- **Proveedor:** pago y `no_training` (regla 8). La llave es un secreto del repo de la wiki y nunca de este repo. El studio la usa sin mostrarla, siguiendo `docs/reports/2026-12-07-secretos-estrategia.md`.

### 4.4 Chequeo de contrato
- El studio corre la copia vendorizada de `wiki_contract` sobre el resultado: la wiki de main más las páginas nuevas.
- Sus errores aparecen en la columna "contrato" de la previsualización.

## 5. Previsualización
"Dashboard" rústico en tabla, local, sin servidor público.

| Columna | Origen |
| --- | --- |
| id, título, dominio, acceso | frontmatter generado |
| filas fuente | cantidad de filas del Excel agrupadas en la página |
| palabras | conteo sobre el cuerpo |
| PENDIENTE | cantidad de líneas `> PENDIENTE` |
| contrato | `ok` o los códigos de error de `wiki_contract` |

- Fila de **totales**: páginas, filas, palabras, PENDIENTE y errores.
- **Diff contra main** por página: nueva, modificada o sin cambios.
- Al hacer clic en una fila se ve el texto completo de la página.
- Si hay filas del Excel con error, se muestran en una tabla aparte.
- Aceptar se habilita solo con 0 errores de validación y de contrato. Los PENDIENTE no bloquean: se ven y se revisan en el PR.

## 6. Aceptar y Rechazar
- **Aceptar:**
  1. `gh auth status` verifica la sesión del propio funcional (sin tokens guardados por el studio);
  2. crea la rama `studio/<AAAA-MM-DD>-<slug>`;
  3. copia `raw/<archivo>.xlsx` y las páginas;
  4. hace el commit y abre el PR con `gh pr create`.
  - El cuerpo del PR lleva los totales de la previsualización.
  - El studio nunca hace merge.
- **Rechazar:** borra la carpeta de trabajo (copia del Excel, borradores y salida del LLM). No toca git.

## 7. CI del repo de la wiki
- `wiki-ci.yml` se dispara en `pull_request` hacia main. Tiene `permissions: contents: read` y no usa secretos ni LLM.
- Pasos:
  1. verificar el sha256 de `contract/` contra `CONTRACT_VERSION`;
  2. `python -m wiki_contract wiki/`.
- Si falla, el PR no se puede mergear (protección de rama en el repo de la wiki). El dev revisa el contenido y hace el merge.

## 8. Contrato de la wiki (@29)
- `server/wiki_contract.py`, ejecutable con `python -m wiki_contract <dir>`. Reutiliza lo que ya exige `server/wiki_tools.py`:
  - `PAGE_ID_RE`;
  - `INDEX_FILENAME`;
  - el frontmatter que parsea `WikiReader`;
  - `WikiReader.skipped`, donde cada omisión cuenta como error.
- A eso suma el frontmatter de la skill `wiki-authoring-beta` (`domain`, `access`, `sources`, `updated`) y el formato de las líneas de `_index.md` (`- <id>: <descripción>`).
- Sin dependencias nuevas: `pyyaml` ya está en `server/pyproject.toml`.
- **Sincronización:**
  - este repo es la fuente del contrato;
  - el repo de la wiki guarda una copia en `contract/` con `CONTRACT_VERSION` y su sha256;
  - cuando cambia el contrato aquí, se sube la versión y se actualiza la copia con un PR en el repo de la wiki;
  - la app puede rechazar una wiki cuyo contrato declarado no coincida (se decide en una spec futura).

## 9. Cómo obtiene la app la wiki
- **Hoy:**
  - en el VPS, `git pull` de `kbase-wiki` hacia `wiki/official/`;
  - con una **deploy key de solo lectura** propia de ese repo, distinta de cualquier llave de este;
  - después del pull se corre `python -m wiki_contract wiki/official` y se reinicia la API.
- **Más adelante:** la wiki como servicio HTTP de solo lectura (`wiki/README.md`).
- **En ejecución:** solo el servidor lee la wiki (WikiReader → navigator → gateway), con proveedores `no_training` para contenido real (regla 8; `official/` nunca es sintética, `SYNTHETIC_WIKI_DIRS`).

## 10. Decisiones
| Id | Decisión | Motivo |
| --- | --- | --- |
| D1 | Transformación híbrida: el código arma ids, frontmatter e índice; el LLM pago `no_training` redacta solo la prosa, citando la celda y marcando `> PENDIENTE`. | Lo verificable queda determinista; el LLM no puede romper el contrato sin que se note. |
| D2 | Plantilla Excel fija con columnas obligatorias; Aceptar deshabilitado hasta 0 errores. | Validación simple y mensajes precisos por fila. |
| D3 | Flujo de specs propio en el repo privado, ids `@W01…`. | No choca con los `@NN` de la app. |
| D4 | El contrato vive en este repo (@29) y se vendoriza con versión y sha256. | Una sola fuente; la CI de la wiki no necesita acceso a este repo. |
| D5 | Aceptar usa `gh` con la sesión del funcional; el studio no guarda tokens. | Nada de secretos nuevos en el studio. |
| D6 | La CI de la wiki corre solo el contrato, sin LLM ni secretos. | Barata, reproducible y segura para PR. |
| D7 | Pull con deploy key de solo lectura, después contrato y reinicio. | Mínimo privilegio en el VPS. |
| D8 | Id del contrato: **@29**, no @27. | @23–@25 ya mencionan "@27 sugerido" (límite de intentos de login) y "@28 sugerido" (vista de Admin); esas specs no se tocan. |

## 11. Riesgos
| Id | Riesgo | Mitigación |
| --- | --- | --- |
| R1 | Excel no confiable (macros, bombas zip, fórmulas, celdas enormes). | Sección 4.1: solo `.xlsx`, `read_only` + `data_only`, límites, proceso aislado con `-I`, sin red. |
| R2 | Costo del LLM. | Tope de filas por corrida; tier `fast`; estimado de tokens antes de redactar; solo se redactan las páginas nuevas o modificadas según el diff. |
| R3 | Divergencia de las copias del contrato. | `CONTRACT_VERSION` y sha256 verificados en la CI de la wiki; la app vuelve a correr el contrato después del pull. |
| R4 | Deploy key para el pull. | Llave propia, solo lectura, solo `kbase-wiki`, fuera de git y de logs (regla 12); se rota si se filtra. |
| R5 | Regla "dashboards fuera de alcance". | Aplica a la app. La tabla del studio es una herramienta del repo privado. Si alguna vez se quiere en la app, hay que detenerse y abrir un plan. |
| R6 | El LLM inventa contenido. | El prompt exige usar solo las filas entregadas; cada sección cita su celda; el dev revisa el PR; las páginas quedan `status: draft`. |

## 12. Specs
| Spec | Repo | Contenido |
| --- | --- | --- |
| @29 | este | Contrato de la wiki: `server/wiki_contract.py`, tests y `wiki/README.md`. |
| W01 | kbase-wiki | Bootstrap: `CLAUDE.md`, `.claude/`, estructura de carpetas, `wiki-ci.yml` y copia del contrato. |
| W02 | kbase-wiki | Plantilla Excel, ingesta aislada y validación. |
| W03 | kbase-wiki | Borrador: armado determinista y prosa con LLM `no_training`. |
| W04 | kbase-wiki | UI del studio: previsualización, diff, Aceptar y Rechazar. |

- Orden: @29 → W01 → W02 → W03 → W04. W01 depende de que @29 esté hecho, para vendorizar el contrato.
- Las specs W se escriben en otra sesión, dentro del repo privado.
