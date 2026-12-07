"""Tests de @11: generación de la respuesta con citas (server/answer.py, server/coverage.py).

Sin red ni modelos (regla 3): se usa FakeGateway (tests/fakes.py) y el doble local
ScriptedGateway, que además emite gateway.RESTART y registra close(). Páginas,
prompts y textos son sintéticos ("texto A/B/C"), nunca contenido de wiki/ (regla 7).
Los módulos bajo prueba se importan dentro de cada test para que la ausencia de la
implementación haga fallar cada test y no la colección del archivo.
"""

import ast
import importlib
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ANSWER_PY = ROOT / "server" / "answer.py"
COVERAGE_PY = ROOT / "server" / "coverage.py"
REAL_PROMPT = ROOT / "server" / "prompts" / "answer.md"

BASE_ENTRIES = {
    "no_answer": "texto A",
    "no_answer_placeholder": "texto B",
    "partial_notice": "texto C",
}
QUESTION = "¿Pregunta sintética de prueba?"
GOOD = ["Uno [[p:", "alfa]].", "\n\nDos [[p:alfa]]."]
PROMPT_TEXT = "<!-- @11 CA10 -->\nSISTEMA\n"


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def _ans():
    mod = importlib.import_module("answer")
    assert Path(mod.__file__).resolve() == ANSWER_PY
    return mod


def _cov():
    mod = importlib.import_module("coverage")
    assert Path(mod.__file__).resolve() == COVERAGE_PY
    return mod


def _gw():
    return importlib.import_module("gateway")


def _base():
    return importlib.import_module("providers.base")


def _fakes():
    return importlib.import_module("fakes")


def _nav():
    return importlib.import_module("navigator")


def _page(page_id: str):
    Page = importlib.import_module("wiki_tools").Page
    return Page(
        id=page_id,
        title=f"Título {page_id}",
        path=f"dom-x/{page_id}.md",
        text=f"TXT-{page_id.upper()} inventado",
    )


def _alfa():
    return _page("alfa")


class FakeCatalog:
    """Doble de MessageCatalog (@10): registra cada clave pedida."""

    def __init__(self, **overrides):
        self.entries = {**BASE_ENTRIES, **overrides}
        self.calls: list[str] = []

    def get(self, key: str) -> str:
        self.calls.append(key)
        if key not in self.entries:
            raise importlib.import_module("messages").MissingMessageError(
                f"message key not found: {key!r}"
            )
        return self.entries[key]


class _ScriptedIterator:
    """Iterador del doble: entrega elementos fijos; lanza los que son excepción."""

    def __init__(self, items):
        self._items = list(items)
        self.consumed = 0
        self.close_calls = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self.consumed >= len(self._items):
            raise StopIteration
        item = self._items[self.consumed]
        self.consumed += 1
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.close_calls += 1


class ScriptedGateway:
    """@11 CA5 CA7 CA8 doble local: registra llamadas, cuenta consumo y close()."""

    def __init__(self, items):
        self._items = list(items)
        self.calls: list[dict] = []
        self.iterators: list[_ScriptedIterator] = []

    def call(self, tier, messages, tools=None, stream=False):
        self.calls.append(
            {"tier": tier, "messages": messages, "tools": tools, "stream": stream}
        )
        it = _ScriptedIterator(self._items)
        self.iterators.append(it)
        return it


def _prompts_dir(tmp_path: Path, content=PROMPT_TEXT) -> Path:
    pdir = tmp_path / "prompts"
    pdir.mkdir(parents=True, exist_ok=True)
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    (pdir / "answer.md").write_bytes(data)
    return pdir


def _dec(kind: str):
    CD = _cov().CoverageDecision
    return {
        "full": CD("answer", "full", None, False, None),
        "partial": CD("answer", "partial", None, True, "texto C"),
        "none": CD("no_answer", "none", "texto A", True, None),
    }[kind]


def _result(coverage: str, pages=None, missing=()):
    if pages is None:
        pages = (_alfa(),) if coverage != "none" else ()
    return {"coverage": coverage, "pages": pages, "missing": missing}


def _tok(text):
    return _ans().AnswerEvent("token", text)


def _restart():
    return _ans().AnswerEvent("restart", None)


def _fake_gw(tokens):
    fakes = _fakes()
    return fakes.FakeGateway(script=[fakes.Reply(list(tokens))])


def _run(tmp_path, gateway, coverage="full", catalog=None, question=QUESTION):
    ans_mod = _ans()
    catalog = catalog if catalog is not None else FakeCatalog()
    answerer = ans_mod.Answerer(gateway, catalog, _prompts_dir(tmp_path))
    s = answerer.stream(question, _result(coverage), _dec(coverage))
    events = list(s)
    return s, events


# --------------------------------------------------------------------------
# CA1 · Sin respuesta, sin modelo
# --------------------------------------------------------------------------


def test_11_ca1_no_answer_without_model_call(tmp_path):
    """@11 CA1 decision no_answer → un token con el mensaje y cero llamadas al gateway."""
    ans = _ans()
    gw = _fakes().FakeGateway(script=[])

    s, events = _run(tmp_path, gw, coverage="none")

    assert events == [ans.AnswerEvent("token", "texto A")]
    assert gw.calls == []
    assert s.outcome == ans.AnswerOutcome("no_answer", None, (), ())


# --------------------------------------------------------------------------
# CA2 · Respuesta completa válida
# --------------------------------------------------------------------------


def test_11_ca2_full_answer_streams_tokens_and_cites(tmp_path):
    """@11 CA2 a b c tokens tal cual, una llamada smart/stream sin tools, outcome answered."""
    ans = _ans()
    alfa = _alfa()
    gw = _fake_gw(GOOD)
    answerer = ans.Answerer(gw, FakeCatalog(), _prompts_dir(tmp_path))
    s = answerer.stream(QUESTION, _result("full", (alfa,)), _dec("full"))

    assert s.outcome is None
    events = list(s)

    assert events == [ans.AnswerEvent("token", t) for t in GOOD]
    assert len(gw.calls) == 1
    call = gw.calls[0]
    assert call["tier"] == ans.ANSWER_TIER
    assert call["stream"] is True
    assert call["tools"] is None
    assert call["messages"] == [
        {"role": "system", "content": "SISTEMA"},
        {"role": "user", "content": ans.build_answer_message(QUESTION, (alfa,))},
    ]
    assert s.outcome == ans.AnswerOutcome("answered", None, ("alfa",), ())


def test_11_ca2_answer_tier_is_smart():
    """@11 CA2 ANSWER_TIER provisorio "smart" (P1) y constantes del módulo."""
    ans = _ans()
    assert ans.ANSWER_TIER == "smart"
    assert ans.ANSWER_PROMPT == "answer.md"
    assert ans.EVENT_KINDS == ("token", "restart")
    assert ans.ANSWER_STATUSES == ("answered", "no_answer", "citation_violation")


@pytest.mark.parametrize(
    ("question", "ids"),
    [
        ("¿Qué dice la página alfa?", ("alfa",)),
        ("Pregunta con\nsalto de línea", ("alfa", "beta")),
        ("  espacios  ", ("beta", "gamma", "alfa")),
    ],
)
def test_11_ca2_build_answer_message_matches_assess(question, ids):
    """@11 CA2 d build_answer_message == navigator.build_assess_message (muestras fijas)."""
    pages = tuple(_page(i) for i in ids)
    assert _ans().build_answer_message(question, pages) == _nav().build_assess_message(
        question, pages
    )


# --------------------------------------------------------------------------
# CA3 · Respuesta parcial con aviso
# --------------------------------------------------------------------------


def test_11_ca3_partial_appends_notice(tmp_path):
    """@11 CA3 partial válido → tokens de GOOD + un token "\\n\\n" + notice, answered."""
    ans = _ans()
    gw = _fake_gw(GOOD)
    answerer = ans.Answerer(gw, FakeCatalog(), _prompts_dir(tmp_path))
    result = _result("partial", missing=("aspecto uno",))
    s = answerer.stream(QUESTION, result, _dec("partial"))

    events = list(s)

    assert events == [ans.AnswerEvent("token", t) for t in GOOD] + [
        ans.AnswerEvent("token", "\n\n" + "texto C")
    ]
    assert s.outcome.status == "answered"
    assert s.outcome == ans.AnswerOutcome("answered", None, ("alfa",), ())
    assert all("aspecto uno" not in (e.text or "") for e in events)


# --------------------------------------------------------------------------
# CA4 · validate_citations
# --------------------------------------------------------------------------

CA4_CASES = [
    ("Uno [[p:alfa]].", True, None, ("alfa",), ()),
    ("Uno [[p:alfa]].\n\nDos [[p:beta]] [[p:alfa]].", True, None, ("alfa", "beta"), ()),
    ("Uno\n[[p:alfa]].", True, None, ("alfa",), ()),
    ("", False, "empty_answer", (), ()),
    ("  \n\n ", False, "empty_answer", (), ()),
    ("Uno [[p:alfa", False, "malformed_marker", (), ()),
    ("Uno [[p:]].", False, "malformed_marker", (), ()),
    ("Uno [[p:al fa]].", False, "malformed_marker", (), ()),
    ("Uno [[p:gamma]].", False, "unknown_page", (), ("gamma",)),
    ("Uno [[p:alfa]].\n\nDos sin cita.", False, "uncited_paragraph", ("alfa",), ()),
    ("Uno [[p:ALFA]].", False, "unknown_page", (), ("ALFA",)),
    # sin repetir, orden de primera aparición
    ("Uno [[p:alfa]] [[p:alfa]].\n\nDos [[p:alfa]].", True, None, ("alfa",), ()),
    # prioridad: malformed_marker > unknown_page > uncited_paragraph
    ("Uno [[p:gamma]].\n\nDos [[p:al fa]].", False, "malformed_marker", (), ()),
    ("Uno [[p:gamma]].\n\nDos sin cita.", False, "unknown_page", (), ("gamma",)),
]


@pytest.mark.parametrize(("answer", "valid", "reason", "cited", "unknown"), CA4_CASES)
def test_11_ca4_validate_citations(answer, valid, reason, cited, unknown):
    """@11 CA4 tabla de validate_citations con pages_read = ("alfa", "beta")."""
    cov = _cov()
    got = cov.validate_citations(answer, ("alfa", "beta"))
    assert got == cov.CitationCheck(valid, reason, cited, unknown)


def test_11_ca4_citation_constants():
    """@11 CA4 constantes de marcador y prioridad de motivos."""
    cov = _cov()
    assert cov.CITATION_OPEN == "[[p:"
    assert cov.CITATION_CLOSE == "]]"
    assert cov.CITATION_REASONS == (
        "empty_answer",
        "malformed_marker",
        "unknown_page",
        "uncited_paragraph",
    )


# --------------------------------------------------------------------------
# CA5 · Violación de citas durante la transmisión
# --------------------------------------------------------------------------


def test_11_ca5_citation_violation_restarts_with_no_answer(tmp_path):
    """@11 CA5 a página no entregada detectada a mitad: corta, cierra y reemplaza."""
    ans = _ans()
    gw = ScriptedGateway(
        ["Uno [[p:gamma]].", "\n\n", "Dos [[p:alfa]].", "\n\nTres [[p:alfa]]."]
    )

    s, events = _run(tmp_path, gw)

    assert events == [
        _tok("Uno [[p:gamma]]."),
        _tok("\n\n"),
        _restart(),
        _tok("texto A"),
    ]
    assert len(gw.iterators) == 1
    assert gw.iterators[0].consumed == 2
    assert gw.iterators[0].close_calls == 1
    assert s.outcome == ans.AnswerOutcome(
        "citation_violation", "unknown_page", (), ("gamma",)
    )


def test_11_ca5_uncited_paragraph_detected_at_end(tmp_path):
    """@11 CA5 b párrafo final sin cita se detecta al terminar el stream."""
    ans = _ans()
    gw = _fake_gw(["Uno [[p:alfa]].", "\n\nDos sin cita."])

    s, events = _run(tmp_path, gw)

    assert events == [
        _tok("Uno [[p:alfa]]."),
        _tok("\n\nDos sin cita."),
        _restart(),
        _tok("texto A"),
    ]
    assert s.outcome == ans.AnswerOutcome(
        "citation_violation", "uncited_paragraph", ("alfa",), ()
    )


def test_11_ca5_partial_violation_omits_notice(tmp_path):
    """@11 CA5 c con partial y violación no se emite el aviso ni se reporta answered."""
    gw = _fake_gw(["Uno [[p:alfa]].", "\n\nDos sin cita."])

    s, events = _run(tmp_path, gw, coverage="partial")

    assert events == [
        _tok("Uno [[p:alfa]]."),
        _tok("\n\nDos sin cita."),
        _restart(),
        _tok("texto A"),
    ]
    assert all("texto C" not in (e.text or "") for e in events)
    assert s.outcome.status == "citation_violation"


def test_11_ca5_empty_no_answer_uses_placeholder(tmp_path):
    """@11 CA5 d con no_answer vacío el reemplazo es no_answer_placeholder (require_no_answer)."""
    gw = _fake_gw(["Uno [[p:alfa]].", "\n\nDos sin cita."])

    _s, events = _run(tmp_path, gw, catalog=FakeCatalog(no_answer=""))

    assert events[-1] == _tok("texto B")
    assert events[-2] == _restart()


# --------------------------------------------------------------------------
# CA6 · Respuesta vacía del modelo
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tokens", "expected_texts"),
    [
        ([], ["texto A"]),
        (["  ", "\n\n"], ["  ", "\n\n", "texto A"]),
    ],
    ids=["a_no_tokens", "b_blank_tokens"],
)
def test_11_ca6_empty_model_output(tmp_path, tokens, expected_texts):
    """@11 CA6 a b stream vacío o solo espacios → sin restart, no_answer, empty_answer."""
    ans = _ans()
    gw = _fake_gw(tokens)

    s, events = _run(tmp_path, gw)

    assert events == [_tok(t) for t in expected_texts]
    assert s.outcome == ans.AnswerOutcome("citation_violation", "empty_answer", (), ())


# --------------------------------------------------------------------------
# CA7 · Cambio de proveedor (RESTART del gateway)
# --------------------------------------------------------------------------


def test_11_ca7_gateway_restart_resets_validation(tmp_path):
    """@11 CA7 RESTART se reenvía y solo se valida el texto posterior."""
    ans = _ans()
    gw = ScriptedGateway(["Uno [[p:gamma]]", _gw().RESTART, "Dos [[p:alfa]]."])

    s, events = _run(tmp_path, gw)

    assert events == [_tok("Uno [[p:gamma]]"), _restart(), _tok("Dos [[p:alfa]].")]
    assert s.outcome == ans.AnswerOutcome("answered", None, ("alfa",), ())


def test_11_ca7_restart_before_text_not_forwarded(tmp_path):
    """@11 CA7 variante: RESTART antes de texto no vacío no emite restart."""
    ans = _ans()
    gw = ScriptedGateway([_gw().RESTART, "Dos [[p:alfa]]."])

    s, events = _run(tmp_path, gw)

    assert events == [_tok("Dos [[p:alfa]].")]
    assert s.outcome == ans.AnswerOutcome("answered", None, ("alfa",), ())


# --------------------------------------------------------------------------
# CA8 · Errores prefabricados
# --------------------------------------------------------------------------


def _attempts():
    Attempt = _gw().Attempt
    return [
        Attempt("prov-x", "model-x", "rate_limit"),
        Attempt("prov-y", "model-y", "timeout"),
    ]


def _failure(kind: str):
    if kind == "gateway_unavailable":
        return _gw().GatewayUnavailable(_attempts())
    if kind == "provider_error":
        return _base().ProviderBadRequest()
    if kind == "invalid_reply":
        return 42
    raise AssertionError(kind)


def _assert_clean_error(exc, reason, alfa):
    assert exc.reason == reason
    assert str(exc) == f"answer failed: {reason}"
    text = str(exc)
    for leak in (QUESTION, alfa.text, alfa.path, alfa.id, "full", "dom-x"):
        assert leak not in text


@pytest.mark.parametrize("kind", ["gateway_unavailable", "provider_error"])
def test_11_ca8_prefabricated_errors_on_open(tmp_path, kind):
    """@11 CA8 falla al abrir el stream → AnswerError sin eventos y outcome None."""
    ans = _ans()
    fakes = _fakes()
    gw = fakes.FakeGateway(script=[fakes.Fail(_failure(kind))])
    answerer = ans.Answerer(gw, FakeCatalog(), _prompts_dir(tmp_path))
    alfa = _alfa()
    s = answerer.stream(QUESTION, _result("full", (alfa,)), _dec("full"))

    emitted = []
    with pytest.raises(ans.AnswerError) as info:
        for event in s:
            emitted.append(event)  # noqa: PERF402 (acumula hasta la excepción)

    assert emitted == []
    _assert_clean_error(info.value, kind, alfa)
    if kind == "gateway_unavailable":
        assert info.value.attempts == tuple(_attempts())
    assert s.outcome is None


@pytest.mark.parametrize(
    "kind", ["gateway_unavailable", "provider_error", "invalid_reply"]
)
def test_11_ca8_prefabricated_errors(tmp_path, kind):
    """@11 CA8 falla a mitad del stream → AnswerError tras el primer token, sin restart ni mensaje."""
    ans = _ans()
    gw = ScriptedGateway(["Uno [[p:alfa]].", _failure(kind)])
    answerer = ans.Answerer(gw, FakeCatalog(), _prompts_dir(tmp_path))
    alfa = _alfa()
    s = answerer.stream(QUESTION, _result("partial", (alfa,)), _dec("partial"))

    emitted = []
    with pytest.raises(ans.AnswerError) as info:
        for event in s:
            emitted.append(event)  # noqa: PERF402 (acumula hasta la excepción)

    assert emitted == [_tok("Uno [[p:alfa]].")]
    _assert_clean_error(info.value, kind, alfa)
    if kind == "gateway_unavailable":
        assert info.value.attempts == tuple(_attempts())
    assert s.outcome is None


def test_11_ca8_provider_bad_request_is_not_retryable():
    """@11 CA8 premisa: ProviderBadRequest es un ProviderError no reintentable."""
    base = _base()
    assert issubclass(base.ProviderBadRequest, base.ProviderError)
    assert not base.is_retryable(base.ProviderBadRequest())


# --------------------------------------------------------------------------
# CA9 · Entrada inválida
# --------------------------------------------------------------------------


def _ca9_cases():
    """(id, question, result_factory, decision_factory, mensaje esperado)."""
    CD = lambda *a: _cov().CoverageDecision(*a)
    full = lambda: _result("full")
    dfull = lambda: _dec("full")
    q = QUESTION
    bad_q = "invalid question"
    bad_in = "invalid answer input"
    return [
        ("q_not_str", 123, full, dfull, bad_q),
        ("q_none", None, full, dfull, bad_q),
        ("q_empty", "", full, dfull, bad_q),
        ("q_blank", "   ", full, dfull, bad_q),
        ("q_first", "", lambda: None, lambda: None, bad_q),
        ("dec_tuple", q, full, lambda: ("answer", "full", None, False, None), bad_in),
        ("dec_none", q, full, lambda: None, bad_in),
        (
            "dec_unknown",
            q,
            full,
            lambda: CD("maybe", "full", None, False, None),
            bad_in,
        ),
        ("result_list", q, lambda: [("coverage", "full")], dfull, bad_in),
        ("result_none", q, lambda: None, dfull, bad_in),
        (
            "no_coverage_key",
            q,
            lambda: {"pages": (_alfa(),), "missing": ()},
            dfull,
            bad_in,
        ),
        ("no_pages_key", q, lambda: {"coverage": "full", "missing": ()}, dfull, bad_in),
        ("pages_empty", q, lambda: _result("full", ()), dfull, bad_in),
        ("pages_empty_list", q, lambda: _result("full", []), dfull, bad_in),
        ("pages_set", q, lambda: _result("full", {_alfa()}), dfull, bad_in),
        ("pages_str", q, lambda: _result("full", "alfa"), dfull, bad_in),
        ("coverage_mismatch", q, lambda: _result("partial"), dfull, bad_in),
        (
            "answer_with_none",
            q,
            lambda: _result("none", (_alfa(),)),
            lambda: CD("answer", "none", None, False, None),
            bad_in,
        ),
    ]


CA9_IDS = [
    "q_not_str",
    "q_none",
    "q_empty",
    "q_blank",
    "q_first",
    "dec_tuple",
    "dec_none",
    "dec_unknown",
    "result_list",
    "result_none",
    "no_coverage_key",
    "no_pages_key",
    "pages_empty",
    "pages_empty_list",
    "pages_set",
    "pages_str",
    "coverage_mismatch",
    "answer_with_none",
]


@pytest.mark.parametrize("case_id", CA9_IDS)
def test_11_ca9_invalid_input_raises(tmp_path, case_id):
    """@11 CA9 stream() lanza ValueError al crearse, sin tocar gateway ni catálogo."""
    ans = _ans()
    cases = {c[0]: c for c in _ca9_cases()}
    _, question, make_result, make_decision, message = cases[case_id]
    gw = _fakes().FakeGateway(script=[])
    catalog = FakeCatalog()
    answerer = ans.Answerer(gw, catalog, _prompts_dir(tmp_path))

    with pytest.raises(ValueError) as info:
        answerer.stream(question, make_result(), make_decision())

    assert str(info.value) == message
    assert gw.calls == []
    assert catalog.calls == []


# --------------------------------------------------------------------------
# CA10 · Prompt de respuesta
# --------------------------------------------------------------------------


def test_11_ca10_real_answer_prompt():
    """@11 CA10 a prompts/answer.md existe, primera línea etiquetada y literal [[p:<id>]]."""
    assert REAL_PROMPT.is_file()
    text = REAL_PROMPT.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "<!-- @11 CA10 -->"
    assert "[[p:<id>]]" in text


def _bad_prompt_dir(tmp_path: Path, kind: str) -> Path:
    pdir = tmp_path / "prompts"
    if kind == "missing_dir":
        return pdir
    pdir.mkdir()
    if kind == "missing_file":
        return pdir
    if kind == "only_comment":
        (pdir / "answer.md").write_bytes(b"<!-- @11 CA10 -->\n   \n")
    elif kind == "empty":
        (pdir / "answer.md").write_bytes(b"")
    elif kind == "symlink":
        target = tmp_path / "real.md"
        target.write_bytes(b"SISTEMA")
        (pdir / "answer.md").symlink_to(target)
    elif kind == "not_utf8":
        (pdir / "answer.md").write_bytes(b"SISTEMA \xff\xfe")
    elif kind == "directory":
        (pdir / "answer.md").mkdir()
    return pdir


@pytest.mark.parametrize(
    "kind",
    [
        "missing_dir",
        "missing_file",
        "only_comment",
        "empty",
        "symlink",
        "not_utf8",
        "directory",
    ],
)
def test_11_ca10_answer_prompt_unavailable(tmp_path, kind):
    """@11 CA10 b prompt ausente, vacío, symlink o no UTF-8 → AnswerError("prompt_unavailable")."""
    ans = _ans()
    pdir = _bad_prompt_dir(tmp_path, kind)
    gw = _fakes().FakeGateway(script=[])

    with pytest.raises(ans.AnswerError) as info:
        ans.Answerer(gw, FakeCatalog(), pdir)

    assert info.value.reason == "prompt_unavailable"
    assert str(info.value) == "answer failed: prompt_unavailable"
    assert gw.calls == []


def test_11_ca10_answer_prompt_loaded_once(tmp_path):
    """@11 CA10 b c el prompt se procesa con la regla D10 y se lee una sola vez."""
    ans = _ans()
    fakes = _fakes()
    pdir = _prompts_dir(
        tmp_path, "<!-- @11 CA10 -->\n\n  SISTEMA\n<!-- otro -->\nLINEA 2\n\n"
    )
    gw = fakes.FakeGateway(
        script=[fakes.Reply(["Uno [[p:alfa]]."]), fakes.Reply(["Dos [[p:alfa]]."])]
    )
    answerer = ans.Answerer(gw, FakeCatalog(), pdir)
    (pdir / "answer.md").unlink()

    for _ in range(2):
        s = answerer.stream(QUESTION, _result("full"), _dec("full"))
        list(s)
        assert s.outcome.status == "answered"

    assert len(gw.calls) == 2
    for call in gw.calls:
        assert call["messages"][0] == {"role": "system", "content": "SISTEMA\nLINEA 2"}


# --------------------------------------------------------------------------
# CA11 · Aislamiento
# --------------------------------------------------------------------------

ANSWER_ALLOWED = {
    "__future__",
    "collections",
    "dataclasses",
    "pathlib",
    "typing",
    "coverage",
    "gateway",
    "providers",
    "navigator",
    "wiki_tools",
}
FORBIDDEN_ATTR_CALLS = {"write_text", "write_bytes", "mkdir", "touch"}


def _imports(tree) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "sin imports relativos"
            names.append(node.module)
    return names


def _tag_before_first_import(path: Path, tag: str) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    first = next(i for i, ln in enumerate(lines) if ln.startswith(("import ", "from ")))
    return any(tag in ln for ln in lines[:first])


def test_11_ca11_isolation_and_no_writes(tmp_path, monkeypatch):
    """@11 CA11 a c imports permitidos, sin escrituras y una corrida de CA2 no crea archivos."""
    assert ANSWER_PY.is_file()
    tree = ast.parse(ANSWER_PY.read_text(encoding="utf-8"))

    names = _imports(tree)
    assert {n.split(".")[0] for n in names} <= ANSWER_ALLOWED
    for name in names:
        if name.split(".")[0] == "providers":
            assert name == "providers.base"
    assert _tag_before_first_import(ANSWER_PY, "# @11 CA11")

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            assert func.id != "open"
        elif isinstance(func, ast.Attribute):
            assert func.attr != "open"
            assert func.attr not in FORBIDDEN_ATTR_CALLS, func.attr

    # (c) corrida de CA2 con cwd vacío
    ans = _ans()
    pdir = _prompts_dir(tmp_path / "cfg")
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    gw = _fake_gw(GOOD)
    s = ans.Answerer(gw, FakeCatalog(), pdir).stream(
        QUESTION, _result("full"), _dec("full")
    )
    list(s)
    assert s.outcome.status == "answered"
    assert list(os.scandir(cwd)) == []


def test_11_ca11_coverage_still_pure():
    """@11 CA11 b coverage.py suma validate_citations sin importar re ni salir de collections/typing."""
    cov = _cov()
    assert hasattr(cov, "validate_citations")
    tree = ast.parse(COVERAGE_PY.read_text(encoding="utf-8"))
    names = _imports(tree)
    assert "re" not in names
    assert {n.split(".")[0] for n in names} <= {"__future__", "collections", "typing"}
