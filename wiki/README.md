# Wiki: unidad aparte de la app

La app (`server/`) solo lee esta carpeta y nunca escribe en ella. Más adelante, `wiki/` pasa a un repo propio con un servicio HTTP de solo lectura (wiki como servicio, próximo id libre).

## Estructura
- `demo/`: wiki ficticia de razas de perros (@16). Es sintética y la usa la cadena `beta_free`. Se elige con `KB_WIKI_DIR=wiki/demo`.
- `demo-source/`: material fuente de la demo (planilla con datos ficticios). La app nunca la lee.
- `official/`: la wiki real. Es **local y no se versiona** en este repo (`.gitignore` deja solo `official/.gitkeep`). Una persona la copia a mano desde `../kb-repo/wiki`, con `_index.md` en la raíz de `official/`. Ningún test, fixture ni ejemplo usa su contenido.

## Páginas
- Cada página es un archivo `.md` con frontmatter YAML entre dos líneas `---`.
- Los campos que exige el lector `WikiReader` de `server/wiki_tools.py` (@06):
  - `id`: obligatorio; minúsculas, dígitos y guiones (`PAGE_ID_RE`).
  - `title`: obligatorio y no vacío.
  - `status: draft`: opcional; marca la página como borrador en su título.
- Las páginas que no cumplen se omiten y quedan listadas en `WikiReader.skipped`, sin que se sirva su contenido. Un frontmatter que no se puede leer omite solo esa página.
- El contrato (`server/wiki_contract.py`) exige más campos que el lector; ver "Contrato".

## _index.md
- Archivo en la raíz de cada wiki (`demo/_index.md`, `official/_index.md`).
- Contiene una línea por página: `id`, título y qué preguntas responde. Forma exacta: `- <id>: <descripción>`, sin sangría. También puede tener encabezados y párrafos.
- El navegador (`server/navigator.py`) lo envía al modelo en el paso de selección. Si falta, la wiki sigue funcionando, pero la selección es más pobre. El contrato no lo tolera: falla con `index_missing`.

## Contrato
Chequeo que se corre antes de servir una wiki. No usa red ni modelos, no escribe nada y no muestra contenido. Vive en `server/wiki_contract.py`:

```
cd server && uv run python -m wiki_contract <dir>
```

Perfiles (`--profile`):
- `official` (defecto): exige todo.
- `demo`: no exige `domain` ni `access`; si están, deben ser válidos.

Códigos de salida:
- `0`: la wiki cumple; no se escribe nada.
- `1`: hay errores, uno por línea, con la forma `<archivo>: <código>`.
- `2`: no se pudo revisar. El motivo va a stderr: `wiki_contract: invalid_arguments` (argumentos incorrectos) o `wiki_contract: wiki_unavailable` (`<dir>` no existe o no es una carpeta).

| Código | Significado |
| --- | --- |
| `symlink` | Es un enlace simbólico; no se sigue. |
| `not_utf8` | El archivo no es UTF-8. |
| `no_frontmatter` | Falta el bloque entre dos líneas `---` al inicio. |
| `invalid_frontmatter` | El frontmatter no es YAML legible o no es una lista de campos. |
| `invalid_id` | `id` falta o no es minúsculas, dígitos y guiones. |
| `missing_title` | `title` falta o está vacío. |
| `duplicate_id` | Otra página usa el mismo `id`; se omiten todas las que lo repiten. |
| `reader_error` | Falla inesperada al leer la página, o toda la wiki si la ruta es `.`. |
| `missing_domain` | Falta `domain`. |
| `invalid_domain` | `domain` no es minúsculas, dígitos y guiones. |
| `missing_access` | Falta `access`. |
| `invalid_access` | `access` no es una lista con valores `public`, `staff` o `specialist:<dominio>`. |
| `missing_sources` | Falta `sources`. |
| `invalid_sources` | `sources` no es una lista de textos no vacíos. |
| `missing_updated` | Falta `updated`. |
| `invalid_updated` | `updated` no es una fecha real `AAAA-MM-DD`, sin hora. |
| `invalid_status` | `status` no es `draft` ni `approved`. |
| `invalid_type` | `type` no es `original`. |
| `index_missing` | Falta `_index.md`, es un enlace simbólico o no es UTF-8. |
| `index_bad_line` | Una línea de lista del índice no tiene la forma exacta. |
| `index_unknown_id` | El índice nombra un `id` que no corresponde a ninguna página servida. |
| `index_duplicate_id` | El índice repite un `id`. |
| `not_in_index` | La página no aparece en el índice. |

Si cambian las reglas o los códigos, sube `CONTRACT_VERSION`.

## Wiki sintética
- Una wiki es sintética si su carpeta está listada en `SYNTHETIC_WIKI_DIRS` de `server/bootstrap.py`: hoy `server/tests/fixtures/wiki` y `wiki/demo`. La regla es por ruta, no por un campo del frontmatter.
- `official/` nunca es sintética. Con una cadena que permite entrenar con las entradas (`beta_free`), la app se niega a arrancar sobre ella (`free_chain_requires_synthetic_wiki`, regla 8 de `CLAUDE.md`).
- Una carpeta permitida que sea un symlink tampoco cuenta como sintética (@16 D1b).
