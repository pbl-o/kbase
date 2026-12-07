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
- Las páginas que no cumplen se omiten y quedan listadas en `WikiReader.skipped`, sin que se lea su contenido.

## _index.md
- Archivo en la raíz de cada wiki (`demo/_index.md`, `official/_index.md`).
- Contiene una línea por página: `id`, título y qué preguntas responde.
- El navegador (`server/navigator.py`) lo envía al modelo en el paso de selección. Si falta, la wiki sigue funcionando, pero la selección es más pobre.

## Wiki sintética
- Una wiki es sintética si su carpeta está listada en `SYNTHETIC_WIKI_DIRS` de `server/bootstrap.py`: hoy `server/tests/fixtures/wiki` y `wiki/demo`. La regla es por ruta, no por un campo del frontmatter.
- `official/` nunca es sintética. Con una cadena que permite entrenar con las entradas (`beta_free`), la app se niega a arrancar sobre ella (`free_chain_requires_synthetic_wiki`, regla 8 de `CLAUDE.md`).
- Una carpeta permitida que sea un symlink tampoco cuenta como sintética (@16 D1b).
