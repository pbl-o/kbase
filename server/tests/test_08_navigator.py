"""Tests de @08: navegador de la wiki (server/navigator.py) y clasificación (server/coverage.py).

Sin red ni modelos: se usa FakeGateway (tests/fakes.py). Wikis y prompts son
sintéticos y se construyen en tmp_path (nunca contenido real de wiki/, regla 7),
salvo CA10 b, que revisa los prompts reales del repo. Los límites (MAX_PAGES,
MAX_MISSING, MAX_MISSING_CHARS, NAV_TIER) se leen del módulo, no se escriben a mano.
Los módulos bajo prueba se importan dentro de cada test para que la ausencia de
uno solo haga fallar sus tests y no la colección del archivo completo.
"""

import ast
import importlib
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
NAVIGATOR_PY = API_DIR / "navigator.py"
COVERAGE_PY = API_DIR / "coverage.py"
REAL_PROMPTS = ROOT / "server" / "prompts"

QUESTION = "pregunta uno"
SELECT_ALFA_BETA = '{"pages": ["beta", "alfa"]}'
ASSESS_ALFA = '{"covered_by": ["alfa"], "missing": []}'


# --------------------------------------------------------------------------
# Importación de los módulos bajo prueba
# --------------------------------------------------------------------------


def _nav():
    mod = importlib.import_module("navigator")
    assert Path(mod.__file__).resolve() == NAVIGATOR_PY
    return mod


def _cov():
    mod = importlib.import_module("coverage")
    assert Path(mod.__file__).resolve() == COVERAGE_PY
    return mod


def _wt():
    return importlib.import_module("wiki_tools")


def _gw():
    return importlib.import_module("gateway")


def _base():
    return importlib.import_module("providers.base")


def _fakes():
    return importlib.import_module("fakes")


# --------------------------------------------------------------------------
# Wiki y prompts sintéticos
# --------------------------------------------------------------------------


def _write(path: Path, content) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_bytes(content.encode("utf-8"))
    return path


def _page(page_id, title, body):
    return f"---\nid: {page_id}\ntitle: {title}\n---\n{body}"


def _base_wiki(wiki: Path, index: bool = True) -> Path:
    """Wiki base del plan: _index.md (IDX), alfa, beta (dom-a) y gamma (dom-b)."""
    wiki.mkdir(parents=True, exist_ok=True)
    if index:
        _write(wiki / "_index.md", "IDX")
    _write(wiki / "dom-a" / "alfa.md", _page("alfa", "Alfa", "TXT-ALFA"))
    _write(wiki / "dom-a" / "beta.md", _page("beta", "Beta", "TXT-BETA"))
    _write(wiki / "dom-b" / "gamma.md", _page("gamma", "Gamma", "TXT-GAMMA"))
    return wiki


def _prompts(pdir: Path, select="SEL", assess="ASS") -> Path:
    pdir.mkdir(parents=True, exist_ok=True)
    _write(pdir / "navigator-select.md", select)
    _write(pdir / "navigator-assess.md", assess)
    return pdir


def _setup(tmp_path, script, index=True):
    """Construye wiki base, prompts sintéticos, FakeGateway y Navigator."""
    wiki = _base_wiki(tmp_path / "wiki", index=index)
    pdir = _prompts(tmp_path / "prompts")
    reader = _wt().WikiReader(wiki)
    gw = _fakes().FakeGateway(script=script)
    navigator = _nav().Navigator(gw, reader, pdir)
    return navigator, gw, reader


def _reply(text):
    return _fakes().Reply([text])


def _all_message_text(gw) -> str:
    return "\n".join(m["content"] for call in gw.calls for m in call["messages"])


def _assert_prefab(err, reason, tmp_path=None, forbidden=()):
    assert err.reason == reason
    assert str(err) == f"navigation failed: {reason}"
    assert err.__cause__ is None
    assert err.__suppress_context__ is True
    for text in forbidden:
        assert text not in str(err)
        assert text not in repr(err)
    if tmp_path is not None:
        assert str(tmp_path) not in str(err)
        assert str(tmp_path) not in repr(err)


# --------------------------------------------------------------------------
# CA1 · Paso 1, selección
# --------------------------------------------------------------------------


def test_08_ca1_select_call_and_message(tmp_path):
    """@08 CA1 primera llamada: tier fast, sin stream ni tools, SEL + mensaje de selección."""
    nav = _nav()
    navigator, gw, reader = _setup(
        tmp_path, [_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)]
    )
    navigator.retrieve(QUESTION)

    first = gw.calls[0]
    assert first["tier"] == "fast"
    assert first["tier"] == nav.NAV_TIER
    assert first["stream"] is False
    assert first["tools"] is None
    assert first["messages"] == [
        {"role": "system", "content": "SEL"},
        {
            "role": "user",
            "content": nav.build_select_message(QUESTION, "IDX", reader.list_pages()),
        },
    ]


def test_08_ca1_select_call_and_message_exact_format(tmp_path):
    """@08 CA1 build_select_message: formato exacto, catálogo en orden de list_pages()."""
    nav = _nav()
    reader = _wt().WikiReader(_base_wiki(tmp_path / "wiki"))
    expected = (
        "PREGUNTA:\n"
        "pregunta uno\n"
        "\n"
        "ÍNDICE:\n"
        "IDX\n"
        "\n"
        "PÁGINAS DISPONIBLES:\n"
        "- alfa: Alfa\n"
        "- beta: Beta\n"
        "- gamma: Gamma"
    )
    assert nav.build_select_message(QUESTION, "IDX", reader.list_pages()) == expected


# --------------------------------------------------------------------------
# CA2 · Paso 2, evaluación
# --------------------------------------------------------------------------


def test_08_ca2_assess_call_with_selected_pages(tmp_path):
    """@08 CA2 segunda llamada: ASS + páginas en orden de selección; gamma nunca se envía."""
    nav = _nav()
    navigator, gw, reader = _setup(
        tmp_path, [_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)]
    )
    navigator.retrieve(QUESTION)

    assert len(gw.calls) == 2
    second = gw.calls[1]
    assert second["tier"] == "fast"
    assert second["stream"] is False
    assert second["tools"] is None
    pages = (reader.read_page("beta"), reader.read_page("alfa"))
    assert second["messages"] == [
        {"role": "system", "content": "ASS"},
        {"role": "user", "content": nav.build_assess_message(QUESTION, pages)},
    ]
    user = second["messages"][1]["content"]
    assert "TXT-BETA" in user and "TXT-ALFA" in user
    assert user.index("TXT-BETA") < user.index("TXT-ALFA")
    assert "TXT-GAMMA" not in _all_message_text(gw)


def test_08_ca2_assess_call_with_selected_pages_exact_format(tmp_path):
    """@08 CA2 build_assess_message: bloques delimitados, separados por línea en blanco."""
    nav = _nav()
    reader = _wt().WikiReader(_base_wiki(tmp_path / "wiki"))
    pages = (reader.read_page("beta"), reader.read_page("alfa"))
    expected = (
        "PREGUNTA:\n"
        "pregunta uno\n"
        "\n"
        "<<<PAGE id=beta title=Beta>>>\n"
        "TXT-BETA\n"
        "<<<END PAGE id=beta>>>\n"
        "\n"
        "<<<PAGE id=alfa title=Alfa>>>\n"
        "TXT-ALFA\n"
        "<<<END PAGE id=alfa>>>"
    )
    assert nav.build_assess_message(QUESTION, pages) == expected


# --------------------------------------------------------------------------
# CA3 · Clasificación y resultado
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("covered", "missing", "expected"),
    [
        ((), (), "none"),
        ((), ("x",), "none"),
        (("alfa",), (), "full"),
        (("alfa",), ("x",), "partial"),
    ],
)
def test_08_ca3_classify_and_result_shape(covered, missing, expected):
    """@08 CA3 a classify_coverage: none / full / partial."""
    cov = _cov()
    assert cov.COVERAGE_VALUES == ("full", "partial", "none")
    assert cov.classify_coverage(covered, missing) == expected


@pytest.mark.parametrize(
    ("assess", "coverage", "page_ids", "missing"),
    [
        (
            '{"covered_by": ["alfa", "beta"], "missing": []}',
            "full",
            ("beta", "alfa"),
            (),
        ),
        (
            '{"covered_by": ["alfa"], "missing": ["plazo de entrega"]}',
            "partial",
            ("alfa",),
            ("plazo de entrega",),
        ),
        (
            '{"covered_by": [], "missing": ["plazo de entrega"]}',
            "none",
            (),
            ("plazo de entrega",),
        ),
    ],
)
def test_08_ca3_classify_and_result_shape_retrieve(
    tmp_path, assess, coverage, page_ids, missing
):
    """@08 CA3 b resultado {coverage, pages, missing}; pages = Page que cubren, orden de selección."""
    wt = _wt()
    navigator, _, reader = _setup(tmp_path, [_reply(SELECT_ALFA_BETA), _reply(assess)])
    result = navigator.retrieve(QUESTION)

    assert isinstance(result, dict)
    assert set(result) == {"coverage", "pages", "missing"}
    assert result["coverage"] == coverage
    assert isinstance(result["pages"], tuple)
    assert all(isinstance(p, wt.Page) for p in result["pages"])
    assert result["pages"] == tuple(reader.read_page(i) for i in page_ids)
    assert isinstance(result["missing"], tuple)
    assert result["missing"] == missing


# --------------------------------------------------------------------------
# CA4 · Sin candidatas
# --------------------------------------------------------------------------

NONE_RESULT = {"coverage": "none", "pages": (), "missing": ()}


def test_08_ca4_no_candidates_none(tmp_path):
    """@08 CA4 a paso 1 con {"pages": []} → 1 llamada y resultado none."""
    navigator, gw, _reader = _setup(tmp_path, [_reply('{"pages": []}')])
    assert navigator.retrieve(QUESTION) == NONE_RESULT
    assert len(gw.calls) == 1


@pytest.mark.parametrize("only_file", ["_index.md", ".gitkeep"])
def test_08_ca4_no_candidates_none_empty_wiki(tmp_path, only_file):
    """@08 CA4 b wiki sin páginas válidas → 0 llamadas y resultado none."""
    wiki = tmp_path / "wiki"
    _write(wiki / only_file, "IDX" if only_file == "_index.md" else "")
    reader = _wt().WikiReader(wiki)
    gw = _fakes().FakeGateway(script=[])
    navigator = _nav().Navigator(gw, reader, _prompts(tmp_path / "prompts"))
    assert navigator.retrieve(QUESTION) == NONE_RESULT
    assert gw.calls == []


# --------------------------------------------------------------------------
# CA5 · Saneamiento de la selección
# --------------------------------------------------------------------------


def _assess_page_ids(gw) -> list[str]:
    user = gw.calls[1]["messages"][1]["content"]
    ids = []
    for line in user.split("\n"):
        if line.startswith("<<<PAGE id="):
            ids.append(line[len("<<<PAGE id=") :].split(" ", 1)[0])
    return ids


def test_08_ca5_selection_sanitized(tmp_path):
    """@08 CA5 ids inválidas, desconocidas, en mayúsculas o repetidas se descartan."""
    nav = _nav()
    assert nav.MAX_PAGES == 3  # precondición del ejemplo de CA5
    _write(tmp_path / "secret.md", _page("secret", "Secret", "TXT-SECRET"))
    select = (
        '{"pages": ["../secret", "secret", "Alfa", "gamma", "gamma", '
        '"alfa", "beta", "delta"]}'
    )
    navigator, gw, reader = _setup(
        tmp_path, [_reply(select), _reply('{"covered_by": [], "missing": []}')]
    )
    navigator.retrieve(QUESTION)

    assert len(gw.calls) == 2
    pages = tuple(reader.read_page(i) for i in ("gamma", "alfa", "beta"))
    assert gw.calls[1]["messages"][1]["content"] == nav.build_assess_message(
        QUESTION, pages
    )
    assert _assess_page_ids(gw) == ["gamma", "alfa", "beta"]
    assert "TXT-SECRET" not in _all_message_text(gw)


def test_08_ca5_selection_sanitized_cut_at_max_pages(tmp_path):
    """@08 CA5 con más ids válidas que MAX_PAGES se envían solo las primeras MAX_PAGES."""
    nav = _nav()
    n = nav.MAX_PAGES + 2
    wiki = tmp_path / "wiki"
    _write(wiki / "_index.md", "IDX")
    ids = [f"p{i}" for i in range(n)]
    for i in ids:
        _write(wiki / f"{i}.md", _page(i, f"T{i}", f"TXT-{i}"))
    reader = _wt().WikiReader(wiki)
    requested = list(reversed(ids))
    gw = _fakes().FakeGateway(
        script=[
            _reply('{"pages": [' + ", ".join(f'"{i}"' for i in requested) + "]}"),
            _reply('{"covered_by": [], "missing": []}'),
        ]
    )
    nav.Navigator(gw, reader, _prompts(tmp_path / "prompts")).retrieve(QUESTION)
    assert _assess_page_ids(gw) == requested[: nav.MAX_PAGES]


def test_08_ca5_selection_sanitized_empty_after(tmp_path):
    """@08 CA5 si tras sanear no queda ninguna id → resultado de CA4 a (1 llamada)."""
    navigator, gw, _reader = _setup(tmp_path, [_reply('{"pages": ["nada", "../x"]}')])
    assert navigator.retrieve(QUESTION) == NONE_RESULT
    assert len(gw.calls) == 1


# --------------------------------------------------------------------------
# CA6 · Saneamiento de la evaluación
# --------------------------------------------------------------------------


def test_08_ca6_assessment_sanitized(tmp_path):
    """@08 CA6 covered_by solo ids leídas sin repetidos; missing con orden fijo de saneamiento."""
    import json

    nav = _nav()
    c = nav.MAX_MISSING_CHARS
    l1 = "L" * c + "X" * 50
    l2 = "L" * c + "Y" * 50
    assess = json.dumps(
        {
            "covered_by": ["gamma", "alfa", "alfa", "zzz"],
            "missing": ["  a  ", "", "a", l1, l2, "b", "c", "d", "e"],
        }
    )
    navigator, _g, reader = _setup(tmp_path, [_reply(SELECT_ALFA_BETA), _reply(assess)])
    result = navigator.retrieve(QUESTION)

    assert result["pages"] == (reader.read_page("alfa"),)
    sanitized = ("a", "L" * c, "b", "c", "d", "e")
    assert result["missing"] == sanitized[: nav.MAX_MISSING]
    assert result["coverage"] == "partial"


def test_08_ca6_assessment_sanitized_example_values(tmp_path):
    """@08 CA6 con MAX_MISSING == 5 el ejemplo del plan da ("a", L*C, "b", "c", "d")."""
    nav = _nav()
    assert nav.MAX_MISSING == 5
    assert nav.MAX_MISSING_CHARS == 200


# --------------------------------------------------------------------------
# CA7 · Respuesta inválida del modelo
# --------------------------------------------------------------------------

_COMMON_INVALID = [
    "hola",
    "",
    "[]",
    "{",
    '{"pages": "alfa"}',
    '{"pages": [1]}',
    '{"pages": [], "extra": 1}',
    "{}",
    'texto {"pages": []}',
]
_INVALID_CASES = (
    [("select", r) for r in _COMMON_INVALID]
    + [("select", '{"pages": []}{"pages": []}')]
    + [("assess", r) for r in _COMMON_INVALID]
    + [
        (
            "assess",
            '{"covered_by": [], "missing": []}{"covered_by": [], "missing": []}',
        ),
        ("assess", '{"covered_by": ["alfa"]}'),
        ("assess", '{"covered_by": ["alfa"], "missing": "x"}'),
        ("assess", '{"covered_by": ["alfa"], "missing": [3]}'),
    ]
)


@pytest.mark.parametrize(("step", "reply"), _INVALID_CASES)
def test_08_ca7_invalid_reply(tmp_path, step, reply):
    """@08 CA7 respuesta inválida → NavigatorError(invalid_reply), sin el texto y sin reintentos."""
    nav = _nav()
    if step == "select":
        script = [_reply(reply)]
    else:
        script = [_reply('{"pages": ["alfa"]}'), _reply(reply)]
    navigator, gw, _reader = _setup(tmp_path, script)

    with pytest.raises(nav.NavigatorError) as exc:
        navigator.retrieve(QUESTION)
    forbidden = (reply,) if reply.strip() else ()
    _assert_prefab(exc.value, "invalid_reply", tmp_path, forbidden)
    assert len(gw.calls) == len(script)


@pytest.mark.parametrize(
    "wrap",
    [
        "```json\n{body}\n```",
        "```\n{body}\n```",
        "  \n```json\n{body}\n```\n  ",
        "\n\t```\n{body}\n```\t\n",
    ],
)
def test_08_ca7_invalid_reply_fenced_accepted(tmp_path, wrap):
    """@08 CA7 una sola cerca ```json / ``` (con espacios alrededor) se acepta en ambos pasos."""
    select = wrap.replace("{body}", SELECT_ALFA_BETA)
    assess = wrap.replace("{body}", ASSESS_ALFA)
    navigator, gw, reader = _setup(tmp_path, [_reply(select), _reply(assess)])
    result = navigator.retrieve(QUESTION)
    assert result == {
        "coverage": "full",
        "pages": (reader.read_page("alfa"),),
        "missing": (),
    }
    assert len(gw.calls) == 2


@pytest.mark.parametrize("reply", [None, 123, ["pages"], {"pages": []}])
def test_08_ca7_invalid_reply_parse_non_str(reply):
    """@08 CA7 parse_reply con algo que no es str → invalid_reply."""
    nav = _nav()
    with pytest.raises(nav.NavigatorError) as exc:
        nav.parse_reply(reply, ("pages",))
    assert exc.value.reason == "invalid_reply"


def test_08_ca7_invalid_reply_parse_valid():
    """@08 CA7 parse_reply devuelve el dict con las claves pedidas."""
    nav = _nav()
    assert nav.parse_reply('{"pages": ["a", "b"]}', ("pages",)) == {"pages": ["a", "b"]}
    assert nav.parse_reply(
        '{"covered_by": [], "missing": ["x"]}', ("covered_by", "missing")
    ) == {"covered_by": [], "missing": ["x"]}


# --------------------------------------------------------------------------
# CA8 · Errores del gateway sin códigos crudos
# --------------------------------------------------------------------------


def _gw_error(kind):
    base = _base()
    gw = _gw()
    if kind == "unavailable":
        return gw.GatewayUnavailable(
            [
                gw.Attempt("p1", "m1", "rate_limit"),
                gw.Attempt("p2", "m2", "server_error"),
            ]
        )
    if kind == "bad_request":
        return base.ProviderBadRequest()
    if kind == "auth_403":
        return base.ProviderAuthError(403)
    if kind == "server_503":
        return base.ProviderServerError(503)
    raise AssertionError(kind)


@pytest.mark.parametrize("step", ["select", "assess"])
@pytest.mark.parametrize(
    "kind", ["unavailable", "bad_request", "auth_403", "server_503"]
)
def test_08_ca8_gateway_errors_prefabricated(tmp_path, step, kind):
    """@08 CA8 GatewayUnavailable / ProviderError → NavigatorError prefabricado, from None."""
    nav = _nav()
    fakes = _fakes()
    fail = fakes.Fail(_gw_error(kind))
    script = [fail] if step == "select" else [_reply('{"pages": ["alfa"]}'), fail]
    navigator, _g, _reader = _setup(tmp_path, script)

    with pytest.raises(nav.NavigatorError) as exc:
        navigator.retrieve(QUESTION)
    err = exc.value
    forbidden = ("400", "403", "503", "status", "p1", "m1", QUESTION)
    if kind == "unavailable":
        _assert_prefab(err, "gateway_unavailable", tmp_path, forbidden)
        gwm = _gw()
        assert tuple(err.attempts) == (
            gwm.Attempt("p1", "m1", "rate_limit"),
            gwm.Attempt("p2", "m2", "server_error"),
        )
    else:
        _assert_prefab(err, "provider_error", tmp_path, forbidden)
        assert err.attempts == ()


@pytest.mark.parametrize("step", ["select", "assess"])
def test_08_ca8_gateway_errors_prefabricated_others_propagate(tmp_path, step):
    """@08 CA8 otros errores (p. ej. ValueError) no se capturan."""
    nav = _nav()
    fail = _fakes().Fail(ValueError("boom"))
    script = [fail] if step == "select" else [_reply('{"pages": ["alfa"]}'), fail]
    navigator, _g, _reader = _setup(tmp_path, script)
    with pytest.raises(ValueError, match="boom") as exc:
        navigator.retrieve(QUESTION)
    assert not isinstance(exc.value, nav.NavigatorError)


# --------------------------------------------------------------------------
# CA9 · Entrada inválida
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "role"),
    [
        (None, "tester"),
        (123, "tester"),
        ("", "tester"),
        ("   ", "tester"),
        (QUESTION, "specialist"),
        (QUESTION, "admin"),
        (QUESTION, ""),
        (QUESTION, None),
    ],
)
def test_08_ca9_invalid_input_no_calls(tmp_path, question, role):
    """@08 CA9 pregunta o rol inválidos → ValueError antes de llamar al gateway."""
    navigator, gw, _reader = _setup(tmp_path, [])
    with pytest.raises(ValueError) as exc:
        navigator.retrieve(question, role=role)
    assert gw.calls == []
    if isinstance(question, str) and question.strip():
        assert question not in str(exc.value)


def test_08_ca9_invalid_input_no_calls_allowed_roles():
    """@08 CA9 en la Beta solo se acepta el rol tester."""
    assert _nav().ALLOWED_ROLES == ("tester",)


# --------------------------------------------------------------------------
# CA10 · Prompts
# --------------------------------------------------------------------------


def _break_missing_dir(tmp_path):
    return tmp_path / "no-existe"


def _break_file_not_dir(tmp_path):
    return _write(tmp_path / "prompts-file", "SEL")


def _make_breaker(which, how):
    def breaker(tmp_path):
        pdir = _prompts(tmp_path / "prompts")
        target = pdir / which
        target.unlink()
        if how == "missing":
            pass
        elif how == "symlink":
            real = _write(tmp_path / "real-prompt.md", "SEL")
            os.symlink(real, target)
        elif how == "directory":
            target.mkdir()
        elif how == "not_utf8":
            _write(target, b"\xff\xfe\x00SEL")
        elif how == "empty":
            _write(target, "")
        elif how == "only_comment":
            _write(target, "<!-- @08 CA1 -->\n")
        elif how == "comment_and_blank":
            _write(target, "  <!-- @08 CA2 -->  \n\n   \n")
        else:
            raise AssertionError(how)
        return pdir

    return breaker


_BREAKERS = [
    ("dir_missing", _break_missing_dir),
    ("dir_is_file", _break_file_not_dir),
] + [
    (f"{which}-{how}", _make_breaker(which, how))
    for which in ("navigator-select.md", "navigator-assess.md")
    for how in (
        "missing",
        "symlink",
        "directory",
        "not_utf8",
        "empty",
        "only_comment",
        "comment_and_blank",
    )
]


@pytest.mark.parametrize(
    "breaker", [b for _, b in _BREAKERS], ids=[name for name, _ in _BREAKERS]
)
def test_08_ca10_prompts_loaded_and_tagged(tmp_path, breaker):
    """@08 CA10 a prompts no disponibles → NavigatorError(prompt_unavailable) al construir."""
    nav = _nav()
    reader = _wt().WikiReader(_base_wiki(tmp_path / "wiki"))
    pdir = breaker(tmp_path)
    gw = _fakes().FakeGateway(script=[])
    with pytest.raises(nav.NavigatorError) as exc:
        nav.Navigator(gw, reader, pdir)
    assert exc.value.reason == "prompt_unavailable"
    assert str(exc.value) == "navigation failed: prompt_unavailable"
    assert str(tmp_path) not in str(exc.value)
    assert str(tmp_path) not in repr(exc.value)
    assert gw.calls == []


def test_08_ca10_prompts_loaded_and_tagged_comment_stripped(tmp_path):
    """@08 CA10 a2 se quitan las líneas de comentario HTML y se aplica strip()."""
    nav = _nav()
    reader = _wt().WikiReader(_base_wiki(tmp_path / "wiki"))
    pdir = _prompts(
        tmp_path / "prompts",
        select="<!-- @08 CA1 -->\n  SEL\n",
        assess="<!-- @08 CA2 -->\nASS\n",
    )
    gw = _fakes().FakeGateway(script=[_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)])
    nav.Navigator(gw, reader, pdir).retrieve(QUESTION)
    assert gw.calls[0]["messages"][0] == {"role": "system", "content": "SEL"}
    assert gw.calls[1]["messages"][0] == {"role": "system", "content": "ASS"}
    assert "@08" not in _all_message_text(gw)


def test_08_ca10_prompts_loaded_and_tagged_read_once(tmp_path):
    """@08 CA10 a2 los prompts se leen una vez al construir; cambiarlos en disco no altera."""
    navigator, gw, _reader = _setup(
        tmp_path, [_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)]
    )
    _write(tmp_path / "prompts" / "navigator-select.md", "OTRO-SEL")
    (tmp_path / "prompts" / "navigator-assess.md").unlink()
    navigator.retrieve(QUESTION)
    assert gw.calls[0]["messages"][0]["content"] == "SEL"
    assert gw.calls[1]["messages"][0]["content"] == "ASS"


def test_08_ca10_prompts_loaded_and_tagged_real_prompts(tmp_path):
    """@08 CA10 b prompts reales: etiquetas y claves JSON; Navigator se construye sin error."""
    select = (REAL_PROMPTS / "navigator-select.md").read_text(encoding="utf-8")
    assess = (REAL_PROMPTS / "navigator-assess.md").read_text(encoding="utf-8")
    assert "<!-- @08 CA1 -->" in select
    assert '"pages"' in select
    assert "<!-- @08 CA2 -->" in assess
    assert '"covered_by"' in assess
    assert '"missing"' in assess

    reader = _wt().WikiReader(_base_wiki(tmp_path / "wiki"))
    _nav().Navigator(_fakes().FakeGateway(script=[]), reader, REAL_PROMPTS)


# --------------------------------------------------------------------------
# CA11 · Índice ausente
# --------------------------------------------------------------------------


def test_08_ca11_missing_index(tmp_path):
    """@08 CA11 sin _index.md el paso 1 omite la sección ÍNDICE; resultado como CA3 b."""
    nav = _nav()
    navigator, gw, reader = _setup(
        tmp_path, [_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)], index=False
    )
    result = navigator.retrieve(QUESTION)

    user = gw.calls[0]["messages"][1]["content"]
    assert user == nav.build_select_message(QUESTION, None, reader.list_pages())
    assert user == (
        "PREGUNTA:\n"
        "pregunta uno\n"
        "\n"
        "PÁGINAS DISPONIBLES:\n"
        "- alfa: Alfa\n"
        "- beta: Beta\n"
        "- gamma: Gamma"
    )
    assert "ÍNDICE" not in user
    assert result == {
        "coverage": "full",
        "pages": (reader.read_page("alfa"),),
        "missing": (),
    }


# --------------------------------------------------------------------------
# CA12 · Aislamiento y efectos
# --------------------------------------------------------------------------

NAV_ALLOWED = {
    "__future__",
    "collections",
    "dataclasses",
    "json",
    "pathlib",
    "re",
    "typing",
    "coverage",
    "gateway",
    "providers",
    "wiki_tools",
}
COV_ALLOWED = {"__future__", "collections", "typing"}


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "sin imports relativos"
            names.append(node.module)
    return names


def _tag_before_first_import(path: Path) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    first = next(i for i, ln in enumerate(lines) if ln.startswith(("import ", "from ")))
    return any("# @08 CA12" in ln for ln in lines[:first])


def test_08_ca12_isolation_and_no_writes(tmp_path):
    """@08 CA12 a imports permitidos en navigator.py y coverage.py, con etiqueta # @08 CA12."""
    nav_imports = _imports(NAVIGATOR_PY)
    assert {n.split(".")[0] for n in nav_imports} <= NAV_ALLOWED
    for name in nav_imports:
        if name.split(".")[0] == "providers":
            assert name == "providers.base"
    assert _tag_before_first_import(NAVIGATOR_PY)

    cov_imports = _imports(COVERAGE_PY)
    assert {n.split(".")[0] for n in cov_imports} <= COV_ALLOWED
    assert _tag_before_first_import(COVERAGE_PY)


def _snapshot(root: Path) -> dict:
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            st = p.lstat()
            data = p.read_bytes() if p.is_file() and not p.is_symlink() else None
            snap[p.relative_to(root).as_posix()] = (st.st_mtime_ns, st.st_size, data)
    return snap


def test_08_ca12_isolation_and_no_writes_tree_unchanged(tmp_path):
    """@08 CA12 b una corrida completa de CA1 no crea ni modifica archivos en tmp_path."""
    _base_wiki(tmp_path / "wiki")
    _prompts(tmp_path / "prompts")
    before = _snapshot(tmp_path)

    reader = _wt().WikiReader(tmp_path / "wiki")
    gw = _fakes().FakeGateway(script=[_reply(SELECT_ALFA_BETA), _reply(ASSESS_ALFA)])
    _nav().Navigator(gw, reader, tmp_path / "prompts").retrieve(QUESTION)

    assert _snapshot(tmp_path) == before
