"""Tests de @29: contrato de la wiki (`python -m wiki_contract <dir>`).

Sin red ni modelos. Las wikis son sintéticas y se construyen en `tmp_path`;
solo CA10 usa una copia de `wiki/demo` (ficticia, @16). El módulo bajo prueba
se importa dentro de cada test para que la recolección no falle antes de que
exista. `main()` recibe siempre `out` y `err` explícitos.
"""

from __future__ import annotations

import ast
import importlib
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
CONTRACT_PY = SERVER / "wiki_contract.py"
WIKI_README = ROOT / "wiki" / "README.md"
DEMO_WIKI = ROOT / "wiki" / "demo"

INVALID_ARGUMENTS = "wiki_contract: invalid_arguments\n"
WIKI_UNAVAILABLE = "wiki_contract: wiki_unavailable\n"

READER_CODES = {
    "symlink",
    "not_utf8",
    "no_frontmatter",
    "invalid_frontmatter",
    "invalid_id",
    "missing_title",
    "duplicate_id",
}
EXPECTED_CODES = READER_CODES | {
    "reader_error",
    "missing_domain",
    "invalid_domain",
    "missing_access",
    "invalid_access",
    "missing_sources",
    "invalid_sources",
    "missing_updated",
    "invalid_updated",
    "invalid_status",
    "invalid_type",
    "index_missing",
    "index_bad_line",
    "index_unknown_id",
    "index_duplicate_id",
    "not_in_index",
}

# Frontmatter que cumple el perfil `official`, una línea YAML por campo.
VALID_FIELDS = {
    "domain": "domain: ventas",
    "access": "access: [public]",
    "sources": 'sources: ["origen sintético"]',
    "updated": "updated: 2026-12-03",
}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _wc():
    mod = importlib.import_module("wiki_contract")
    assert Path(mod.__file__).resolve() == CONTRACT_PY
    return mod


def _wt():
    return importlib.import_module("wiki_tools")


def _run(*argv) -> tuple[int, str, str]:
    """Corre main() con flujos propios; un SystemExit propagado es una falla."""
    out, err = io.StringIO(), io.StringIO()
    try:
        code = _wc().main([str(a) for a in argv], out=out, err=err)
    except SystemExit as exc:
        pytest.fail(f"main() propagó SystemExit({exc.code!r})")
    assert type(code) is int
    return code, out.getvalue(), err.getvalue()


def _run_module(*argv) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "wiki_contract", *map(str, argv)],
        cwd=SERVER,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def _page(page_id: str, extra: str = "", title: str = "Sintética", **fields) -> str:
    """Página válida; `campo=None` quita la línea y `campo="..."` la reemplaza."""
    lines = {**VALID_FIELDS, **fields}
    body = "".join(f"{line}\n" for line in lines.values() if line is not None)
    return f"---\nid: {page_id}\ntitle: {title}\n{body}{extra}---\nCuerpo.\n"


def _index(*ids: str) -> str:
    return "# Índice\n\n" + "".join(f"- {i}: descripción sintética\n" for i in ids)


def _valid_wiki(wiki: Path) -> Path:
    _write(wiki / "alfa.md", _page("alfa"))
    _write(wiki / "dom" / "beta.md", _page("beta"))
    _write(wiki / "_index.md", _index("alfa", "beta"))
    return wiki


def _lines(*errors: tuple[str, str]) -> str:
    """Salida esperada: ordenada por (ruta, código), sin deduplicar."""
    return "".join(f"{path}: {code}\n" for path, code in sorted(errors))


def _assert_errors(wiki: Path, *errors: tuple[str, str], profile: str | None = None):
    args = [wiki] if profile is None else [wiki, "--profile", profile]
    assert _run(*args) == (1 if errors else 0, _lines(*errors), "")


def _case_wiki(wiki: Path, cases: list[tuple[dict[str, str | None], list[str]]]):
    """Una página por caso, todas listadas en el índice; devuelve los errores."""
    ids, errors = [], []
    for n, (fields, codes) in enumerate(cases):
        page_id = f"caso-{n:02d}"
        ids.append(page_id)
        _write(wiki / f"{page_id}.md", _page(page_id, **fields))
        errors += [(f"{page_id}.md", code) for code in codes]
    _write(wiki / "_index.md", _index(*ids))
    # Todos los casos deben llegar al contrato: ninguno lo omite el lector.
    reader = _wt().WikiReader(wiki)
    assert reader.skipped == ()
    assert len(reader.list_pages()) == len(cases)
    return errors


def _field_cases(field: str, values: list[str], codes: list[str]):
    return [({field: f"{field}: {value}"}, codes) for value in values]


def _tree(wiki: Path) -> dict[str, bytes | str | None]:
    """Rutas relativas y bytes; los symlinks se comparan por su destino."""
    tree: dict[str, bytes | str | None] = {}
    for path in wiki.rglob("*"):
        rel = path.relative_to(wiki).as_posix()
        if path.is_symlink():
            tree[rel] = str(path.readlink())
        else:
            tree[rel] = path.read_bytes() if path.is_file() else None
    return tree


def _readme_section(name: str) -> str:
    text = WIKI_README.read_text(encoding="utf-8")
    match = re.search(
        rf"^## {re.escape(name)}[ \t]*\n(.*?)(?=^## |\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert match, f"falta la sección '## {name}' en wiki/README.md"
    return match.group(1)


# --------------------------------------------------------------------------
# CA1 · Comando y códigos de salida
# --------------------------------------------------------------------------


def test_29_ca1_exit_codes_and_subprocess(tmp_path):
    """@29 CA1 0 si cumple, 1 con errores, 2 sin wiki; igual con -m wiki_contract."""
    good = _valid_wiki(tmp_path / "buena")
    bad = _valid_wiki(tmp_path / "mala")
    _write(bad / "alfa.md", _page("alfa", domain=None))
    empty = tmp_path / "vacia"
    _write(empty / "_index.md", "# Índice sin entradas\n")
    missing = tmp_path / "no-existe"
    not_a_dir = _write(tmp_path / "archivo.md", _page("alfa"))

    bad_result = (1, "alfa.md: missing_domain\n", "")
    unavailable = (2, "", WIKI_UNAVAILABLE)

    assert _run(good) == (0, "", "")
    assert _run(good, "--profile", "official") == (0, "", "")
    assert _run(empty) == (0, "", "")
    assert _run(bad) == bad_result
    assert _run(missing) == unavailable
    assert _run(not_a_dir) == unavailable

    assert _run_module(good) == (0, "", "")
    assert _run_module(bad) == bad_result
    assert _run_module(missing) == unavailable
    assert _run_module() == (2, "", INVALID_ARGUMENTS)

    wc = _wc()
    assert wc.check_wiki(good) == ()
    assert wc.check_wiki(bad) == (wc.ContractError("alfa.md", "missing_domain"),)
    with pytest.raises(_wt().WikiUnavailable):
        wc.check_wiki(missing)
    with pytest.raises(ValueError):
        wc.check_wiki(good, profile="otro")


def test_29_ca1_invalid_arguments_and_help(tmp_path):
    """@29 CA1 argumentos inválidos: una línea fija sin eco; --help sale con 0."""
    wiki = _valid_wiki(tmp_path / "wiki")
    extra = tmp_path / "ruta-sobrante"

    for argv in (
        [],
        [wiki, extra],
        [wiki, "--desconocida"],
        [wiki, f"--desconocida={extra}"],
        [wiki, "--profile", "otro"],
        [wiki, "--profile", extra],
        [wiki, "--profile"],
        [wiki, "--prof", "demo"],  # allow_abbrev=False
        ["--profile", "demo"],
    ):
        code, out, err = _run(*argv)
        assert (code, out, err) == (2, "", INVALID_ARGUMENTS), argv
        assert str(tmp_path) not in out + err

    for argv in (["--help"], [wiki, "--help"]):
        code, out, err = _run(*argv)
        assert (code, err) == (0, "")
        assert "--profile" in out


# --------------------------------------------------------------------------
# CA2 · Formato de salida
# --------------------------------------------------------------------------


def _marked_wiki(wiki: Path) -> tuple[list[str], list[tuple[str, str]]]:
    """Wiki con errores y una marca única en cada lugar con texto."""
    marks = [f"marca{n}zq" for n in range(8)]
    _write(
        wiki / "x.md",
        _page(
            "x",
            title=f"Título {marks[0]}",
            domain=f'domain: "No Kebab {marks[1]}"',
            access=f"access: [{marks[2]}]",
            updated=f"updated: {marks[3]}",
            extra=f"status: {marks[4]}\n",
        )
        + f"{marks[5]}\n",
    )
    # "x.md.md" ordena distinto por (ruta, código) que por línea completa.
    _write(wiki / "x.md.md", _page("x-dos", sources=None))
    _write(wiki / "dom" / "omitida.md", f"sin frontmatter {marks[6]}\n")
    _write(
        wiki / "_index.md",
        f"# Índice {marks[7]}\n"
        f"- x: descripción {marks[7]}\n"
        f"* x - {marks[7]}\n"
        f"- {marks[7]}\n"
        f"- fantasma: {marks[7]}\n",
    )
    errors = [
        ("_index.md", "index_bad_line"),
        ("_index.md", "index_bad_line"),
        ("_index.md", "index_unknown_id"),
        ("dom/omitida.md", "no_frontmatter"),
        ("x.md", "invalid_access"),
        ("x.md", "invalid_domain"),
        ("x.md", "invalid_status"),
        ("x.md", "invalid_updated"),
        ("x.md.md", "missing_sources"),
        ("x.md.md", "not_in_index"),
    ]
    return marks, errors


def test_29_ca2_output_format_no_text_no_abs_path(tmp_path):
    """@29 CA2 `<ruta>: <código>` ordenado, sin deduplicar, sin texto ni ruta absoluta."""
    wc = _wc()
    wiki = tmp_path / "wiki"
    marks, errors = _marked_wiki(wiki)

    for code, out, err in (_run(wiki), _run_module(wiki)):
        assert (code, out, err) == (1, _lines(*errors), "")
        for line in out.splitlines():
            path, found = line.rsplit(": ", 1)
            assert found in wc.CONTRACT_CODES
            assert not path.startswith("/")
        for secret in (str(tmp_path), *marks):
            assert secret not in out + err

    assert [(e.path, e.code) for e in wc.check_wiki(wiki)] == sorted(errors)


def test_29_ca2_odd_file_names_are_escaped(tmp_path):
    """@29 CA2 un nombre de archivo raro no parte la línea ni bota el comando."""
    wiki = tmp_path / "wiki"
    _write(wiki / "_index.md", "# Índice\n")
    _write(wiki / "x.md: symlink\ny.md", "sin frontmatter\n")
    _write(wiki / "z\udcff.md", "sin frontmatter\n")  # byte 0xff: no es UTF-8
    _write(wiki / "ñ.md", "sin frontmatter\n")

    def expected(accented: str) -> str:
        names = ("x.md: symlink\\ny.md", "z\\udcff.md", accented)
        return "".join(f"{name}: no_frontmatter\n" for name in names)

    assert _run(wiki) == (1, expected("ñ.md"), "")

    raw = io.BytesIO()
    out, err = io.TextIOWrapper(raw, encoding="ascii"), io.StringIO()
    assert _wc().main([str(wiki)], out=out, err=err) == 1
    out.flush()
    assert raw.getvalue().decode("ascii") == expected("\\xf1.md")
    assert err.getvalue() == ""


def test_29_ca2_wiki_tree_unchanged(tmp_path):
    """@29 CA2 el contrato no escribe, mueve ni borra nada en <dir>."""
    good = _valid_wiki(tmp_path / "buena")
    bad = tmp_path / "mala"
    _marked_wiki(bad)
    _write(bad / "notas.txt", "no es página\n")
    (bad / "enlace.md").symlink_to(good / "alfa.md")

    for wiki, expected in ((good, 0), (bad, 1)):
        before = _tree(wiki)
        assert before
        for profile in ("official", "demo"):
            assert _run(wiki, "--profile", profile)[0] == expected
        assert _tree(wiki) == before


# --------------------------------------------------------------------------
# CA3 y CA4 · WikiReader
# --------------------------------------------------------------------------


def test_29_ca3_reader_skipped_are_errors(tmp_path):
    """@29 CA3 cada SkippedFile da una línea, sin errores de frontmatter ni de índice."""
    wiki = tmp_path / "wiki"
    outside = _write(tmp_path / "fuera" / "destino.md", _page("destino"))
    _write(wiki / "valida.md", _page("valida"))
    _write(wiki / "_index.md", _index("valida"))
    (wiki / "enlace.md").symlink_to(outside)
    (wiki / "carpeta-enlace").symlink_to(outside.parent, target_is_directory=True)
    _write(wiki / "latin.md", b"---\nid: latin\ntitle: \xe1\xff\n---\n")
    _write(wiki / "plana.md", "sin frontmatter\n")
    _write(wiki / "rota.md", "---\nid: [sin cierre\n---\n")
    _write(wiki / "id-malo.md", "---\nid: No Kebab\ntitle: T\n---\n")
    _write(wiki / "sin-titulo.md", "---\nid: sin-titulo\n---\n")
    _write(wiki / "dup-a.md", "---\nid: repetida\ntitle: T\n---\n")
    _write(wiki / "sub" / "dup-b.md", "---\nid: repetida\ntitle: T\n---\n")

    expected = [
        ("carpeta-enlace", "symlink"),
        ("dup-a.md", "duplicate_id"),
        ("enlace.md", "symlink"),
        ("id-malo.md", "invalid_id"),
        ("latin.md", "not_utf8"),
        ("plana.md", "no_frontmatter"),
        ("rota.md", "invalid_frontmatter"),
        ("sin-titulo.md", "missing_title"),
        ("sub/dup-b.md", "duplicate_id"),
    ]
    skipped = [(s.path, s.reason) for s in _wt().WikiReader(wiki).skipped]
    assert skipped == expected
    assert {reason for _, reason in skipped} == READER_CODES

    _assert_errors(wiki, *skipped)
    _assert_errors(wiki, *skipped, profile="demo")


def test_29_ca4_reader_exception_is_reader_error(tmp_path, monkeypatch):
    """@29 CA4 si WikiReader lanza algo no previsto, solo `.: reader_error`."""
    wiki = _valid_wiki(tmp_path / "wiki")
    _write(wiki / "alfa.md", _page("alfa", domain=None))
    mark = "marca-excepcion-9x"
    _wc()

    for exc_type in (RuntimeError, ValueError, RecursionError, OSError):

        def boom(self, *args, _exc_type=exc_type, **kwargs):
            raise _exc_type(f"{mark} {wiki}")

        monkeypatch.setattr(_wt().WikiReader, "__init__", boom)
        code, out, err = _run(wiki)
        assert (code, out) == (1, ".: reader_error\n"), exc_type
        for secret in (mark, "Traceback", str(tmp_path)):
            assert secret not in out + err


def test_29_ca4_second_read_exception_names_page(tmp_path, monkeypatch):
    """@29 CA4 si falla la segunda lectura, solo esa página da reader_error."""
    wc = _wc()
    wiki = tmp_path / "wiki"
    mark = "marca-excepcion-7k"
    # La página que falla tiene además errores de frontmatter que no deben salir.
    _write(wiki / "dom" / "falla.md", _page("falla", domain=None, sources=None))
    _write(wiki / "otra.md", _page("otra", domain=None))
    _write(wiki / "_index.md", _index("otra", "fantasma"))
    rest = [
        ("_index.md", "index_unknown_id"),
        ("dom/falla.md", "not_in_index"),
        ("otra.md", "missing_domain"),
    ]
    expected = (1, _lines(("dom/falla.md", "reader_error"), *rest))

    real = wc._read_frontmatter

    def flaky(raw):
        if b"id: falla" in raw:
            raise RuntimeError(f"{mark} {wiki}")
        return real(raw)

    with monkeypatch.context() as patch:
        patch.setattr(wc, "_read_frontmatter", flaky)
        code, out, err = _run(wiki)
    assert (code, out) == expected
    for secret in (mark, "Traceback", str(tmp_path)):
        assert secret not in out + err

    # Caso borde: la página desaparece entre las dos lecturas.
    reader_init = _wt().WikiReader.__init__

    def init_then_delete(self, *args, **kwargs):
        reader_init(self, *args, **kwargs)
        (wiki / "dom" / "falla.md").unlink()

    monkeypatch.setattr(_wt().WikiReader, "__init__", init_then_delete)
    code, out, err = _run(wiki)
    assert (code, out) == expected
    for secret in ("Traceback", str(tmp_path)):
        assert secret not in out + err


# --------------------------------------------------------------------------
# CA5 a CA7 · Frontmatter
# --------------------------------------------------------------------------


def test_29_ca5_domain_and_access(tmp_path):
    """@29 CA5 domain kebab-case y access como lista de niveles conocidos."""
    cases = [
        ({}, []),
        ({"domain": None}, ["missing_domain"]),
        ({"access": None}, ["missing_access"]),
        ({"domain": None, "access": None}, ["missing_access", "missing_domain"]),
        (
            {"domain": "domain: 7", "access": "access: 7"},
            ["invalid_access", "invalid_domain"],
        ),
        *_field_cases("domain", ["ventas", "post-venta-2"], []),
        *_field_cases("domain", ["null", "~", ""], ["missing_domain"]),
        *_field_cases(
            "domain",
            [
                "Ventas",
                '"ventas sur"',
                '"ventas\\n"',
                '""',
                "-ventas",
                "ventas_sur",
                "123",
                "false",
                "[ventas]",
            ],
            ["invalid_domain"],
        ),
        *_field_cases(
            "access",
            [
                "[public]",
                "[staff]",
                '["specialist:ventas"]',
                '[public, staff, "specialist:post-venta"]',
            ],
            [],
        ),
        *_field_cases("access", ["null", ""], ["missing_access"]),
        *_field_cases(
            "access",
            [
                "public",
                "[]",
                "false",
                "{public: staff}",
                "[Public]",
                "[public, otro]",
                "[otro, nadie]",  # como máximo un error por campo
                '["public\\n"]',
                '["specialist:"]',
                '["specialist:Ventas"]',
                '["specialist:ventas\\n"]',
                "[specialist]",
                "[1]",
                "[null]",
                "[[public]]",
                "[{specialist: ventas}]",
            ],
            ["invalid_access"],
        ),
    ]
    wiki = tmp_path / "wiki"
    _assert_errors(wiki, *_case_wiki(wiki, cases))


def test_29_ca6_sources_and_updated(tmp_path):
    """@29 CA6 sources con texto y updated como fecha, con cualquier perfil."""
    cases = [
        ({}, []),
        ({"sources": None}, ["missing_sources"]),
        ({"updated": None}, ["missing_updated"]),
        ({"sources": None, "updated": None}, ["missing_sources", "missing_updated"]),
        *_field_cases("sources", ["[uno]", '["uno", "dos"]'], []),
        *_field_cases("sources", ["null", ""], ["missing_sources"]),
        *_field_cases(
            "sources",
            [
                "uno",
                "[]",
                '[""]',
                '["  "]',
                '["uno", "  "]',
                "[1]",
                "[null]",
                "[[uno]]",
                "{uno: dos}",
                "false",
            ],
            ["invalid_sources"],
        ),
        *_field_cases("updated", ["2026-12-03", '"2026-12-03"', '"2024-02-29"'], []),
        *_field_cases("updated", ["null", ""], ["missing_updated"]),
        *_field_cases(
            "updated",
            [
                '"2026-02-30"',
                '"03-12-2026"',
                '"20261203"',
                '"2026-12-03 10:00:00"',
                '"2026-12-03\\n"',
                '""',
                "2026-12-03 10:00:00",
                "2026-12-03T10:00:00Z",
                "20261203",
                "0",
                "false",
                "[2026-12-03]",
            ],
            ["invalid_updated"],
        ),
    ]
    wiki = tmp_path / "wiki"
    errors = _case_wiki(wiki, cases)
    _assert_errors(wiki, *errors)
    _assert_errors(wiki, *errors, profile="demo")


def test_29_ca7_optional_status_and_type(tmp_path):
    """@29 CA7 status y type opcionales con valores cerrados; otros campos, libres."""
    cases = [
        ({}, []),
        *_field_cases("status", ["null", "", "draft", "approved"], []),
        *_field_cases(
            "status",
            ["Draft", "published", '""', "false", "0", "[draft]"],
            ["invalid_status"],
        ),
        *_field_cases("type", ["null", "", "original"], []),
        *_field_cases(
            "type",
            ["crossover", "Original", '""', "false", "[original]"],
            ["invalid_type"],
        ),
        (
            {"status": "status: otro", "type": "type: crossover"},
            ["invalid_status", "invalid_type"],
        ),
        ({"otro": "otro: {libre: [1, 2]}", "tags": "tags: 7"}, []),
    ]
    wiki = tmp_path / "wiki"
    _assert_errors(wiki, *_case_wiki(wiki, cases))


# --------------------------------------------------------------------------
# CA8 y CA9 · _index.md
# --------------------------------------------------------------------------


def test_29_ca8_index_missing_and_bad_lines(tmp_path):
    """@29 CA8 índice ausente sin not_in_index; una index_bad_line por línea."""
    # Sin índice legible: ausente, symlink o no UTF-8.
    wiki = tmp_path / "sin-indice"
    _write(wiki / "alfa.md", _page("alfa"))
    _write(wiki / "beta.md", _page("beta", domain=None))
    index = wiki / "_index.md"
    missing = [("_index.md", "index_missing"), ("beta.md", "missing_domain")]
    _assert_errors(wiki, *missing)
    index.symlink_to(_write(tmp_path / "fuera.md", _index("alfa", "beta")))
    _assert_errors(wiki, *missing)
    index.unlink()
    _write(index, b"- alfa: \xff\xfe\n")
    _assert_errors(wiki, *missing)

    # Líneas permitidas.
    wiki = tmp_path / "lineas"
    _write(wiki / "menu.md", _page("menu"))
    index = wiki / "_index.md"
    allowed = [
        "# Título",
        "",
        "Un párrafo con - guion: adentro",
        "## Subtítulo",
        "- menu: bebidas: frías y calientes",
        "Un párrafo con - separador: que no es salto de línea",
        "-sin-espacio",
        "---",
        "**negrita**",
        "   ",
    ]
    for newline in ("\n", "\r\n"):
        _write(index, newline.join(allowed) + newline)
        _assert_errors(wiki)
        _write(index, newline.join(allowed))
        _assert_errors(wiki)

    # Líneas de entrada que no calzan: una por una y todas juntas.
    bad = [
        "* menu - bebidas",
        "* menu: bebidas",
        "+ menu: bebidas",
        "  - menu: bebidas",
        "  * menu: bebidas",
        "\t- menu: bebidas",
        "* * *",
        "- menu",
        "- menu:",
        "- menu: ",
        "- menu:bebidas",
        "- menu - bebidas",
        "- Menu: bebidas",
        "- menu_sur: bebidas",
        "- [menu]: bebidas",
        "- carta menu: bebidas",
    ]
    error = ("_index.md", "index_bad_line")
    for newline in ("\n", "\r\n"):
        for line in bad:
            _write(index, newline.join(["- menu: bebidas", line, "fin"]) + newline)
            assert _run(wiki) == (1, _lines(error), ""), line
        _write(index, newline.join(["- menu: bebidas", *bad]) + newline)
        _assert_errors(wiki, *[error] * len(bad))


def test_29_ca9_index_vs_pages(tmp_path):
    """@29 CA9 ids repetidos, ids desconocidos y páginas fuera del índice."""
    wiki = tmp_path / "wiki"
    _write(wiki / "alfa.md", _page("alfa"))
    _write(wiki / "dom" / "archivo.md", _page("beta"))  # el id no es el nombre
    _write(wiki / "gama.md", _page("gama"))
    _write(wiki / "omitida.md", "---\nid: omitida\n---\n")
    _write(
        wiki / "_index.md",
        "- alfa: uno\n"
        "- alfa: otra vez\n"
        "- alfa: y otra\n"
        "- fantasma: no existe\n"
        "- fantasma: repetido e inexistente\n"
        "- omitida: página que el lector omite\n"
        "- archivo: nombre de archivo, no id\n"
        "* gama: línea mala, no cuenta como entrada\n",
    )
    _assert_errors(
        wiki,
        ("_index.md", "index_bad_line"),
        ("_index.md", "index_duplicate_id"),
        ("_index.md", "index_duplicate_id"),
        ("_index.md", "index_duplicate_id"),
        ("_index.md", "index_unknown_id"),
        ("_index.md", "index_unknown_id"),
        ("_index.md", "index_unknown_id"),
        ("dom/archivo.md", "not_in_index"),
        ("gama.md", "not_in_index"),
        ("omitida.md", "missing_title"),
    )


# --------------------------------------------------------------------------
# CA10 · Perfil demo
# --------------------------------------------------------------------------


def test_29_ca10_demo_profile_and_demo_wiki_copy(tmp_path):
    """@29 CA10 demo relaja solo la ausencia de domain y access."""
    wiki = tmp_path / "wiki"
    _write(wiki / "sin.md", _page("sin", domain=None, access=None))
    _write(wiki / "nulos.md", _page("nulos", domain="domain:", access="access: null"))
    _write(wiki / "_index.md", _index("sin", "nulos"))
    _assert_errors(wiki, profile="demo")
    assert _wc().check_wiki(wiki, profile="demo") == ()

    _write(wiki / "mal.md", _page("mal", domain="domain: Mal", access="access: []"))
    _write(wiki / "resto.md", _page("resto", "type: otro\n", sources=None))
    _write(wiki / "plana.md", "sin frontmatter\n")
    _write(wiki / "_index.md", _index("sin", "nulos", "mal", "fantasma"))
    _assert_errors(
        wiki,
        ("_index.md", "index_unknown_id"),
        ("mal.md", "invalid_access"),
        ("mal.md", "invalid_domain"),
        ("plana.md", "no_frontmatter"),
        ("resto.md", "invalid_type"),
        ("resto.md", "missing_sources"),
        ("resto.md", "not_in_index"),
        profile="demo",
    )

    demo = tmp_path / "demo"
    shutil.copytree(DEMO_WIKI, demo)
    pages = [
        path.relative_to(demo).as_posix()
        for path in demo.rglob("*.md")
        if path.name != "_index.md"
    ]
    assert pages
    missing = [(page, f"missing_{f}") for page in pages for f in ("access", "domain")]
    _assert_errors(demo, profile="demo")
    _assert_errors(demo, *missing)


# --------------------------------------------------------------------------
# CA11 y CA12 · Reutilización y documentación
# --------------------------------------------------------------------------


def test_29_ca11_version_and_reuse():
    """@29 CA11 versión "1", mismos objetos de wiki_tools e imports acotados."""
    wc, wt = _wc(), _wt()
    assert wc.CONTRACT_VERSION == "1"
    assert wc.PAGE_ID_RE is wt.PAGE_ID_RE
    assert wc.INDEX_FILENAME is wt.INDEX_FILENAME
    assert wc.WikiReader is wt.WikiReader
    assert wc.PROFILES == ("official", "demo")
    assert wc.DEFAULT_PROFILE == "official"
    assert sorted(wc.CONTRACT_CODES) == sorted(EXPECTED_CODES)

    modules: set[str] = set()
    for node in ast.walk(ast.parse(CONTRACT_PY.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module
            modules.add(node.module.split(".")[0])
            if node.module == "wiki_tools":
                private = [a.name for a in node.names if a.name.startswith("_")]
                assert private == []
    assert "wiki_tools" in modules
    assert modules <= set(sys.stdlib_module_names) | {"yaml", "wiki_tools"}
    # Sin red, sin procesos y sin imports dinámicos que esquiven este análisis.
    assert not modules & {"socket", "ssl", "http", "urllib", "subprocess", "importlib"}


def test_29_ca12_readme_documents_contract():
    """@29 CA12 wiki/README.md documenta comando, códigos, perfiles e índice."""
    contract = _readme_section("Contrato")
    assert "server/wiki_contract.py" in contract
    assert "cd server && uv run python -m wiki_contract <dir>" in contract
    for exit_code in "012":
        assert re.search(rf"(?<!\w){exit_code}(?!\w)", contract), exit_code
    assert "official" in contract and "demo" in contract

    meanings = {}
    for line in contract.splitlines():
        row = re.match(r"\s*\|\s*`([a-z0-9_]+)`\s*\|\s*([^|]*?)\s*\|", line)
        if row:
            meanings[row.group(1)] = row.group(2)
    for code in _wc().CONTRACT_CODES:
        assert f"`{code}`" in contract, code
        assert meanings.get(code), f"{code} sin fila con significado en la tabla"

    pages = _readme_section("Páginas")
    for needle in ("server/wiki_contract.py", "server/wiki_tools.py", "@06"):
        assert needle in pages, needle

    index = " ".join(_readme_section("_index.md").split())
    for needle in ("`- <id>: <descripción>`", "sigue funcionando", "`index_missing`"):
        assert needle in index, needle

    readme = WIKI_README.read_text(encoding="utf-8")
    for folder in ("plans", "reports"):
        assert "docs/" + folder not in readme


# --------------------------------------------------------------------------
# CA13 · YAML que PyYAML no puede construir
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("updated: 2026-02-30", id="fecha-imposible"),
        pytest.param("extra: !!bool quizas", id="bool"),
        pytest.param("extra: !!timestamp x", id="timestamp"),
        pytest.param("extra: " + "[" * 5000, id="anidado"),
        pytest.param('extra: !!int ""', id="int-vacio"),
    ],
)
def test_29_ca13_impossible_yaml_is_skipped(tmp_path, line):
    """@29 CA13 la página mala se omite y el resto de la wiki sigue disponible."""
    wt = _wt()
    wiki = _valid_wiki(tmp_path / "wiki")
    _write(wiki / "mala.md", f"---\nid: mala\ntitle: Mala\n{line}\n---\nCuerpo.\n")

    try:
        reader = wt.WikiReader(wiki)
    except Exception as exc:  # noqa: BLE001 - es justo lo que CA13 prohíbe
        pytest.fail(f"WikiReader lanzó {type(exc).__name__}", pytrace=False)

    assert reader.skipped == (wt.SkippedFile("mala.md", "invalid_frontmatter"),)
    assert [p.id for p in reader.list_pages()] == ["alfa", "beta"]
    for page_id in ("alfa", "beta"):
        assert reader.read_page(page_id).text == "Cuerpo.\n"

    _assert_errors(wiki, ("mala.md", "invalid_frontmatter"))
