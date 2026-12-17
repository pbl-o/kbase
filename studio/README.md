# Wiki studio
<!-- @36 CA3 -->
Herramienta para generar, revisar y publicar una wiki a partir de planillas Excel. Por ahora contiene solo la base del proyecto y los roles.

## Roles
- `functional`: sube planillas, revisa borradores, publica y restaura.
- `admin`: todo lo anterior, más cuentas, configuración y trabajos fallidos.

El detalle está en `wiki_studio/roles.py`.

## Comandos
Desde esta carpeta. La primera vez, `uv` instala el entorno y usa la red.

```
uv run pytest -q -c pyproject.toml --rootdir=. tests
uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .
```
