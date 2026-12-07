# Plan: @06 · Herramientas de lectura de la wiki (índice, listado y lectura de páginas)
<!-- Archivo: docs/plans/06-wiki-read-tools.md · Plantilla v1.3 -->
Spec: @06 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-01

## 0. Contexto
- Problema: el camino mínimo a la demo es gateway (@05) → navigator/coverage → `/chat/stream` → web. El navegador necesita leer el índice y las páginas de la wiki de forma segura (confinada a `wiki_dir`, sin seguir symlinks, sin rutas que escapen) antes de que exista `api/navigator.py`. Infraestructura: no sale de una pregunta de eval ni de `gaps.jsonl`.
- Depende de: @01 (herramientas del API), @04 (`Settings.wiki_dir`, `pyyaml`). No depende de @05 (no llama modelos).
- Toca contratos fijos: ninguno. No cambia `retrieve(...)` ni el gateway; este módulo es la capa de lectura que usará `retrieve` en el plan del navegador.
- Alcance (regla de tamaño): un módulo nuevo, determinista, sin modelos (`api/wiki_tools.py`) y su test. Las definiciones de herramientas que ve el modelo (esquemas `tools=` para el gateway), el bucle del navegador, topes de páginas/turnos y `coverage` quedan para el plan del navegador (`@new` sugerido, ver "Fuera de alcance").
- Formato de página asumido: frontmatter YAML de la skill `wiki-authoring-beta` (`id`, `title`, `access`, `status`, …) e índice `wiki/_index.md`. Las citas usan el `id` del frontmatter (`[[p:<page-id>]]`, skill `citation-guard`), por eso la lectura es **por id**, nunca por ruta.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador de la Beta
- **Quiero** una forma segura de leer el índice y las páginas de la wiki por su identificador
- **Para** que el asistente solo pueda consultar páginas de la wiki y nada fuera de ella

### Criterios de aceptación (cada uno debe poder probarse)
Todos los tests construyen una wiki sintética en `tmp_path` (sin contenido real de `wiki/`, regla 7) y no usan red ni modelos. "Página válida" = archivo `.md` con frontmatter delimitado por líneas `---`, `id` en kebab-case, `title` no vacío (`access` no se evalúa en la Beta, D5).

- [ ] CA1 · Listado. Dada una wiki sintética con `_index.md`, `.gitkeep`, `notas.txt`, `dom-a/alfa.md` (id `alfa`) y `dom-b/beta.md` (id `beta`), ambas válidas, cuando se construye `WikiReader(wiki_dir)` y se llama `list_pages()`, entonces devuelve `(PageMeta("alfa", <title>, "dom-a/alfa.md"), PageMeta("beta", <title>, "dom-b/beta.md"))`: ordenado por `id`, rutas relativas a `wiki_dir` en formato POSIX; `_index.md`, archivos ocultos y archivos que no terminan en `.md` no aparecen ni cuentan como omitidos.
- [ ] CA2 · Lectura. Dada la wiki de CA1, cuando se llama `read_page("alfa")`, entonces devuelve `Page(id="alfa", title=<title>, path="dom-a/alfa.md", text=<cuerpo>)` donde `text` es exactamente el contenido posterior a la línea `---` de cierre del frontmatter (sin el frontmatter). Una página válida con `status: draft` y otra con `status: approved` se leen igual, pero la de `draft` lleva el título compuesto `f"{title} (draft)"` tanto en `PageMeta.title` como en `Page.title` (D6). Con `status` ausente o con otro valor, el título queda sin marca.
- [ ] CA3 · Ids inválidos o ajenos. Dada la wiki de CA1 y, **fuera** de `wiki_dir`, un archivo `secret.md` válido con id `secret`, cuando se llama `read_page(x)` con `x` en: `"secret"`, `"inexistente"`, `""`, `"../secret"`, `"/etc/passwd"`, `"dom-a/alfa"`, `"alfa.md"`, `"%2e%2e%2fsecret"`, `"..%2fsecret"`, `"Alfa"`, `" alfa"`, `123`, `None` (parametrizado), entonces lanza `PageNotFound`, y `str(error)` no contiene `str(wiki_dir)` ni `str(tmp_path)`.
- [ ] CA4 · Symlinks. Dada una wiki con: (a) `link.md` que es symlink a `secret.md` (fuera de la wiki); (b) `dom-c/` que es symlink a un directorio externo con páginas válidas; (c) `_index.md` que es symlink a un archivo externo, cuando se construye `WikiReader`, entonces: ninguna página de (a) ni (b) aparece en `list_pages()` ni se puede leer con `read_page`; `skipped` contiene `SkippedFile("link.md", "symlink")` y `SkippedFile("dom-c", "symlink")`; con (c), `read_index()` lanza `WikiIndexMissing`. Si `wiki_dir` mismo es un symlink a un directorio real, se resuelve una vez y la wiki se lee normalmente.
- [ ] CA5 · Archivos mal formados. Dados archivos `.md` dentro de la wiki con cada uno de estos defectos (parametrizado), cuando se construye `WikiReader`, entonces la construcción no falla, la página no aparece en `list_pages()` y `skipped` contiene su ruta relativa con la razón indicada: sin `---` en la primera línea → `no_frontmatter`; frontmatter sin línea de cierre → `no_frontmatter`; YAML inválido, con etiqueta `!!python/object…` o que no es un mapa → `invalid_frontmatter`; `id` ausente, no texto (p. ej. `id: 123`) o fuera del patrón `^[a-z0-9]+(-[a-z0-9]+)*$` → `invalid_id`; `title` ausente, no texto o vacío → `missing_title`; bytes que no son UTF-8 válido → `not_utf8`.
- [ ] CA6 · Acceso sin filtro (D5). Dadas páginas por lo demás válidas con `access` ausente, `access` que no es lista, `access: [staff]`, `access: [specialist:dom-a]` o `access: [public]`, cuando se construye `WikiReader`, entonces todas aparecen en `list_pages()`, `read_page(<su id>)` las devuelve y `skipped` no las registra.
- [ ] CA7 · Id duplicado. Dadas dos páginas válidas en rutas distintas con el mismo `id`, cuando se construye `WikiReader`, entonces ninguna de las dos aparece ni se puede leer, y `skipped` contiene ambas rutas con razón `duplicate_id` (D3).
- [ ] CA8 · Índice. Dada una wiki con `_index.md`, cuando se llama `read_index()`, entonces devuelve su contenido UTF-8 exacto. Dada una wiki sin `_index.md`, entonces `read_index()` lanza `WikiIndexMissing` y `str(error)` no contiene `str(tmp_path)`. (D7: el índice se entrega tal cual.)
- [ ] CA9 · Raíz de la wiki. Dado un `wiki_dir` que no existe o que es un archivo, cuando se construye `WikiReader(wiki_dir)`, entonces lanza `WikiUnavailable`. Dado un `wiki_dir` que solo contiene `.gitkeep`, entonces se construye sin error, `list_pages() == ()`, `skipped == ()` y `read_index()` lanza `WikiIndexMissing`.
- [ ] CA10 · Instantánea (D2). Dado un `WikiReader` ya construido sobre la wiki de CA1, cuando después se modifica `dom-a/alfa.md` y se borra `dom-b/beta.md` y `_index.md` en disco, entonces `read_page("alfa").text`, `read_page("beta")` y `read_index()` devuelven lo leído al construir (no vuelve a tocar el disco).
- [ ] CA11 · Aislamiento. Dado `api/wiki_tools.py`, cuando un test lo analiza con `ast`, entonces sus módulos importados de primer nivel están dentro de {`__future__`, `collections`, `dataclasses`, `os`, `pathlib`, `re`, `typing`, `yaml`}; no importa `logging`, `gateway`, `providers`, `config`, `messages`, `httpx`, `socket`, `http`, `urllib` ni `requests`. La cabecera de imports lleva `# @06 CA11`.

### Qué NO debe ocurrir ni revelarse
- [ ] Nunca se lee ni se devuelve un archivo fuera de `wiki_dir` (rutas con `..`, absolutas, `%2e%2e`, symlinks de archivo o de directorio).
- [ ] Los mensajes de `PageNotFound`, `WikiIndexMissing` y `WikiUnavailable` no incluyen rutas absolutas del servidor ni texto de páginas; son de desarrollo y nunca llegan al usuario (el plan del chat los traduce a `messages/es-CL.yaml`).
- [ ] El módulo no escribe en `logs/` ni en ningún archivo, no registra texto de la wiki, no lee `.env` y no llama modelos.
- [ ] No se modifican `api/config.py`, `api/gateway.py`, `api/main.py`, `tests/fakes.py`, `api/pyproject.toml` ni `tests/fixtures/wiki/`.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `read_page("alfa")` en wiki con `dom-a/alfa.md` | `Page("alfa", <title>, "dom-a/alfa.md", <cuerpo sin frontmatter>)` |
| `list_pages()` | `PageMeta` ordenados por id, rutas relativas POSIX |
| `read_page("../secret")` | `PageNotFound` |
| `read_page("interna")` con `access: [staff]` | `Page("interna", …)` (D5: sin filtro en la Beta) |
| `list_pages()` con página `status: draft` y título `Gamma` | `PageMeta("gamma", "Gamma (draft)", …)` |
| Caso sin cobertura: wiki sin páginas sobre el tema | No aplica a este módulo: `read_page` solo responde por id; la decisión `none` y el mensaje `no_answer` viven en `api/coverage.py` (plan del navegador/coverage) |
| `link.md` symlink a archivo externo | no listado; `SkippedFile("link.md", "symlink")` |
| Wiki sin `_index.md` | `read_index()` → `WikiIndexMissing` |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
`api/wiki_tools.py` (docstrings con `@06 CAx`; imports `# @06 CA11`)
```python
PAGE_ID_RE: re.Pattern[str]          # ^[a-z0-9]+(-[a-z0-9]+)*$
INDEX_FILENAME: str = "_index.md"

class WikiUnavailable(Exception): ...    # wiki_dir inexistente o no es directorio
class WikiIndexMissing(Exception): ...   # _index.md ausente, symlink o no UTF-8
class PageNotFound(Exception): ...       # id inválido, inexistente o duplicado

@dataclass(frozen=True)
class PageMeta:
    id: str
    title: str
    path: str            # relativa a wiki_dir, POSIX (se usa en logs: solo metadatos)

@dataclass(frozen=True)
class Page:
    id: str
    title: str
    path: str
    text: str            # cuerpo sin frontmatter

@dataclass(frozen=True)
class SkippedFile:
    path: str            # relativa a wiki_dir, POSIX
    reason: str          # "symlink" | "not_utf8" | "no_frontmatter" | "invalid_frontmatter"
                         # | "invalid_id" | "missing_title" | "duplicate_id"

class WikiReader:
    def __init__(self, wiki_dir: Path) -> None: ...      # @06 CA1 CA4 CA5 CA6 CA7 CA9 CA10
    @property
    def skipped(self) -> tuple[SkippedFile, ...]: ...    # ordenado por path
    def list_pages(self) -> tuple[PageMeta, ...]: ...    # @06 CA1
    def read_page(self, page_id: str) -> Page: ...       # @06 CA2 CA3 CA6 CA7
    def read_index(self) -> str: ...                     # @06 CA8
```
- Construcción: `root = wiki_dir.resolve()` (una sola vez; permite que la raíz sea symlink). Recorrido con `os.walk(root, followlinks=False)`; se ignoran entradas ocultas (nombre con `.` inicial) y archivos que no terminan en `.md`. Todo directorio o archivo `.md` que sea symlink se registra como `symlink` y no se sigue. Se verifica además que cada ruta resuelta quede dentro de `root` (`Path.is_relative_to`).
- Frontmatter: la primera línea debe ser `---`; termina en la siguiente línea que sea exactamente `---` (comparando sin `\r\n` final). Se parsea con `yaml.safe_load`. `text` = todo lo que sigue a la línea de cierre, sin modificar.
- `read_page` valida `isinstance(page_id, str)` y `PAGE_ID_RE.fullmatch` y luego busca en un diccionario en memoria; nunca construye una ruta a partir del id.
- `read_index` devuelve el contenido de `root/_index.md` leído al construir; si no existe, es symlink o no es UTF-8 → `WikiIndexMissing`.
- Ningún mensaje de excepción incluye rutas absolutas; pueden incluir el id pedido.

### Archivos a crear / modificar
- `api/wiki_tools.py` (crear)
- `tests/test_06_wiki_tools.py` (crear; incluye el constructor de wikis sintéticas en `tmp_path`)

### Dependencias
Ninguna. Se usa `pyyaml` (aprobado en @04) y la biblioteca estándar.

### Casos borde
- Frontmatter con fechas (`updated: 2026-01-01`) → `safe_load` las convierte; no afecta.
- `id: 123` (YAML lo parsea como entero) → `invalid_id`.
- Archivo `.md` vacío → `no_frontmatter`.
- Mismo id en mayúsculas en otra página → `invalid_id` (no colisiona).
- El `id` no necesita coincidir con el nombre del archivo (el frontmatter manda; skill `wiki-authoring-beta`: "nunca cambia").
- Wiki grande → todo se carga en memoria al construir (D2); aceptable para la Beta (R1).

### Riesgos
- R1 · Carga completa en memoria al construir: si la wiki crece mucho, sube la latencia por solicitud. El plan del navegador decide si construye un `WikiReader` por solicitud o lo reutiliza.
- R2 · `wiki_dir` por defecto apunta a `tests/fixtures/wiki` (provisional, @04 P5), hoy solo con `.gitkeep`: con la configuración por defecto la app tendrá cero páginas hasta que se redirija a la wiki real.
- R3 · Riesgo aceptado (D5): sin filtro por `access`, la app puede leer contenido `staff`/`specialist`. La skill `wiki-authoring-beta` indica que `access` se aplica desde el MVP; queda pendiente para ese plan.
- R4 · `_index.md` se entrega tal cual (D7): sus títulos no llevan la marca `(draft)`, así que pueden no coincidir con los de `list_pages()`.

### Fuera de alcance de este ticket
- Esquemas de herramientas para el modelo (`tools=` del gateway), su despacho y el bucle de navegación con topes de páginas y turnos → **`@new` sugerido: "Navegador: `retrieve()` con herramientas de lectura"**.
- `api/coverage.py`, `no_answer`, `validate_citations` → **`@new` sugerido: "Coverage y guardia de citas"**.
- Redirigir `wiki_dir` a la wiki real (pendiente de @04).
- Búsqueda por texto, embeddings o RAG (fuera de la Beta).
- Roles, control de acceso por usuario y filtro por `access` (MVP).
- Filtrar o generar `_index.md` (después de la Beta).
- Trazas o logs de lectura.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @06`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @06` (al menos uno por CA, etiquetados `@06 CAx`) — `make test` en verde, sin red.
- [ ] `/eval-runner @06`: no obligatorio en este plan (no toca navigator, coverage, answer, prompts ni gateway; no hay aún camino que llame modelos). La eval la exige el plan del navegador que consuma este módulo.
- [ ] `/code-reviewer @06` sin hallazgos bloqueantes (regla 7 del revisor: rutas confinadas, rechazo de `..`, absolutas, symlinks, `%2e%2e`).
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@06]`.
- [ ] Aceptación del funcional: no aplica en ambiente beta (sin cambio visible); se verifica localmente.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/wiki_tools.py` | `WikiUnavailable`, `WikiIndexMissing`, `PageNotFound` | CA3, CA8, CA9 | hecho |
| código | `api/wiki_tools.py` | `PageMeta`, `Page`, `SkippedFile`, `PAGE_ID_RE`, `INDEX_FILENAME` | CA1, CA2, CA3, CA5 | hecho |
| código | `api/wiki_tools.py` | `WikiReader.__init__()` (recorrido, frontmatter, symlinks, marca draft, duplicados, instantánea) | CA1, CA2, CA4, CA5, CA6, CA7, CA9, CA10 | hecho |
| código | `api/wiki_tools.py` | `WikiReader.skipped`, `WikiReader.list_pages()` | CA1, CA4, CA5, CA6, CA7 | hecho |
| código | `api/wiki_tools.py` | `WikiReader.read_page()` | CA2, CA3, CA6, CA7, CA10 | hecho |
| código | `api/wiki_tools.py` | `WikiReader.read_index()` | CA4, CA8, CA10 | hecho |
| código | `api/wiki_tools.py` | imports del módulo (`# @06 CA11`) | CA11 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca1_list_pages_sorted_relative` | CA1 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca2_read_page_body_and_draft_title` | CA2 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca3_invalid_or_outside_ids_not_found` (parametrizado) | CA3 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca4_symlinks_not_followed` | CA4 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca5_malformed_files_skipped` (parametrizado) | CA5 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca6_access_not_filtered_in_beta` (parametrizado) | CA6 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca7_duplicate_ids_excluded` | CA7 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca8_read_index` | CA8 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca9_wiki_root_missing_or_empty` | CA9 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca10_snapshot_at_construction` | CA10 | hecho |
| test | `tests/test_06_wiki_tools.py` | `test_06_ca11_allowed_imports_only` | CA11 | hecho |

Notas: sin prompts, claves de mensajes ni preguntas de eval en este plan.

## 5. Preguntas abiertas y decisiones
Respuestas de la persona (2026-12-01), incorporadas como decisiones:
- D5 · (P1) En la Beta no se filtra por roles ni por `access`: toda página válida es legible.
- D6 · (P2) Se leen las páginas `draft`; su título se compone como `f"{title} (draft)"` en `PageMeta` y `Page`. La marca es fija en el código (no es texto de `messages/`).
- D7 · (P3) `read_index()` entrega `_index.md` tal cual en la Beta; se filtrará más adelante.

Decisiones de diseño (propuestas; se confirman al aprobar):
- D1 · Lectura solo por `id` del frontmatter, nunca por ruta; el id se valida con `PAGE_ID_RE` y se busca en memoria.
- D2 · Todo (páginas e índice) se lee al construir `WikiReader`; después no se vuelve a tocar el disco (sin carreras entre validar y leer).
- D3 · Ids duplicados excluyen a todas las páginas involucradas (falla cerrada), en vez de elegir una.
- D4 · Archivos mal formados se omiten y se informan en `skipped` sin hacer fallar la construcción; `skipped` es de desarrollo y no se escribe en logs.
