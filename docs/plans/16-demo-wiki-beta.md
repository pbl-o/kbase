# Plan: @16 · Wiki demo ficticia para la Beta
<!-- Archivo: docs/plans/16-demo-wiki-beta.md · Plantilla v1.3 -->
Spec: @16 · Estado: aprobado · Autor funcional: dev-p Dev: dev-p Fecha: 2026-12-03

## 0. Contexto
- Problema: con @14 (Gemini free, cadena `beta_free`) y @15 (bootstrap + guardia de la regla 8) la app ya arranca, pero solo sobre la wiki sintética de tests (`tests/fixtures/wiki`, 4 páginas de "Cafetería La Taza Azul"). El funcional no tiene una wiki con contenido de su tema para probar el chat. El funcional armó un Excel con datos **ficticios** (`base_conocimiento_perros_wiki.xlsx`, raíz del repo) para usarlo como base de una "wiki demo".
- Solución: una carpeta versionada `demo/wiki/` con páginas en formato @06 redactadas a partir del Excel, y un ajuste mínimo de la guardia `_check_synthetic_wiki` (@15 CA5) para aceptar una lista fija de carpetas ficticias.
- Depende de: @04 (config, `KB_WIKI_DIR`), @06 (formato de páginas, `WikiReader`), @15 (bootstrap y guardia) · Toca contratos fijos: ninguno (la guardia es interna de @15; la regla 8 de CLAUDE.md y el validador de `api/gateway.py` no cambian).
- Amplía @15 CA5: la guardia pasa de "solo `tests/fixtures/wiki`" a "solo las carpetas de `SYNTHETIC_WIKI_DIRS`". Los tests de @15 siguen válidos sin cambios (ninguno de sus casos rechazados apunta a `demo/wiki`).

## 1. Historia de usuario (Funcional)
- **Como** funcional de la Beta
- **Quiero** probar el chat con una wiki de ejemplo armada con mis datos inventados
- **Para** revisar cómo responde, cita y dice "no tengo respuesta" sin arriesgar la wiki real

### Criterios de aceptación (cada uno debe poder probarse)
- [x] CA1 · Dada la cadena `beta_free` (`require_no_training: false`), `GEMINI_API_KEY` no vacía, `KB_ROOT` apuntando a una raíz en `tmp_path` que contiene `demo/wiki/` (copia de la wiki sintética de tests, más chains, prompts, mensajes y logs como en `_make_root` de @15), cuando se llama `build_service(env, provider_factories={"gemini_free": fake_factory})` con `KB_WIKI_DIR` igual a `demo/wiki` (relativo), a la ruta absoluta `<raíz>/demo/wiki` o a `demo/../demo/wiki`, entonces devuelve un `ChatService`, la fábrica de `gemini_free` se invoca una sola vez y no se registra `free_chain_requires_synthetic_wiki`.
- [x] CA2 · Dada la misma configuración con `KB_WIKI_DIR` ausente (por defecto `tests/fixtures/wiki`, @04), cuando se llama `build_service(env, provider_factories=…)`, entonces sigue devolviendo un `ChatService` (sin regresión de @15 CA1).
- [x] CA3 · Dada la cadena `beta_free` y `KB_WIKI_DIR` apuntando a cualquiera de: `wiki`, `demo`, `demo/wiki/sub` (subcarpeta existente), `demo/wiki-copia` (carpeta hermana existente), `tests/fixtures`, una carpeta absoluta fuera de la raíz, un symlink fuera de la raíz que apunta a `<raíz>/wiki`, la ruta absoluta de `demo/wiki` de **otra** raíz (no la de `KB_ROOT`), o una raíz donde `demo/wiki` es un symlink hacia `<raíz>/wiki` (P5), cuando se llama `build_service(env, provider_factories=…)`, entonces devuelve `None`, registra en `kb.bootstrap` solo `bootstrap_failed code=free_chain_requires_synthetic_wiki chain=beta_free` (sin rutas) y la fábrica no se invoca. Además, `bootstrap.SYNTHETIC_WIKI_DIRS == ("tests/fixtures/wiki", "demo/wiki")` exactamente.
- [x] CA4 · (Guardia de regresión de @04 CA2, sin código nuevo) Dado `load_settings(env)` con `KB_ROOT` ausente y `KB_WIKI_DIR="demo/wiki"`, cuando el directorio de trabajo es otro (p. ej. `api/` o `tmp_path`, vía `monkeypatch.chdir`), entonces `settings.wiki_dir == settings.repo_root / "demo" / "wiki"` (se resuelve contra `repo_root`, no contra el cwd), y `repo_root` es la raíz del repo (padre de `api/`).
- [x] CA5 · Dado el repositorio, cuando `WikiReader` (@06) carga `<repo>/demo/wiki`, entonces la carpeta existe, `list_pages()` no está vacía, `skipped()` es una tupla vacía (ninguna página omitida por formato, id duplicado ni symlink), cada página tiene `title` no vacío, y `read_index()` devuelve `_index.md` no vacío. Además, el conjunto de ids de `list_pages()` es exactamente el de la tabla "Estructura de páginas" (31 ids, confirmados en P1).
- [x] CA6 · Dado `<repo>/demo/wiki`, cuando se compara el índice con las páginas, entonces `read_index()` tiene una línea por página con la forma `- <id>: <título> — <preguntas que responde>` (formato de `tests/fixtures/wiki/_index.md`), y el conjunto de `<id>` extraídos de esas líneas (regex `^- ([a-z0-9-]+):`) es igual al conjunto de ids de `list_pages()` (sin coincidencias por subcadena).

### Qué NO debe ocurrir ni revelarse
- [x] Nunca arrancar `beta_free` con `wiki/` real ni con otra carpeta fuera de `SYNTHETIC_WIKI_DIRS` (CA3); la regla 8 no se relaja para nada más.
- [x] `tests/fixtures/wiki/` no se modifica (@15 CA10 exige sus 4 páginas exactas).
- [x] `demo/wiki/` no contiene texto ni datos de `wiki/` real, ni datos personales reales, credenciales o nombres de clientes.
- [x] La app nunca lee el `.xlsx`; `openpyxl` no entra a `api/pyproject.toml` ni a `uv.lock`.
- [x] Los logs de armado no muestran rutas (se mantiene @15 CA7); el usuario solo ve `{"error":"chat_unavailable"}` si la guardia falla.
- [x] Ningún texto nuevo para el usuario ni clave nueva en `messages/es-CL.yaml`; ningún prompt cambia.

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| `KB_WIKI_DIR=demo/wiki`, `KB_CHAIN` ausente, clave presente; "¿De qué colores puede ser un Border Collie?" | SSE con tokens, `sources` con `border-collie`, `done` `coverage: "full"` (prueba manual) |
| Misma config; "¿Qué razas gigantes hay?" | respuesta citando `razas-por-tamano`, `done` `coverage: "full"` (prueba manual) |
| Misma config; "¿Qué colores tiene el Beagle y cuánto pesa un adulto?" (el peso no está en la demo) | respuesta parcial citando `beagle`, `done` `coverage: "partial"` (prueba manual) |
| Misma config; "¿Cuál es la clave del wifi?" (tema ajeno a la demo) | mensaje `no_answer` de `messages/es-CL.yaml`, `done` `coverage: "none"` |
| `KB_WIKI_DIR=wiki` con `beta_free` | 503 `{"error":"chat_unavailable"}`; log `free_chain_requires_synthetic_wiki` |
| `KB_WIKI_DIR` ausente | arranca sobre `tests/fixtures/wiki` (igual que @15) |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
```python
# api/bootstrap.py
# @16 CA1 CA3 fixed list of fake-data wikis, relative to repo_root
SYNTHETIC_WIKI_DIRS: tuple[str, ...] = ("tests/fixtures/wiki", "demo/wiki")

def _check_synthetic_wiki(settings: Settings, chain: Chain) -> None:
    """@15 CA5 · @16 CA1 CA3 rule 8: a training-allowed chain only runs on a fake wiki."""
    if chain.require_no_training:
        return
    root = settings.repo_root.resolve()
    target = settings.wiki_dir.resolve()
    # P5: an allowed folder only counts if it resolves to itself (no symlink in it)
    allowed = {
        root / rel for rel in SYNTHETIC_WIKI_DIRS if (root / rel).resolve() == root / rel
    }
    if target not in allowed:
        raise BootstrapError("free_chain_requires_synthetic_wiki", chain.name)
```
- Sin cambios de firma en `build_components` / `build_service`, ni en `BOOTSTRAP_CODES`, ni en `load_settings`.
- D1b (P5) una carpeta permitida que sea (o contenga) un symlink no cuenta: se exige `(root/rel).resolve() == root.resolve()/rel`.
- D1 comparación exacta por `resolve()` (no "está dentro de"): subcarpetas de una carpeta permitida se rechazan.
- D2 KB_WIKI_DIR relativo: `api/config.py::_override` lo une a `repo_root` (no al cwd). `repo_root` por defecto es `Path(api/config.py).resolve().parents[1]`, así que correr la API desde `api/` con `KB_WIKI_DIR=demo/wiki` apunta a `<repo>/demo/wiki`. Excepción heredada de @04: un `KB_ROOT` **relativo** sí se resuelve contra el cwd (CA4 lo deja documentado; no se cambia).
- D3 páginas de `demo/wiki/`: formato @06 (frontmatter YAML con `id` kebab-case, `title`, `sources` y `updated`, **sin `status`** para evitar el sufijo " (draft)" de @06, y sin `domain`/`access` (P4); `_index.md` en la raíz de la carpeta con id, título y una línea por página). Las redacta Claude con la skill `wiki-authoring-beta` **solo** con datos del Excel; lo que falte queda como `> PENDIENTE: …`. Las páginas no llevan etiquetas `@16`.
- D4 lectura del Excel (solo para redactar, fuera de la app y sin dependencia nueva): script en el scratchpad, nunca en el repo; el `.xlsx` se trata como archivo no confiable.
  ```bash
  # script en el scratchpad; ruta del xlsx como argumento; -I aísla el intérprete
  uv run --no-project --with openpyxl python -I <scratchpad>/read_xlsx.py <ruta-al-xlsx>
  ```
  El script abre el libro en modo solo lectura (`load_workbook(path, read_only=True, data_only=True)`) y lista hojas, encabezados y filas. Claude propone la estructura (tabla de P1) y espera confirmación antes de escribir páginas.
- D5 `api/bootstrap.py`: el docstring de `Components` menciona "@16" para el futuro pipeline de eval; se reescribe como "future eval pipeline" sin id (no se etiqueta con un plan que aún no existe).

### Estructura de páginas propuesta
| id | title | Origen en el Excel (hoja / filas) |
| --- | --- | --- |
| `labrador-retriever` | Labrador Retriever | Razas de Perros / fila 2 |
| `pastor-aleman` | Pastor Alemán | fila 3 |
| `golden-retriever` | Golden Retriever | fila 4 |
| `bulldog-frances` | Bulldog Francés | fila 5 |
| `beagle` | Beagle | fila 6 |
| `caniche` | Caniche (Poodle) | fila 7 |
| `chihuahua` | Chihuahua | fila 8 |
| `husky-siberiano` | Husky Siberiano | fila 9 |
| `border-collie` | Border Collie | fila 10 |
| `dachshund` | Dachshund (Teckel) | fila 11 |
| `boxer` | Boxer | fila 12 |
| `rottweiler` | Rottweiler | fila 13 |
| `yorkshire-terrier` | Yorkshire Terrier | fila 14 |
| `shih-tzu` | Shih Tzu | fila 15 |
| `doberman` | Doberman | fila 16 |
| `gran-danes` | Gran Danés | fila 17 |
| `pug` | Pug (Carlino) | fila 18 |
| `cocker-spaniel-ingles` | Cocker Spaniel Inglés | fila 19 |
| `schnauzer-miniatura` | Schnauzer Miniatura | fila 20 |
| `san-bernardo` | San Bernardo | fila 21 |
| `bichon-maltes` | Bichón Maltés | fila 22 |
| `jack-russell-terrier` | Jack Russell Terrier | fila 23 |
| `akita-inu` | Akita Inu | fila 24 |
| `galgo` | Galgo Español / Greyhound | fila 25 |
| `pastor-australiano` | Pastor Australiano | fila 26 |
| `bulldog-ingles` | Bulldog Inglés | fila 27 |
| `dalmata` | Dálmata | fila 28 |
| `basset-hound` | Basset Hound | fila 29 |
| `samoyedo` | Samoyedo | fila 30 |
| `terranova` | Terranova | fila 31 |
| `razas-por-tamano` | Razas por tamaño | columna "Tamaño", filas 2–31 (agrupación, sin texto nuevo) |

Estructura plana (sin subcarpetas). Confirmada por la persona (P1, 2026-12-03).

### Archivos a crear / modificar
- `api/bootstrap.py` (`SYNTHETIC_WIKI_DIRS`, `_check_synthetic_wiki`, docstring de `Components`)
- `tests/test_16_demo_wiki.py` (nuevo)
- `demo/wiki/_index.md` + 31 páginas `demo/wiki/<id>.md` según la tabla "Estructura de páginas" (datos)
- `demo/source/base_conocimiento_perros_wiki.xlsx` (movido desde la raíz, versionado; P2)
- `api/config.py`: solo verificación (CA4), sin cambios.
- No cambian: `api/gateway.py`, `api/chains.yaml`, `prompts/`, `messages/es-CL.yaml`, `tests/fixtures/wiki/`, `tests/test_15_bootstrap.py`.

### Cómo correr la app con la wiki demo (prueba manual)
```bash
# terminal 1 (API); la clave la exporta el shell; KB_CHAIN ausente = beta_free
export GEMINI_API_KEY=...
unset KB_CHAIN
mkdir -p logs/demo                      # P6: vacíos de la demo aparte
cd api && KB_WIKI_DIR=demo/wiki KB_LOGS_DIR=logs/demo uv run --with uvicorn uvicorn main:app --port 8000
# terminal 2 (web)
pnpm --dir web dev
```
- Abrir `http://localhost:3000` y probar las preguntas full, partial y none de la tabla de ejemplos.
- Si la API responde 503, revisar el log `kb.bootstrap` (código fijo). `free_chain_requires_synthetic_wiki` indica que `KB_WIKI_DIR` no apunta a `demo/wiki`.
- `uv run --with uvicorn` se mantiene hasta el plan de Docker (P3).

### Dependencias
Ninguna dependencia del proyecto (`api/pyproject.toml`, `uv.lock`, `web/package.json` no cambian).

| Herramienta de un solo uso | Versión | Licencia | Uso | Entra al proyecto |
| --- | --- | --- | --- | --- |
| `openpyxl` | 3.1.5 | MIT | leer el `.xlsx` una vez desde el scratchpad (`uv run --no-project --with openpyxl`) para redactar `demo/wiki/` | no |
| `uvicorn` | la que resuelva `uv` | BSD-3-Clause | prueba manual (`uv run --with uvicorn`), como en @15 | no (P3: hasta el plan de Docker) |

### Casos borde
- `KB_WIKI_DIR="demo/wiki/"` (barra final) o `./demo/wiki` → `resolve()` normaliza → aceptado.
- `KB_WIKI_DIR` relativo y API corrida desde `api/` → se une a `repo_root` (D2), aceptado.
- `KB_ROOT` relativo → se resuelve contra el cwd (@04 P6); con `cd api` y `KB_ROOT=.` la raíz sería `api/` y la guardia buscaría `api/demo/wiki` → rechazo o `wiki_unavailable`. Recomendación: no definir `KB_ROOT` en la prueba manual.
- `KB_WIKI_DIR=demo/wiki` pero la carpeta no existe → la guardia pasa (compara rutas) y luego `WikiReader` falla → `wiki_unavailable` (@15 CA6).
- Symlink fuera de la raíz que apunta a `demo/wiki` → `resolve()` lo sigue → aceptado (mismo comportamiento que @15 con `tests/fixtures/wiki`).
- `demo/wiki` misma es un symlink hacia `wiki/` → rechazado por D1b (cierra el hueco heredado de @15; caso de CA3).
- Página de `demo/wiki` con `status: draft` → @06 agrega " (draft)" al título; por P4 las páginas demo no llevan `status`.
- Preguntas sin cobertura de la demo → `KB_LOGS_DIR=logs/demo` (P6; ignorada por `logs/*`), separadas de `logs/gaps.jsonl`.
- Cadena con `require_no_training: true` → no hay guardia (sin cambios respecto de @15).

### Fuera de alcance de este ticket
- @18 sugerido (`/spec-creator @new`): `eval_harness.build_pipeline(chain)` reusando `bootstrap.build_components` + preguntas de eval full/partial/none (antes sugerido como @16 en el plan @15 y como @17 aquí; @17 pasó a ser "Pantalla de chat y textos").
- Cambiar el valor por defecto de `KB_WIKI_DIR` (sigue en `tests/fixtures/wiki`, @04).
- Docker Compose, Caddy, `.env.example`, CI.
- Usar la wiki real con cualquier cadena; relajar la regla 8; cambiar `chains.yaml` o el validador de `gateway.py`.
- Que la app lea Excel u otros formatos distintos de Markdown.

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @16`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [x] Estructura de páginas (P1) confirmada por la persona antes de redactar `demo/wiki/`.
- [ ] La persona confirma que `demo/wiki/` contiene solo datos ficticios (regla 8: el contenido va a un proveedor que puede entrenar).
- [x] `make lint` en verde.
- [x] Tests escritos con `/test-writer @16` (al menos uno por CA, etiquetados `@16 CAx`) — `make test` en verde, incluidos los de @15 sin cambios.
- [x] `/eval-runner @16`: no aplica (no toca navigator, coverage, answer, prompts ni gateway; la eval llega en @18). Se reemplaza por la prueba manual de la sección 2.
- [x] `/code-reviewer @16` sin hallazgos bloqueantes.
- [x] `git status` sin `.xlsx` en la raíz (movido a `demo/source/`, P2) y sin `openpyxl` en `api/pyproject.toml` / `api/uv.lock`.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@16]`.
- [ ] Aceptación del funcional: prueba manual local con `KB_WIKI_DIR=demo/wiki` y `beta_free` (full, partial, none).

## 4. Trazabilidad
| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `api/bootstrap.py` | `SYNTHETIC_WIKI_DIRS` | CA1 CA3 | hecho |
| código | `api/bootstrap.py` | `_check_synthetic_wiki()` | CA1 CA2 CA3 | hecho |
| código | `api/bootstrap.py` | docstring `Components` ("future eval pipeline", sin id) | D5 (forma) | hecho |
| código | `api/config.py` | `_override()` — existente @04 · sin cambios (guardia de regresión) | CA4 | existente |
| datos | `demo/wiki/_index.md` | índice con id, título y línea por página | CA5 CA6 | hecho |
| datos | `demo/wiki/<id>.md` | las 31 páginas de "Estructura de páginas" | CA5 CA6 | hecho |
| datos | `demo/source/base_conocimiento_perros_wiki.xlsx` | movido desde la raíz (P2), referido en `sources:` | D3 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca1_demo_wiki_accepted_with_free_chain` | CA1 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca2_fixtures_wiki_still_accepted` | CA2 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca3_other_dirs_rejected` (parametrizado) + `test_16_ca3_allowed_list_is_fixed` | CA3 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca4_wiki_dir_relative_to_repo_root_not_cwd` | CA4 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca5_demo_wiki_loads_without_skipped` | CA5 | hecho |
| test | `tests/test_16_demo_wiki.py` | `test_16_ca6_index_lists_every_page_id` | CA6 | hecho |

## 5. Preguntas abiertas
Resueltas (2026-12-03, la persona acepta las recomendaciones):
- P1 · Estructura plana de 31 páginas (30 razas + `razas-por-tamano`) → tabla "Estructura de páginas", CA5.
- P2 · El `.xlsx` se mueve a `demo/source/` versionado → `sources:` del frontmatter.
- P3 · `uvicorn` no entra al runtime; `uv run --with uvicorn` hasta el plan de Docker.
- P4 · Frontmatter `id`, `title`, `sources`, `updated`; sin `status` ni `domain`/`access` → D3.
- P5 · Se endurece la guardia contra carpetas permitidas que sean symlink → D1b, CA3.
- P6 · Prueba manual con `KB_LOGS_DIR=logs/demo`.

Pendientes: ninguna.
