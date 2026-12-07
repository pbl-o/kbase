"""Tests de @10: decisión de cobertura y mensaje "sin respuesta" (server/coverage.py).

Sin red ni modelos (regla 3). El catálogo es un doble que registra las claves
pedidas; los textos son sintéticos ("texto A/B/C"), nunca contenido de wiki/
(regla 7). Los módulos se importan dentro de cada test para que la ausencia de
la implementación haga fallar cada test y no la colección del archivo.
"""

import ast
import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COVERAGE_PY = ROOT / "server" / "coverage.py"
REAL_MESSAGES = ROOT / "server" / "messages" / "es-CL.yaml"

BASE_ENTRIES = {
    "no_answer": "texto A",
    "no_answer_placeholder": "texto B",
    "partial_notice": "texto C",
}
EMPTY_VALUES = ["", "   ", "\n"]

P1 = object()
P2 = object()


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def _cov():
    mod = importlib.import_module("coverage")
    assert Path(mod.__file__).resolve() == COVERAGE_PY
    return mod


def _messages():
    return importlib.import_module("messages")


class FakeCatalog:
    """Doble de MessageCatalog: registra cada clave pedida."""

    def __init__(self, **overrides):
        self.entries = {**BASE_ENTRIES, **overrides}
        self.calls: list[str] = []

    def get(self, key: str) -> str:
        self.calls.append(key)
        if key not in self.entries:
            raise _messages().MissingMessageError(f"message key not found: {key!r}")
        return self.entries[key]


def _decision(**kwargs):
    return _cov().CoverageDecision(**kwargs)


# --------------------------------------------------------------------------
# CA1 · Cobertura completa
# --------------------------------------------------------------------------


def test_10_ca1_full_answers_without_message():
    """@10 CA1 full con páginas → answer sin mensaje ni aviso y sin consultar el catálogo."""
    cov = _cov()
    catalog = FakeCatalog()
    result = {"coverage": "full", "pages": (P1,), "missing": ()}

    got = cov.decide(result, catalog)

    assert got == _decision(
        decision="answer", coverage="full", message=None, log_gap=False, notice=None
    )
    assert catalog.calls == []


# --------------------------------------------------------------------------
# CA2 · Cobertura parcial
# --------------------------------------------------------------------------


def test_10_ca2_partial_answers_with_notice_and_logs_gap():
    """@10 CA2 partial → answer con notice = partial_notice tal cual y log_gap."""
    cov = _cov()
    catalog = FakeCatalog(partial_notice="  texto C  ")
    result = {"coverage": "partial", "pages": (P1, P2), "missing": ("aspecto uno",)}

    got = cov.decide(result, catalog)

    assert got == _decision(
        decision="answer",
        coverage="partial",
        message=None,
        log_gap=True,
        notice="  texto C  ",
    )
    assert catalog.calls == ["partial_notice"]
    assert "aspecto uno" not in got.notice


def test_10_ca2_partial_base_catalog_notice_exact():
    """@10 CA2 con el catálogo base, notice es exactamente "texto C"."""
    cov = _cov()
    catalog = FakeCatalog()
    result = {"coverage": "partial", "pages": (P1, P2), "missing": ("aspecto uno",)}

    got = cov.decide(result, catalog)

    assert got.notice == "texto C"
    assert got.message is None
    assert catalog.calls == ["partial_notice"]


# --------------------------------------------------------------------------
# CA3 · Sin cobertura
# --------------------------------------------------------------------------


def test_10_ca3_none_returns_no_answer_text():
    """@10 CA3 a none → no_answer con message = no_answer; no pide placeholder ni aviso."""
    cov = _cov()
    catalog = FakeCatalog()
    result = {"coverage": "none", "pages": (), "missing": ()}

    got = cov.decide(result, catalog)

    assert got == _decision(
        decision="no_answer",
        coverage="none",
        message="texto A",
        log_gap=True,
        notice=None,
    )
    assert "no_answer_placeholder" not in catalog.calls
    assert "partial_notice" not in catalog.calls


def test_10_ca3_none_uses_placeholder_when_no_answer_empty():
    """@10 CA3 b none con no_answer = "" → message = no_answer_placeholder."""
    cov = _cov()
    catalog = FakeCatalog(no_answer="")
    result = {"coverage": "none", "pages": (), "missing": ()}

    got = cov.decide(result, catalog)

    assert got == _decision(
        decision="no_answer",
        coverage="none",
        message="texto B",
        log_gap=True,
        notice=None,
    )
    assert "partial_notice" not in catalog.calls


def test_10_ca3_message_is_exact_catalog_value():
    """@10 CA3 message no se recorta, no se interpola y no incluye missing ni páginas."""
    cov = _cov()
    catalog = FakeCatalog(no_answer="  texto A {missing}  ")
    result = {"coverage": "none", "pages": (), "missing": ("aspecto uno",)}

    got = cov.decide(result, catalog)

    assert got.message == "  texto A {missing}  "
    assert "aspecto uno" not in got.message


# --------------------------------------------------------------------------
# CA4 · Nunca responder sin páginas
# --------------------------------------------------------------------------


@pytest.mark.parametrize("coverage", ["full", "partial"])
@pytest.mark.parametrize("pages", [(), []], ids=["tuple", "list"])
@pytest.mark.parametrize("missing", [(), ("aspecto uno",)], ids=["sin", "con"])
def test_10_ca4_no_pages_never_answers(coverage, pages, missing):
    """@10 CA4 full/partial sin páginas → no_answer, coverage none, log_gap."""
    cov = _cov()
    catalog = FakeCatalog()
    result = {"coverage": coverage, "pages": pages, "missing": missing}

    got = cov.decide(result, catalog)

    assert got == _decision(
        decision="no_answer",
        coverage="none",
        message="texto A",
        log_gap=True,
        notice=None,
    )
    assert "partial_notice" not in catalog.calls


# --------------------------------------------------------------------------
# CA5 · Entrada inválida
# --------------------------------------------------------------------------

_INVALID_RESULTS = [
    pytest.param({"coverage": "FULL", "pages": (P1,), "missing": ()}, id="cov-FULL"),
    pytest.param({"coverage": "otro", "pages": (P1,), "missing": ()}, id="cov-otro"),
    pytest.param({"coverage": "", "pages": (P1,), "missing": ()}, id="cov-vacio"),
    pytest.param({"coverage": None, "pages": (P1,), "missing": ()}, id="cov-None"),
    pytest.param({"coverage": 1, "pages": (P1,), "missing": ()}, id="cov-int"),
    pytest.param({"pages": (P1,), "missing": ()}, id="sin-coverage"),
    pytest.param({"coverage": "full", "missing": ()}, id="sin-pages"),
    pytest.param({"coverage": "full", "pages": None, "missing": ()}, id="pages-None"),
    pytest.param({"coverage": "full", "pages": 5, "missing": ()}, id="pages-int"),
    pytest.param({"coverage": "full", "pages": "p1", "missing": ()}, id="pages-str"),
    pytest.param({"coverage": "full", "pages": {P1}, "missing": ()}, id="pages-set"),
    pytest.param(None, id="result-None"),
    pytest.param([("coverage", "full"), ("pages", (P1,))], id="result-list"),
]


@pytest.mark.parametrize("result", _INVALID_RESULTS)
def test_10_ca5_invalid_result_raises(result):
    """@10 CA5 entrada inválida → ValueError("invalid retrieval result") sin tocar el catálogo."""
    cov = _cov()
    catalog = FakeCatalog()

    with pytest.raises(ValueError) as exc:
        cov.decide(result, catalog)

    assert str(exc.value) == "invalid retrieval result"
    assert catalog.calls == []


def test_10_ca5_extra_keys_are_ignored():
    """@10 CA5 (caso borde) claves extra en result se ignoran."""
    cov = _cov()
    catalog = FakeCatalog()
    result = {"coverage": "full", "pages": (P1,), "missing": (), "extra": 1}

    assert cov.decide(result, catalog).decision == "answer"


# --------------------------------------------------------------------------
# CA6 · Textos vacíos en el catálogo
# --------------------------------------------------------------------------


@pytest.mark.parametrize("empty", EMPTY_VALUES, ids=["vacio", "espacios", "salto"])
def test_10_ca6_empty_messages(empty):
    """@10 CA6 a b d e f: textos vacíos → excepciones o alternativa según el caso."""
    cov = _cov()

    # (a) ambas vacías → EmptyNoAnswerError
    both_empty = FakeCatalog(no_answer=empty, no_answer_placeholder=empty)
    with pytest.raises(cov.EmptyNoAnswerError):
        cov.require_no_answer(both_empty)

    # (b) no_answer vacío y placeholder con texto → placeholder
    assert cov.require_no_answer(FakeCatalog(no_answer=empty)) == "texto B"

    # (d) decide con none y ambas vacías → EmptyNoAnswerError
    with pytest.raises(cov.EmptyNoAnswerError):
        cov.decide({"coverage": "none", "pages": (), "missing": ()}, both_empty)

    # (e) decide con full y páginas no lanza nada
    got = cov.decide({"coverage": "full", "pages": (P1,), "missing": ()}, both_empty)
    assert got.decision == "answer"

    # (f) partial_notice vacío → EmptyMessageError en decide y en require_partial_notice
    empty_notice = FakeCatalog(partial_notice=empty)
    with pytest.raises(cov.EmptyMessageError):
        cov.decide(
            {"coverage": "partial", "pages": (P1,), "missing": ("aspecto uno",)},
            empty_notice,
        )
    with pytest.raises(cov.EmptyMessageError):
        cov.require_partial_notice(empty_notice)


def test_10_ca6_partial_notice_with_text():
    """@10 CA6 f require_partial_notice devuelve "texto C" si tiene texto."""
    cov = _cov()
    assert cov.require_partial_notice(FakeCatalog()) == "texto C"


def test_10_ca6_no_answer_with_text_skips_placeholder():
    """@10 CA6 c no_answer con texto → se devuelve sin consultar la alternativa."""
    cov = _cov()
    catalog = FakeCatalog()
    assert cov.require_no_answer(catalog) == "texto A"
    assert catalog.calls == ["no_answer"]

    no_placeholder = FakeCatalog()
    del no_placeholder.entries["no_answer_placeholder"]
    assert cov.require_no_answer(no_placeholder) == "texto A"
    assert no_placeholder.calls == ["no_answer"]


def test_10_ca6_yaml_null_counts_as_empty(tmp_path):
    """@10 CA6 un YAML con null cuenta como "" (catálogo real de @04 en tmp_path)."""
    cov = _cov()
    path = tmp_path / "es-CL.yaml"
    path.write_text(
        "no_answer: null\nno_answer_placeholder: null\npartial_notice: null\n",
        encoding="utf-8",
    )
    catalog = _messages().load_messages(path)

    with pytest.raises(cov.EmptyNoAnswerError):
        cov.require_no_answer(catalog)
    with pytest.raises(cov.EmptyMessageError):
        cov.require_partial_notice(catalog)


def test_10_ca6_errors_hierarchy_and_safe_text():
    """@10 CA6 g EmptyNoAnswerError hereda de EmptyMessageError; textos sin rutas ni catálogo."""
    cov = _cov()
    assert issubclass(cov.EmptyNoAnswerError, cov.EmptyMessageError)

    secret = "   "
    catalog = FakeCatalog(
        no_answer=secret, no_answer_placeholder=secret, partial_notice=secret
    )
    msgs = []
    with pytest.raises(cov.EmptyNoAnswerError) as e1:
        cov.require_no_answer(catalog)
    msgs.append(str(e1.value))
    with pytest.raises(cov.EmptyMessageError) as e2:
        cov.require_partial_notice(catalog)
    msgs.append(str(e2.value))

    for text in msgs:
        assert "/" not in text and "\\" not in text
        for value in BASE_ENTRIES.values():
            assert value not in text


def test_10_ca6_missing_key_propagates_unwrapped():
    """@10 CA6 (caso borde) MissingMessageError de catalog.get se propaga sin envolver."""
    cov = _cov()
    catalog = FakeCatalog()
    del catalog.entries["partial_notice"]
    with pytest.raises(_messages().MissingMessageError):
        cov.decide({"coverage": "partial", "pages": (P1,), "missing": ()}, catalog)


# --------------------------------------------------------------------------
# CA7 · Consistencia con @07 y @09
# --------------------------------------------------------------------------


def test_10_ca7_consistent_with_eval_and_gaplog():
    """@10 CA7 DECISIONS = @07 eval_harness.DECISIONS y log_gap coincide con @09 GAP_COVERAGE."""
    cov = _cov()
    eval_harness = importlib.import_module("eval_harness")
    gaplog = importlib.import_module("gaplog")

    assert cov.DECISIONS == ("answer", "no_answer") == eval_harness.DECISIONS

    logged = set()
    for c in cov.COVERAGE_VALUES:
        pages = (P1,) if c != "none" else ()
        got = cov.decide({"coverage": c, "pages": pages, "missing": ()}, FakeCatalog())
        if got.log_gap:
            logged.add(c)
    assert logged == set(gaplog.GAP_COVERAGE)


# --------------------------------------------------------------------------
# CA8 · Decisión pura
# --------------------------------------------------------------------------

FORBIDDEN_MODULES = {
    "pathlib",
    "os",
    "io",
    "shutil",
    "tempfile",
    "logging",
    "subprocess",
    "socket",
    "urllib",
    "http",
    "gateway",
    "providers",
    "navigator",
    "gaplog",
    "messages",
    "main",
    "config",
    "openai",
    "anthropic",
    "groq",
    "httpx",
    "requests",
}
FORBIDDEN_ATTR_CALLS = {"open", "write_text", "write_bytes", "mkdir", "touch"}


def _top_level_imports(tree: ast.AST) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "sin imports relativos"
            names.append((node.module or "").split(".")[0])
    return names


def test_10_ca8_coverage_module_is_pure():
    """@10 CA8 a b c coverage.py solo importa stdlib, nada prohibido, sin open ni escrituras."""
    cov = _cov()
    # la implementación de @10 debe existir para que este test tenga sentido
    assert hasattr(cov, "decide")

    tree = ast.parse(COVERAGE_PY.read_text(encoding="utf-8"))
    imports = _top_level_imports(tree)

    for name in imports:
        assert name == "__future__" or name in sys.stdlib_module_names, name
        assert name not in FORBIDDEN_MODULES, name

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            assert func.id != "open"
        elif isinstance(func, ast.Attribute):
            assert func.attr not in FORBIDDEN_ATTR_CALLS, func.attr


def test_10_ca8_decide_creates_no_files(tmp_path, monkeypatch):
    """@10 CA8 d CA1–CA4 con tmp_path como cwd no crean archivos."""
    cov = _cov()
    monkeypatch.chdir(tmp_path)

    cases = [
        {"coverage": "full", "pages": (P1,), "missing": ()},
        {"coverage": "partial", "pages": (P1, P2), "missing": ("aspecto uno",)},
        {"coverage": "none", "pages": (), "missing": ()},
        {"coverage": "full", "pages": [], "missing": ()},
        {"coverage": "partial", "pages": (), "missing": ("aspecto uno",)},
    ]
    for result in cases:
        cov.decide(result, FakeCatalog())
    cov.decide(
        {"coverage": "none", "pages": (), "missing": ()}, FakeCatalog(no_answer="")
    )

    assert list(os.scandir(tmp_path)) == []


def test_10_ca8_classify_coverage_unchanged():
    """@10 CA8 e COVERAGE_VALUES y classify_coverage (@08) no cambian."""
    cov = _cov()
    assert hasattr(cov, "decide")
    assert cov.COVERAGE_VALUES == ("full", "partial", "none")
    assert cov.classify_coverage([], []) == "none"
    assert cov.classify_coverage([], ["aspecto uno"]) == "none"
    assert cov.classify_coverage(["alfa"], ["aspecto uno"]) == "partial"
    assert cov.classify_coverage(["alfa"], []) == "full"


# --------------------------------------------------------------------------
# CA9 · Textos reales disponibles
# --------------------------------------------------------------------------


def test_10_ca9_real_messages_available():
    """@10 CA9 a b c d messages/es-CL.yaml real entrega textos no vacíos y etiquetados."""
    cov = _cov()
    config = importlib.import_module("config")
    messages = _messages()

    path = config.load_settings({}).messages_path
    assert Path(path).resolve() == REAL_MESSAGES.resolve()
    catalog = messages.load_messages(path)

    # (a) y (b): textos no vacíos (no se compara el texto exacto)
    no_answer = cov.require_no_answer(catalog)
    assert isinstance(no_answer, str) and no_answer.strip()
    notice = cov.require_partial_notice(catalog)
    assert isinstance(notice, str) and notice.strip()

    # (d) no_answer sigue vacío → hoy el texto viene de no_answer_placeholder
    assert catalog.get("no_answer").strip() == ""
    assert no_answer == catalog.get("no_answer_placeholder")

    # (c) etiquetas exactas en la línea anterior
    lines = REAL_MESSAGES.read_text(encoding="utf-8").splitlines()

    def _prev(prefix):
        idx = next(i for i, ln in enumerate(lines) if ln.startswith(prefix))
        assert idx > 0
        return lines[idx - 1]

    assert _prev("no_answer_placeholder:") == "# @10 CA9"
    assert _prev("partial_notice:") == "# @10 CA2 CA9"
    assert _prev("no_answer:") == "# @04 CA7"
