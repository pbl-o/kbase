"""Tests de @06: herramientas de lectura de la wiki (server/wiki_tools.py).

Sin red ni modelos. Todas las wikis son sintéticas y se construyen en tmp_path
(nunca contenido real de wiki/, regla 7). El módulo bajo prueba se importa
dentro de cada test para que su ausencia haga fallar cada test por separado.
"""

import ast
import importlib
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WIKI_TOOLS_PY = ROOT / "server" / "wiki_tools.py"

ALFA_TITLE = "Título Alfa"
BETA_TITLE = "Título Beta"
ALFA_BODY = "Cuerpo alfa línea 1\n\n--- no es cierre\núltima línea\n"
BETA_BODY = "Cuerpo beta.\n"
INDEX_TEXT = "# Índice sintético\r\n\r\n- alfa: página uno\n- beta: página dos\n"


def _wt():
    mod = importlib.import_module("wiki_tools")
    assert Path(mod.__file__).resolve() == WIKI_TOOLS_PY
    return mod


# --------------------------------------------------------------------------
# Constructor de wikis sintéticas
# --------------------------------------------------------------------------


def _page(page_id, title, body="Cuerpo.\n", extra=""):
    return f"---\nid: {page_id}\ntitle: {title}\n{extra}---\n{body}"


def _write(path: Path, content) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_bytes(content.encode("utf-8"))
    return path


def _ca1_wiki(wiki: Path) -> Path:
    """Wiki de CA1: _index.md, .gitkeep, notas.txt, dom-a/alfa.md, dom-b/beta.md."""
    wiki.mkdir(parents=True, exist_ok=True)
    _write(wiki / "_index.md", INDEX_TEXT)
    _write(wiki / ".gitkeep", "")
    _write(wiki / "notas.txt", "no es una página\n")
    _write(
        wiki / "dom-a" / "alfa.md",
        _page("alfa", ALFA_TITLE, ALFA_BODY, "status: approved\nupdated: 2026-01-01\n"),
    )
    _write(wiki / "dom-b" / "beta.md", _page("beta", BETA_TITLE, BETA_BODY))
    return wiki


def _ids(reader):
    return tuple(p.id for p in reader.list_pages())


# --------------------------------------------------------------------------
# CA1 · Listado
# --------------------------------------------------------------------------


def test_06_ca1_list_pages_sorted_relative(tmp_path):
    """@06 CA1 list_pages ordenado por id, rutas relativas POSIX, sin _index ni no-.md."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    # Archivo oculto .md: tampoco cuenta.
    _write(wiki / ".oculto.md", _page("oculto", "Oculto"))

    reader = wt.WikiReader(wiki)

    assert reader.list_pages() == (
        wt.PageMeta("alfa", ALFA_TITLE, "dom-a/alfa.md"),
        wt.PageMeta("beta", BETA_TITLE, "dom-b/beta.md"),
    )
    assert reader.skipped == ()


# --------------------------------------------------------------------------
# CA2 · Lectura y marca draft
# --------------------------------------------------------------------------


def test_06_ca2_read_page_body_and_draft_title(tmp_path):
    """@06 CA2 read_page devuelve el cuerpo exacto; draft lleva '(draft)' en el título."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    _write(
        wiki / "dom-c" / "gamma.md", _page("gamma", "Gamma", "G.\n", "status: draft\n")
    )
    _write(
        wiki / "dom-c" / "delta.md",
        _page("delta", "Delta", "D.\n", "status: approved\n"),
    )
    _write(
        wiki / "dom-c" / "epsilon.md",
        _page("epsilon", "Epsilon", "E.\n", "status: review\n"),
    )

    reader = wt.WikiReader(wiki)

    assert reader.read_page("alfa") == wt.Page(
        id="alfa", title=ALFA_TITLE, path="dom-a/alfa.md", text=ALFA_BODY
    )
    # Sin status: título sin marca.
    assert reader.read_page("beta").title == BETA_TITLE

    metas = {m.id: m for m in reader.list_pages()}
    assert metas["gamma"].title == "Gamma (draft)"
    assert reader.read_page("gamma") == wt.Page(
        "gamma", "Gamma (draft)", "dom-c/gamma.md", "G.\n"
    )
    assert metas["delta"].title == "Delta"
    assert reader.read_page("delta") == wt.Page(
        "delta", "Delta", "dom-c/delta.md", "D.\n"
    )
    assert metas["epsilon"].title == "Epsilon"
    assert reader.read_page("epsilon").title == "Epsilon"


# --------------------------------------------------------------------------
# CA3 · Ids inválidos o ajenos
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "secret",
        "inexistente",
        "",
        "../secret",
        "/etc/passwd",
        "dom-a/alfa",
        "alfa.md",
        "%2e%2e%2fsecret",
        "..%2fsecret",
        "Alfa",
        " alfa",
        123,
        None,
    ],
)
def test_06_ca3_invalid_or_outside_ids_not_found(tmp_path, bad_id):
    """@06 CA3 ids inválidos, inexistentes o fuera de la wiki → PageNotFound sin rutas."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    _write(tmp_path / "secret.md", _page("secret", "Secreto", "SECRETO_FUERA\n"))

    reader = wt.WikiReader(wiki)

    with pytest.raises(wt.PageNotFound) as exc:
        reader.read_page(bad_id)
    msg = str(exc.value)
    assert str(wiki) not in msg
    assert str(tmp_path) not in msg
    assert "SECRETO_FUERA" not in msg


# --------------------------------------------------------------------------
# CA4 · Symlinks
# --------------------------------------------------------------------------


def test_06_ca4_symlinks_not_followed(tmp_path):
    """@06 CA4 symlinks de archivo, directorio e índice no se siguen; raíz symlink sí."""
    wt = _wt()
    outside = tmp_path / "outside"
    secret = _write(outside / "secret.md", _page("secret", "Secreto", "SECRETO\n"))
    ext_dir = outside / "extdir"
    _write(ext_dir / "externa.md", _page("externa", "Externa"))
    ext_index = _write(outside / "index.md", "# índice externo\n")

    wiki = tmp_path / "wiki"
    _write(wiki / "dom-a" / "alfa.md", _page("alfa", ALFA_TITLE, ALFA_BODY))
    (wiki / "link.md").symlink_to(secret)
    (wiki / "dom-c").symlink_to(ext_dir, target_is_directory=True)
    (wiki / "_index.md").symlink_to(ext_index)

    reader = wt.WikiReader(wiki)

    assert _ids(reader) == ("alfa",)
    for page_id in ("secret", "externa"):
        with pytest.raises(wt.PageNotFound):
            reader.read_page(page_id)
    assert wt.SkippedFile("link.md", "symlink") in reader.skipped
    assert wt.SkippedFile("dom-c", "symlink") in reader.skipped
    with pytest.raises(wt.WikiIndexMissing):
        reader.read_index()

    # wiki_dir que es symlink a un directorio real: se lee normalmente.
    real = _ca1_wiki(tmp_path / "real-wiki")
    root_link = tmp_path / "wiki-link"
    root_link.symlink_to(real, target_is_directory=True)

    linked = wt.WikiReader(root_link)
    assert linked.list_pages() == (
        wt.PageMeta("alfa", ALFA_TITLE, "dom-a/alfa.md"),
        wt.PageMeta("beta", BETA_TITLE, "dom-b/beta.md"),
    )
    assert linked.read_page("alfa").text == ALFA_BODY
    assert linked.read_index() == INDEX_TEXT
    assert linked.skipped == ()


# --------------------------------------------------------------------------
# CA5 · Archivos mal formados
# --------------------------------------------------------------------------


MALFORMED_CASES = [
    ("sin_frontmatter", "# Mala\nid: mala\ntitle: Mala\n", "no_frontmatter"),
    ("archivo_vacio", "", "no_frontmatter"),
    ("sin_cierre", "---\nid: mala\ntitle: Mala\nCuerpo.\n", "no_frontmatter"),
    (
        "yaml_invalido",
        "---\nid: [mala\ntitle: Mala\n---\nCuerpo.\n",
        "invalid_frontmatter",
    ),
    (
        "etiqueta_python",
        "---\nid: !!python/object/apply:os.getcwd []\ntitle: Mala\n---\nCuerpo.\n",
        "invalid_frontmatter",
    ),
    ("no_mapa_lista", "---\n- mala\n- otra\n---\nCuerpo.\n", "invalid_frontmatter"),
    ("no_mapa_escalar", "---\nsolo texto\n---\nCuerpo.\n", "invalid_frontmatter"),
    ("frontmatter_vacio", "---\n---\nCuerpo.\n", "invalid_frontmatter"),
    ("id_ausente", "---\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_entero", "---\nid: 123\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_mayusculas", "---\nid: Mala\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_guion_bajo", "---\nid: mala_id\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_doble_guion", "---\nid: mala--id\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_guion_inicial", "---\nid: -mala\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("id_ruta", "---\nid: ../secret\ntitle: Mala\n---\nCuerpo.\n", "invalid_id"),
    ("title_ausente", "---\nid: mala\n---\nCuerpo.\n", "missing_title"),
    ("title_no_texto", "---\nid: mala\ntitle: 123\n---\nCuerpo.\n", "missing_title"),
    ("title_lista", "---\nid: mala\ntitle: [a, b]\n---\nCuerpo.\n", "missing_title"),
    ("title_vacio", '---\nid: mala\ntitle: ""\n---\nCuerpo.\n', "missing_title"),
    ("no_utf8", b"---\nid: mala\ntitle: T\xe9tulo\n---\nCuerpo \xff.\n", "not_utf8"),
]


@pytest.mark.parametrize(
    ("content", "reason"),
    [(c, r) for _, c, r in MALFORMED_CASES],
    ids=[name for name, _, _ in MALFORMED_CASES],
)
def test_06_ca5_malformed_files_skipped(tmp_path, content, reason):
    """@06 CA5 archivos mal formados se omiten con su razón sin hacer fallar la construcción."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    _write(wiki / "dom-x" / "mala.md", content)

    reader = wt.WikiReader(wiki)

    assert _ids(reader) == ("alfa", "beta")
    assert "dom-x/mala.md" not in {p.path for p in reader.list_pages()}
    assert wt.SkippedFile("dom-x/mala.md", reason) in reader.skipped
    with pytest.raises(wt.PageNotFound):
        reader.read_page("mala")


# --------------------------------------------------------------------------
# CA6 · Acceso sin filtro (D5)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "access_line",
    [
        "",
        "access: staff\n",
        "access: [staff]\n",
        "access: [specialist:dom-a]\n",
        "access: [public]\n",
    ],
    ids=["ausente", "no_lista", "staff", "specialist", "public"],
)
def test_06_ca6_access_not_filtered_in_beta(tmp_path, access_line):
    """@06 CA6 en la Beta no se filtra por access: toda página válida es legible."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    _write(
        wiki / "dom-a" / "interna.md", _page("interna", "Interna", "I.\n", access_line)
    )

    reader = wt.WikiReader(wiki)

    assert _ids(reader) == ("alfa", "beta", "interna")
    assert reader.read_page("interna") == wt.Page(
        "interna", "Interna", "dom-a/interna.md", "I.\n"
    )
    assert reader.skipped == ()


# --------------------------------------------------------------------------
# CA7 · Id duplicado (D3)
# --------------------------------------------------------------------------


def test_06_ca7_duplicate_ids_excluded(tmp_path):
    """@06 CA7 ids duplicados excluyen a todas las páginas involucradas."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    _write(wiki / "dom-a" / "uno.md", _page("repetida", "Uno"))
    _write(wiki / "dom-b" / "dos.md", _page("repetida", "Dos"))

    reader = wt.WikiReader(wiki)

    assert _ids(reader) == ("alfa", "beta")
    with pytest.raises(wt.PageNotFound):
        reader.read_page("repetida")
    assert wt.SkippedFile("dom-a/uno.md", "duplicate_id") in reader.skipped
    assert wt.SkippedFile("dom-b/dos.md", "duplicate_id") in reader.skipped


# --------------------------------------------------------------------------
# CA8 · Índice (D7)
# --------------------------------------------------------------------------


def test_06_ca8_read_index(tmp_path):
    """@06 CA8 read_index devuelve _index.md exacto; sin índice → WikiIndexMissing."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    assert wt.WikiReader(wiki).read_index() == INDEX_TEXT

    bare = tmp_path / "sin-indice"
    _write(bare / "dom-a" / "alfa.md", _page("alfa", ALFA_TITLE, ALFA_BODY))
    with pytest.raises(wt.WikiIndexMissing) as exc:
        wt.WikiReader(bare).read_index()
    assert str(tmp_path) not in str(exc.value)


# --------------------------------------------------------------------------
# CA9 · Raíz de la wiki
# --------------------------------------------------------------------------


def test_06_ca9_wiki_root_missing_or_empty(tmp_path):
    """@06 CA9 raíz inexistente o archivo → WikiUnavailable; solo .gitkeep → wiki vacía."""
    wt = _wt()
    with pytest.raises(wt.WikiUnavailable) as exc:
        wt.WikiReader(tmp_path / "no-existe")
    assert str(tmp_path) not in str(exc.value)

    as_file = _write(tmp_path / "archivo", "no es directorio\n")
    with pytest.raises(wt.WikiUnavailable) as exc:
        wt.WikiReader(as_file)
    assert str(tmp_path) not in str(exc.value)

    empty = tmp_path / "vacia"
    _write(empty / ".gitkeep", "")
    reader = wt.WikiReader(empty)
    assert reader.list_pages() == ()
    assert reader.skipped == ()
    with pytest.raises(wt.WikiIndexMissing):
        reader.read_index()


# --------------------------------------------------------------------------
# CA10 · Instantánea (D2)
# --------------------------------------------------------------------------


def test_06_ca10_snapshot_at_construction(tmp_path):
    """@06 CA10 tras construir, cambios en disco no afectan lo leído."""
    wt = _wt()
    wiki = _ca1_wiki(tmp_path / "wiki")
    reader = wt.WikiReader(wiki)

    _write(wiki / "dom-a" / "alfa.md", _page("alfa", "Otro", "CAMBIADO\n"))
    os.remove(wiki / "dom-b" / "beta.md")
    os.remove(wiki / "_index.md")

    assert reader.read_page("alfa").text == ALFA_BODY
    assert reader.read_page("alfa").title == ALFA_TITLE
    assert reader.read_page("beta") == wt.Page(
        "beta", BETA_TITLE, "dom-b/beta.md", BETA_BODY
    )
    assert reader.read_index() == INDEX_TEXT


# --------------------------------------------------------------------------
# CA11 · Aislamiento
# --------------------------------------------------------------------------

ALLOWED_IMPORTS = {
    "__future__",
    "collections",
    "dataclasses",
    "os",
    "pathlib",
    "re",
    "typing",
    "yaml",
}
FORBIDDEN_IMPORTS = {
    "logging",
    "gateway",
    "providers",
    "config",
    "messages",
    "httpx",
    "socket",
    "http",
    "urllib",
    "requests",
}


def test_06_ca11_allowed_imports_only():
    """@06 CA11 wiki_tools solo importa módulos permitidos y marca '# @06 CA11'."""
    assert WIKI_TOOLS_PY.is_file(), "falta server/wiki_tools.py"
    source = WIKI_TOOLS_PY.read_text(encoding="utf-8")
    tree = ast.parse(source)

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no se permiten imports relativos"
            imported.add((node.module or "").split(".")[0])

    assert imported <= ALLOWED_IMPORTS, imported - ALLOWED_IMPORTS
    assert not imported & FORBIDDEN_IMPORTS
    assert "# @06 CA11" in source
