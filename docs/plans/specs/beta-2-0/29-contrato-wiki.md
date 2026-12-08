# Plan: @29 · Contrato de la wiki
<!-- Archivo: docs/plans/specs/beta-2-0/29-contrato-wiki.md · Plantilla v1.3 -->
Spec: @29 · Estado: borrador · Autor funcional: · Dev: · Fecha: 2026-12-08

## 0. Contexto
- La wiki oficial va a llegar desde un repo aparte, armada por el wiki studio (`docs/reports/2026-12-08-wiki-studio-arquitectura.md`, §7, §8, §9 y decisiones D4, D6, D7 y D8). Hoy no existe ningún chequeo que diga, antes de servirla, si una wiki cumple lo que la app espera. `WikiReader` omite en silencio las páginas malas (`WikiReader.skipped`) y nada valida el frontmatter de la skill `wiki-authoring-beta` ni el formato de `_index.md`.
- Este plan entrega ese chequeo como módulo y como comando: `server/wiki_contract.py`. No usa red ni LLM. Lo usan igual la CI del repo de la wiki, el studio antes de Aceptar y la persona que hace el pull en el VPS. Esas tres integraciones quedan fuera de este plan.
- Id @29 y no @27 (informe D8): @23–@25 dejan "@27 sugerido" y "@28 sugerido". @21–@26 no se tocan.
- Depende de: @06 (`server/wiki_tools.py`: `PAGE_ID_RE`, `INDEX_FILENAME`, `WikiReader`, `WikiReader.skipped`, `WikiIndexMissing`, `WikiUnavailable`), @16 (frontmatter de `wiki/demo/` sin `domain`/`access`, D3/P4). · Toca contratos fijos: ninguno. `WikiReader` no cambia.

## 1. Historia de usuario (Funcional)
- **Como** desarrollador que recibe la wiki que arma el funcional
- **Quiero** un comando que revise una carpeta de wiki y me diga qué archivo falla y por qué, sin mostrar su contenido
- **Para** que a la app solo llegue una wiki que cumple las reglas, y que el studio y la CI del repo de la wiki apliquen exactamente las mismas reglas

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · **Comando y códigos de salida.** Dado `server/wiki_contract.py`, cuando se ejecuta `cd server && uv run python -m wiki_contract <dir>` (o `main(argv, out=…, err=…)`), entonces:
  - si la wiki cumple el contrato, sale con 0 y stdout queda vacío;
  - si hay al menos un error de contrato, sale con 1 y escribe los errores en stdout (formato en CA2);
  - si falta `<dir>`, sobran argumentos o `--profile` trae un valor fuera de `PROFILES`, sale con 2 (error de argparse);
  - si `<dir>` no existe o no es un directorio, sale con 2, stdout queda vacío y stderr trae exactamente la línea `wiki_contract: wiki_unavailable`.
  
  Al menos un test corre el módulo con `subprocess` (`sys.executable -m wiki_contract`, `cwd=server/`) y comprueba los tres códigos 0, 1 y 2.
- [ ] CA2 · **Formato de salida.** Dada una wiki con errores, cuando se ejecuta el contrato, entonces:
  - cada línea de stdout tiene la forma exacta `<ruta relativa>: <código>`;
  - `<ruta relativa>` es POSIX y relativa a `<dir>`: `_index.md` para los errores del índice, la ruta del archivo para los de página y `.` para los de la wiki completa (CA4);
  - `<código>` pertenece a `CONTRACT_CODES`;
  - las líneas van ordenadas por `(ruta, código)` y se repiten tantas veces como ocurra el error (sin deduplicar);
  - ni stdout ni stderr contienen la ruta absoluta de `<dir>` (`str(tmp_path)`) ni texto de la wiki. Para comprobarlo, el test pone marcas únicas en títulos, cuerpos, valores inválidos de frontmatter y descripciones de `_index.md`, y verifica que ninguna aparece.
- [ ] CA3 · **Reutiliza las omisiones de `WikiReader`.** Dada una wiki en `tmp_path` con un archivo por cada motivo de omisión de @06 (`symlink`, `not_utf8`, `no_frontmatter`, `invalid_frontmatter`, `invalid_id`, `missing_title`, `duplicate_id`), cuando se ejecuta el contrato, entonces:
  - cada `SkippedFile` de `WikiReader(<dir>).skipped` produce exactamente una línea `<SkippedFile.path>: <SkippedFile.reason>`;
  - un archivo omitido no genera más errores de frontmatter (CA5–CA7) ni `not_in_index` (CA9).
- [ ] CA4 · **Fallo inesperado del lector.** Dado que construir `WikiReader(<dir>)` lanza una excepción distinta de `WikiUnavailable` (el test la fuerza con `monkeypatch`), cuando se ejecuta el contrato, entonces:
  - stdout trae solo la línea `.: reader_error` y sale con 1;
  - el mensaje y el traceback de la excepción no aparecen en stdout ni en stderr.
  
  Caso real conocido: ver Casos borde, `updated` sin comillas con una fecha imposible.
- [ ] CA5 · **`domain` y `access` (perfil `official`, el de defecto).** Dada una página que `WikiReader` acepta, cuando se ejecuta el contrato sin `--profile`, entonces:
  - `domain` ausente o `null` → `missing_domain`;
  - `domain` que no es string o no cumple `PAGE_ID_RE` (kebab-case) → `invalid_domain`;
  - `access` ausente o `null` → `missing_access`;
  - `access` que no es una lista, es una lista vacía o trae algún elemento que no sea `public`, `staff` o `specialist:<dominio>` → `invalid_access`. Aquí `<dominio>` debe cumplir `PAGE_ID_RE`, así que `specialist:`, `specialist:Ventas` y `access: public` (string, no lista) son inválidos.
  
  Cada campo da como máximo un error por página.
- [ ] CA6 · **`sources` y `updated`.** Dada una página que `WikiReader` acepta, cuando se ejecuta el contrato con cualquier perfil, entonces:
  - `sources` ausente o `null` → `missing_sources`;
  - `sources` que no es una lista, es una lista vacía o trae algún elemento que no sea un string con texto (no vacío tras `strip()`) → `invalid_sources`;
  - `updated` ausente o `null` → `missing_updated`;
  - `updated` vale si es un `datetime.date` que no sea `datetime.datetime` (YAML sin comillas, p. ej. `2026-12-03`), o si es un string que calza con `^\d{4}-\d{2}-\d{2}$` y que `date.fromisoformat` acepta. Cualquier otro valor da `invalid_updated`: `"2026-02-30"`, `"03-12-2026"`, `2026-12-03 10:00:00` o un número.
- [ ] CA7 · **Campos opcionales.** Dada una página que `WikiReader` acepta, cuando se ejecuta el contrato, entonces:
  - `status` ausente es válido; si está presente debe ser `draft` o `approved`, y si no → `invalid_status`;
  - `type` ausente es válido; si está presente debe ser `original`, y si no → `invalid_type` (incluido `crossover`, que está fuera de la etapa);
  - otros campos del frontmatter no generan error.
- [ ] CA8 · **`_index.md`: existencia y forma de las líneas.** Dada una wiki, cuando se ejecuta el contrato, entonces:
  - si `WikiReader.read_index()` lanza `WikiIndexMissing` (falta el archivo, es un symlink o no es UTF-8), aparece solo `_index.md: index_missing` y no se reporta `not_in_index` para ninguna página;
  - si existe, cada línea que, quitando los espacios iniciales, empieza con `-`, `*` o `+` seguido de un espacio es una línea de entrada. Esa línea debe calzar con `INDEX_ENTRY_RE` (`- <id>: <descripción>`, sin sangría, con `<id>` que cumple `PAGE_ID_RE` y descripción no vacía). Si no calza → `_index.md: index_bad_line`, una vez por línea;
  - los encabezados (`#`), los párrafos y las líneas en blanco se permiten y no generan error;
  - los finales de línea `\r\n` se aceptan.
- [ ] CA9 · **`_index.md` contra las páginas.** Dado un `_index.md` existente, cuando se recorren sus líneas de entrada válidas en orden, entonces:
  - un id que ya apareció en una línea anterior → `_index.md: index_duplicate_id`;
  - si no está repetido y no figura en `WikiReader.list_pages()` → `_index.md: index_unknown_id`. Esto incluye los ids de páginas omitidas por CA3;
  - cada página de `list_pages()` cuyo id no aparece en ninguna línea de entrada válida → `<PageMeta.path>: not_in_index`.
- [ ] CA10 · **Perfil `demo`.** Dada `--profile demo` (o `check_wiki(dir, profile="demo")`), cuando se ejecuta el contrato, entonces:
  - `missing_domain` y `missing_access` no se reportan;
  - un `domain` o un `access` presente pero inválido sigue dando `invalid_domain` / `invalid_access`;
  - todas las demás reglas (CA3–CA9) se aplican igual.
  
  Con una copia de `wiki/demo/` en `tmp_path` (`shutil.copytree`; es ficticia, @16):
  - con `--profile demo` sale con 0;
  - sin `--profile`, las únicas líneas son `<página>: missing_domain` y `<página>: missing_access`, una de cada una por página.
- [ ] CA11 · **Versión y reutilización.** Dado el módulo `wiki_contract`, cuando se importa, entonces:
  - `CONTRACT_VERSION` es un string no vacío (valor inicial `"1"`, ver P5);
  - `wiki_contract.PAGE_ID_RE is wiki_tools.PAGE_ID_RE`, `wiki_contract.INDEX_FILENAME is wiki_tools.INDEX_FILENAME` y `wiki_contract.WikiReader is wiki_tools.WikiReader`;
  - un análisis con `ast` del archivo muestra que solo importa la biblioteca estándar, `yaml` y `wiki_tools`. No importa `gateway`, `providers`, `httpx`, `navigator` ni `bootstrap`.
- [ ] CA12 · **Documentación.** Dado `wiki/README.md`, cuando se lee, entonces tiene una sección "Contrato" que:
  - nombra `server/wiki_contract.py` y el comando `cd server && uv run python -m wiki_contract <dir>`;
  - explica los códigos de salida 0/1/2 y los perfiles `official` (defecto) y `demo`;
  - enlaza esta spec (`docs/plans/specs/beta-2-0/29-contrato-wiki.md`) para la lista de códigos.
  
  La sección "Páginas" deja de decir que `WikiReader` es la única exigencia.

### Qué NO debe ocurrir ni revelarse
- [ ] Texto de la wiki (títulos, cuerpos, descripciones del índice, valores de frontmatter) o rutas absolutas en stdout o stderr.
- [ ] Que el contrato escriba, mueva o borre archivos dentro de `<dir>`, o que escriba en `server/logs/`.
- [ ] Llamadas a modelos, a la red o a `server/gateway.py`.
- [ ] Cambios en `server/wiki_tools.py`, en `WikiReader` o en el arranque de la app (`server/bootstrap.py`).
- [ ] Tests con contenido de `wiki/official/` o que lean esa carpeta.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| Wiki con 2 páginas completas (`domain`, `access: [public]`, `sources`, `updated`) y `_index.md` con sus 2 líneas | stdout vacío, exit 0 |
| Página `a.md` sin `domain` ni `access`, perfil por defecto | `a.md: missing_access` y `a.md: missing_domain`, exit 1 |
| La misma página con `--profile demo` | stdout vacío, exit 0 (si el resto cumple) |
| `_index.md` con `- fantasma: algo` y sin página `fantasma` | `_index.md: index_unknown_id`, exit 1 |
| `_index.md` con `* menu - bebidas` | `_index.md: index_bad_line`, exit 1 |
| Página `b.md` sin frontmatter | `b.md: no_frontmatter` (sin `not_in_index` para `b.md`), exit 1 |
| Wiki sin `_index.md` | solo `_index.md: index_missing` además de los errores de página, exit 1 |
| Caso "sin cobertura" (no aplica: el contrato no toca el chat, `retrieve` ni el mensaje `no_answer`) | — |
| `python -m wiki_contract /no/existe` | stderr `wiki_contract: wiki_unavailable`, exit 2 |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# server/wiki_contract.py  (@29)
from wiki_tools import INDEX_FILENAME, PAGE_ID_RE, WikiIndexMissing, WikiReader, WikiUnavailable

CONTRACT_VERSION: str = "1"                       # CA11, P5
PROFILES: tuple[str, ...] = ("official", "demo")  # CA10; defecto "official"
DEFAULT_PROFILE: str = "official"
ACCESS_LEVELS: tuple[str, ...] = ("public", "staff")
SPECIALIST_PREFIX: str = "specialist:"
STATUS_VALUES: tuple[str, ...] = ("draft", "approved")
TYPE_VALUES: tuple[str, ...] = ("original",)
INDEX_ENTRY_RE: re.Pattern[str]                   # r"^- (\S+): (\S.*)$"; el id se valida además con PAGE_ID_RE
CONTRACT_CODES: tuple[str, ...] = (
    # de WikiReader.skipped (@06)
    "symlink", "not_utf8", "no_frontmatter", "invalid_frontmatter", "invalid_id", "missing_title", "duplicate_id",
    # de la wiki completa
    "reader_error",
    # frontmatter (skill wiki-authoring-beta)
    "missing_domain", "invalid_domain", "missing_access", "invalid_access",
    "missing_sources", "invalid_sources", "missing_updated", "invalid_updated",
    "invalid_status", "invalid_type",
    # índice
    "index_missing", "index_bad_line", "index_unknown_id", "index_duplicate_id", "not_in_index",
)

@dataclass(frozen=True)
class ContractError:
    path: str   # POSIX relativa a wiki_dir, "_index.md" o "."
    code: str   # ∈ CONTRACT_CODES

def check_wiki(wiki_dir: Path, profile: str = DEFAULT_PROFILE) -> tuple[ContractError, ...]
    # ordenado por (path, code); lanza WikiUnavailable si wiki_dir no es un directorio;
    # ValueError si profile ∉ PROFILES
def main(argv: Sequence[str] | None = None, *, out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int
    # argparse: posicional "wiki_dir", opción "--profile" (choices=PROFILES, default DEFAULT_PROFILE), allow_abbrev=False

if __name__ == "__main__":
    sys.exit(main())
```
- Frontmatter extra: `WikiReader` no expone el frontmatter completo y no se cambia. Para cada `PageMeta` de `list_pages()`, el contrato vuelve a leer `wiki_dir / meta.path` y extrae el bloque entre las dos primeras líneas `---` con `yaml.safe_load`, con la misma regla de delimitador que `wiki_tools._parse_page`. Un helper privado `_read_frontmatter(raw: bytes) -> dict` lo hace. No se importan nombres privados de `wiki_tools`.
- Orden de las reglas por página aceptada: `domain`, `access`, `sources`, `updated`, `status`, `type`. Todas se evalúan; no se corta en el primer error.
- Salida: `main` escribe `f"{e.path}: {e.code}\n"` por cada error; no escribe nada si no hay errores ni agrega una línea de resumen.

### Archivos a crear / modificar
- `server/wiki_contract.py` (nuevo)
- `server/tests/test_29_ca_wiki_contract.py` (nuevo; wikis sintéticas en `tmp_path`, más la copia de `wiki/demo/` para CA10)
- `wiki/README.md` (sección "Contrato", CA12)
- Sin cambios en `server/wiki_tools.py`, `server/bootstrap.py`, `server/messages/es-CL.yaml`, `server/prompts/` ni `Makefile`.

### Dependencias (completar o escribir "ninguna")
Ninguna. `pyyaml` ya está en `server/pyproject.toml` (`dependencies = ["fastapi", "pyyaml", "httpx"]`); `argparse`, `re`, `datetime`, `dataclasses` y `pathlib` son de la biblioteca estándar.

### Casos borde
- `updated: 2026-02-30` **sin comillas**. PyYAML intenta construir un `datetime.date` imposible y lanza `ValueError`, que no es `yaml.YAMLError`. `wiki_tools._parse_page` solo atrapa `yaml.YAMLError`, así que la construcción de `WikiReader` se cae entera. `bootstrap.py` tampoco lo atrapa: solo atrapa `WikiUnavailable`. El contrato responde `.: reader_error` (CA4) y no puede decir qué archivo es. Con comillas (`"2026-02-30"`) es un string y da `invalid_updated` (CA6). Ver P4.
- Fecha en YAML con hora (`2026-12-03 10:00:00`) → `datetime.datetime` → `invalid_updated`.
- `access: public` (string en vez de lista) → `invalid_access`; `access: []` → `invalid_access`.
- `sources: ["  "]` → `invalid_sources`.
- Directorios y archivos ocultos, archivos que no son `.md` y `_index.md` como página se ignoran, igual que en `WikiReader`. Las páginas en subcarpetas se aceptan con su ruta relativa (`dominio/pagina.md`).
- Línea de índice con sangría (`  - menu: bebidas`) → `index_bad_line`. Línea `-sin-espacio` → párrafo, sin error.
- Id repetido en el índice y además inexistente: la primera aparición da `index_unknown_id` y las siguientes `index_duplicate_id`.
- Wiki vacía (sin páginas) con `_index.md` sin líneas de entrada → exit 0.
- `server/tests/fixtures/wiki` (solo `id` y `title`) no pasa el contrato con ningún perfil, porque le faltan `sources` y `updated`. Es esperado: esa wiki prueba `WikiReader` y no el contrato (ver P1).
- `<dir>` que es un symlink a un directorio: `WikiReader` lo acepta (`is_dir()` sigue el enlace) y el contrato también. No se reporta.

### Fuera de alcance de este ticket
- El wiki studio, la CI `wiki-ci.yml`, la copia vendorizada en `contract/` y su sha256 (W01–W04, repo de la wiki).
- Correr el contrato en el arranque de la app o rechazar una wiki por `CONTRACT_VERSION` (spec futura, informe §8).
- Arreglar en `WikiReader` o en `bootstrap.py` el `ValueError` por fechas imposibles (P4, `@new` sugerido).
- Reglas que ni la skill ni el pedido fijan: que `domain` coincida con la carpeta `specialists/<dominio>/`, que `specialist:<dominio>` coincida con `domain` (P3), largo máximo de página o validación del cuerpo.
- Objetivo de `Makefile` para el contrato.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @29`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @29` (al menos uno por CA, etiquetados `@29 CAx`) — `make test` en verde, sin red y sin leer `wiki/official/`.
- [ ] `/eval-runner @29`: no obligatorio (no toca navigator, coverage, answer, prompts ni gateway).
- [ ] `git diff` sin cambios en `server/wiki_tools.py` ni en `server/bootstrap.py`.
- [ ] `/code-reviewer @29` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@29]`.
- [ ] Prueba manual: `cd server && uv run python -m wiki_contract ../wiki/demo --profile demo` sale con 0.

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/wiki_contract.py` | `main()`, `__main__` | CA1 | planificado |
| código | `server/wiki_contract.py` | `ContractError`, `CONTRACT_CODES`, salida de `main()` | CA2 | planificado |
| código | `server/wiki_contract.py` | `check_wiki()` (mapeo de `WikiReader.skipped`) | CA3 | planificado |
| código | `server/wiki_contract.py` | `check_wiki()` (`reader_error`) | CA4 | planificado |
| código | `server/wiki_contract.py` | `_check_domain()`, `_check_access()`, `ACCESS_LEVELS`, `SPECIALIST_PREFIX` | CA5 | planificado |
| código | `server/wiki_contract.py` | `_check_sources()`, `_check_updated()`, `_read_frontmatter()` | CA6 | planificado |
| código | `server/wiki_contract.py` | `_check_optional()`, `STATUS_VALUES`, `TYPE_VALUES` | CA7 | planificado |
| código | `server/wiki_contract.py` | `_check_index()`, `INDEX_ENTRY_RE` | CA8 | planificado |
| código | `server/wiki_contract.py` | `_check_index()` (ids contra `list_pages()`) | CA9 | planificado |
| código | `server/wiki_contract.py` | `PROFILES`, `DEFAULT_PROFILE`, parámetro `profile` | CA10 | planificado |
| código | `server/wiki_contract.py` | `CONTRACT_VERSION`, imports de `wiki_tools` | CA11 | planificado |
| doc | `wiki/README.md` | sección "Contrato" | CA12 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca1_exit_codes_and_subprocess` | CA1 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca2_output_format_no_text_no_abs_path` | CA2 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca3_reader_skipped_are_errors` | CA3 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca4_reader_exception_is_reader_error` | CA4 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca5_domain_and_access` | CA5 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca6_sources_and_updated` | CA6 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca7_optional_status_and_type` | CA7 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca8_index_missing_and_bad_lines` | CA8 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca9_index_vs_pages` | CA9 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca10_demo_profile_and_demo_wiki_copy` | CA10 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca11_version_and_reuse` | CA11 | planificado |
| test | `server/tests/test_29_ca_wiki_contract.py` | `test_29_ca12_readme_documents_contract` | CA12 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA P1: Perfiles. Propuesta: por defecto `official`, estricto, que es el que corren la CI de la wiki, el studio y el VPS; con `--profile demo` no se exigen `domain` ni `access` (@16 D3/P4). ¿Sirve este nombre y este alcance, o se prefiere `--strict` con el modo relajado por defecto? ¿Debe `demo` relajar también `sources`/`updated` para que pase `server/tests/fixtures/wiki`? La propuesta dice que no.]
- [PREGUNTA P2: ¿Los errores de `_index.md` deben llevar número de línea (p. ej. `_index.md:12: index_bad_line`)? Al studio le serviría, pero cambia el formato `<ruta relativa>: <código>` pedido. La propuesta es sin número.]
- [PREGUNTA P3: ¿`specialist:<dominio>` en `access` debe coincidir con el `domain` de la página, y `domain` con la carpeta `specialists/<dominio>/` (skill `wiki-authoring-beta`)? Hoy no se exige ninguna de las dos.]
- [PREGUNTA P4: `updated` sin comillas con una fecha imposible hace caer `WikiReader` con `ValueError`, y con él el arranque de la app, porque `bootstrap.py` solo atrapa `WikiUnavailable`. ¿Se abre `@new` para que `_parse_page` lo trate como `invalid_frontmatter`? Cambiaría @06, y por eso no entra en @29.]
- [PREGUNTA P5: Formato de `CONTRACT_VERSION`: propuesta `"1"`, que se incrementa con cada cambio de reglas o códigos. ¿O semver?]
