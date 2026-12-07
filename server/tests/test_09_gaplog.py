"""Tests de @09: registro de vacíos y trazas (server/gaplog.py).

Sin red ni modelos. Todo se escribe en tmp_path (nunca logs/ real, reglas 3 y 6).
Los textos de pregunta y de `missing` son sintéticos (nunca contenido de wiki/,
regla 7). Los límites (MAX_*) se leen del módulo, no se escriben a mano, salvo
los valores que el plan fija explícitamente en los CA (1000 caracteres).
El módulo bajo prueba se importa dentro de cada test para que su ausencia haga
fallar cada test y no la colección del archivo completo.
"""

import ast
import importlib
import json
import re
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GAPLOG_PY = ROOT / "server" / "gaplog.py"

FIXED_NOW = datetime(2026, 12, 2, 10, 0, 0, 123000, tzinfo=UTC)
TS = "2026-12-02T10:00:00.123+00:00"
QUESTION = "pregunta uno"

GAP_KEYS = [
    "id",
    "ts",
    "access_id",
    "question",
    "coverage",
    "pages",
    "missing",
    "missing_count",
]
TRACE_KEYS = [
    "ts",
    "access_id",
    "question",
    "coverage",
    "pages",
    "missing",
    "missing_count",
    "provider",
    "latency_ms",
    "error",
    "gap_id",
]

ALLOWED_IMPORTS = {
    "__future__",
    "collections",
    "dataclasses",
    "datetime",
    "json",
    "os",
    "pathlib",
    "re",
    "threading",
    "typing",
    "uuid",
}


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def _gl():
    mod = importlib.import_module("gaplog")
    assert Path(mod.__file__).resolve() == GAPLOG_PY
    return mod


def _now():
    return FIXED_NOW


def _writer(logs_dir: Path, **kw):
    gl = _gl()
    kw.setdefault("now", _now)
    kw.setdefault("new_id", lambda: "g1")
    return gl.LogWriter(logs_dir, **kw)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def _gap_kwargs(**over):
    kw = {
        "access_id": "t-01",
        "question": QUESTION,
        "coverage": "partial",
        "pages": ("dom-a/alfa.md",),
        "missing": ("aspecto uno",),
    }
    kw.update(over)
    return kw


def _trace_kwargs(**over):
    kw = {
        "access_id": "t-01",
        "question": QUESTION,
        "coverage": "partial",
        "pages": ("dom-a/alfa.md",),
        "missing": ("aspecto uno",),
        "provider": "prov-a",
        "latency_ms": 1234,
        "error": None,
        "gap_id": "g1",
    }
    kw.update(over)
    return kw


def _call(writer, method: str, **over):
    if method == "gap":
        return writer.record_gap(**_gap_kwargs(**over))
    return writer.record_trace(**_trace_kwargs(**over))


def _filename(gl, method: str) -> str:
    return gl.GAPS_FILENAME if method == "gap" else gl.TRACES_FILENAME


def _ok_value(method: str):
    return "g1" if method == "gap" else True


def _fail_value(method: str):
    return None if method == "gap" else False


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


# --------------------------------------------------------------------------
# CA1
# --------------------------------------------------------------------------


def test_09_ca1_gap_none_appended(tmp_path):
    """@09 CA1 vacío sin cobertura: crea el directorio, línea exacta y append."""
    gl = _gl()
    logs = tmp_path / "logs"
    assert not logs.exists()
    w = _writer(logs)

    got = w.record_gap(
        access_id="t-01", question=QUESTION, coverage="none", pages=(), missing=()
    )
    assert got == "g1"
    assert logs.is_dir()
    gaps = logs / gl.GAPS_FILENAME
    assert gl.GAPS_FILENAME == "gaps.jsonl"
    first = _dump(
        {
            "id": "g1",
            "ts": TS,
            "access_id": "t-01",
            "question": QUESTION,
            "coverage": "none",
            "pages": [],
            "missing": [],
            "missing_count": 0,
        }
    )
    assert gaps.read_text(encoding="utf-8") == first

    got2 = w.record_gap(
        access_id=None, question=QUESTION, coverage="none", pages=(), missing=()
    )
    assert got2 == "g1"
    lines = _lines(gaps)
    assert len(lines) == 2
    assert lines[0] == first
    second = json.loads(lines[1])
    assert second["access_id"] is None
    assert list(second.keys()) == GAP_KEYS
    assert not (logs / gl.TRACES_FILENAME).exists()


# --------------------------------------------------------------------------
# CA2
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "coverage",
    ["partial", "full", None, "FULL", "otro"],
    ids=["partial", "full", "None", "FULL", "otro"],
)
def test_09_ca2_gap_partial_and_full_rejected(tmp_path, coverage):
    """@09 CA2 partial se registra en orden; full/None/FULL/otro → ValueError sin archivo."""
    gl = _gl()
    logs = tmp_path / "logs"
    w = _writer(logs)
    pages = ("dom-a/alfa.md", "dom-b/gamma.md")
    missing = ("aspecto uno", "aspecto dos")
    gaps = logs / gl.GAPS_FILENAME

    if coverage == "partial":
        got = w.record_gap(
            access_id="t-01",
            question=QUESTION,
            coverage=coverage,
            pages=pages,
            missing=missing,
        )
        assert got == "g1"
        lines = _lines(gaps)
        assert len(lines) == 1
        obj = json.loads(lines[0])
        assert obj["coverage"] == "partial"
        assert obj["pages"] == ["dom-a/alfa.md", "dom-b/gamma.md"]
        assert obj["missing"] == ["aspecto uno", "aspecto dos"]
        assert obj["missing_count"] == 2
        assert list(obj.keys()) == GAP_KEYS
    else:
        with pytest.raises(ValueError):
            w.record_gap(
                access_id="t-01",
                question=QUESTION,
                coverage=coverage,
                pages=pages,
                missing=missing,
            )
        assert not gaps.exists()


# --------------------------------------------------------------------------
# CA3
# --------------------------------------------------------------------------


def test_09_ca3_trace_line_and_error_trace(tmp_path):
    """@09 CA3 traza con pregunta, traza de error y aislamiento entre bitácoras."""
    gl = _gl()
    logs = tmp_path / "logs"
    w = _writer(logs)
    traces = logs / gl.TRACES_FILENAME
    gaps = logs / gl.GAPS_FILENAME
    assert gl.TRACES_FILENAME == "traces.jsonl"

    got = w.record_trace(
        access_id="t-01",
        question=QUESTION,
        coverage="partial",
        pages=("dom-a/alfa.md",),
        missing=("aspecto uno",),
        provider="prov-a",
        latency_ms=1234,
        error=None,
        gap_id="g1",
    )
    assert got is True
    first = _dump(
        {
            "ts": TS,
            "access_id": "t-01",
            "question": QUESTION,
            "coverage": "partial",
            "pages": ["dom-a/alfa.md"],
            "missing": ["aspecto uno"],
            "missing_count": 1,
            "provider": "prov-a",
            "latency_ms": 1234,
            "error": None,
            "gap_id": "g1",
        }
    )
    assert traces.read_text(encoding="utf-8") == first
    assert not gaps.exists()

    got_err = w.record_trace(
        access_id="t-01",
        question=QUESTION,
        coverage=None,
        pages=(),
        missing=(),
        provider=None,
        latency_ms=0,
        error="gateway_unavailable",
        gap_id=None,
    )
    assert got_err is True
    lines = _lines(traces)
    assert len(lines) == 2
    assert lines[0] == first
    assert lines[1] == _dump(
        {
            "ts": TS,
            "access_id": "t-01",
            "question": QUESTION,
            "coverage": None,
            "pages": [],
            "missing": [],
            "missing_count": 0,
            "provider": None,
            "latency_ms": 0,
            "error": "gateway_unavailable",
            "gap_id": None,
        }
    )
    assert not gaps.exists()

    # record_gap no toca traces.jsonl
    before = traces.read_bytes()
    assert w.record_gap(**_gap_kwargs()) == "g1"
    assert traces.read_bytes() == before
    assert gaps.exists()


# --------------------------------------------------------------------------
# CA4
# --------------------------------------------------------------------------

_PAGE_DOUBLE = types.SimpleNamespace(path="dom-a/alfa.md", text="texto sintético")

# (campo, id, valor o callable(gl) -> valor)
_COMMON_INVALID = [
    ("question", "none", None),
    ("question", "int", 123),
    ("question", "empty", ""),
    ("question", "blank", "   "),
    ("access_id", "empty", ""),
    ("access_id", "space", "con espacio"),
    ("access_id", "too_long", "a" * 65),
    ("access_id", "non_ascii", "ñ"),
    ("access_id", "int", 7),
    ("pages", "bare_str", "dom-a/alfa.md"),
    ("pages", "page_object", (_PAGE_DOUBLE,)),
    ("pages", "absolute", ("/abs/alfa.md",)),
    ("pages", "dotdot", ("../alfa.md",)),
    ("pages", "inner_dotdot", ("dom-a/../alfa.md",)),
    ("pages", "not_md", ("dom-a/alfa.txt",)),
    ("pages", "space", ("dom a/alfa.md",)),
    ("pages", "too_long_path", ("a/" * 100 + "x.md",)),
    (
        "pages",
        "too_many",
        lambda gl: tuple(f"dom-a/p{i}.md" for i in range(gl.MAX_PAGES_LOGGED + 1)),
    ),
    ("missing", "bare_str", "aspecto uno"),
    ("missing", "int_item", (7,)),
    ("missing", "none_item", (None,)),
    ("missing", "empty_item", ("",)),
    ("missing", "blank_item", ("   ",)),
    ("missing", "item_too_long", lambda gl: ("x" * (gl.MAX_MISSING_CHARS + 1),)),
    (
        "missing",
        "too_many",
        lambda gl: ("aspecto uno",) * (gl.MAX_MISSING_LOGGED + 1),
    ),
    ("missing", "over_total_with_empty", ("x" * 1001, "")),
    ("missing", "over_total_with_blank", ("x" * 1001, "   ")),
    ("missing", "over_total_with_int", ("x" * 1001, 7)),
]

_TRACE_ONLY_INVALID = [
    ("coverage", "FULL", "FULL"),
    ("coverage", "empty", ""),
    ("coverage", "otro", "otro"),
    ("provider", "empty", ""),
    ("provider", "space", "a b"),
    ("provider", "too_long", "p" * 65),
    ("latency_ms", "negative", -1),
    ("latency_ms", "float", 1.5),
    ("latency_ms", "bool", True),
    ("latency_ms", "none", None),
    ("error", "empty", ""),
    ("error", "not_snake", "Gateway Unavailable"),
    ("error", "too_long", "x" * 41),
    ("gap_id", "empty", ""),
    ("gap_id", "space", "con espacio"),
]

_CA4_CASES = [
    pytest.param(m, f, v, id=f"{m}-{f}-{i}")
    for m in ("gap", "trace")
    for (f, i, v) in _COMMON_INVALID
] + [
    pytest.param("trace", f, v, id=f"trace-{f}-{i}")
    for (f, i, v) in _TRACE_ONLY_INVALID
]


def _secret_texts(field, value, question):
    """Textos que no deben aparecer en el mensaje del ValueError."""
    texts = [question]
    if field == "missing":
        items = [value] if isinstance(value, str) else list(value)
        for item in items:
            if isinstance(item, str) and item.strip():
                texts.append(item[:20] if len(item) > 20 else item)
    return texts


@pytest.mark.parametrize(("method", "field", "value"), _CA4_CASES)
def test_09_ca4_invalid_inputs_nothing_written(tmp_path, method, field, value):
    """@09 CA4 entradas inválidas → ValueError antes de escribir, sin pregunta ni missing en el mensaje."""
    gl = _gl()
    if callable(value):
        value = value(gl)
    logs = tmp_path / "logs"
    w = _writer(logs)
    # Pregunta reconocible para comprobar que no se filtra en el mensaje.
    question = "pregunta sintetica reservada"
    over = {field: value}
    if field != "question":
        over["question"] = question

    with pytest.raises(ValueError) as exc:
        _call(w, method, **over)

    msg = str(exc.value)
    secrets = _secret_texts(field, value, question)
    for s in secrets:
        assert s not in msg
    if isinstance(value, str) and len(value.strip()) >= 4:
        assert value not in msg
    assert not (logs / gl.GAPS_FILENAME).exists()
    assert not (logs / gl.TRACES_FILENAME).exists()


# --------------------------------------------------------------------------
# CA5
# --------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["gap", "trace"])
def test_09_ca5_question_single_line_and_truncated(tmp_path, method):
    """@09 CA5 pregunta con saltos y comillas en una línea; no ASCII literal; corte sin strip."""
    gl = _gl()
    assert gl.MAX_QUESTION_CHARS == 1000

    # (a) una sola línea, JSON válido, no ASCII literal
    logs_a = tmp_path / "a"
    w = _writer(logs_a)
    q = '¿Línea 1?\n"Línea 2"'
    assert _call(w, method, question=q) == _ok_value(method)
    raw = (logs_a / _filename(gl, method)).read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    assert len(lines) == 1
    assert lines[0].endswith("\n")
    assert json.loads(lines[0])["question"] == q
    assert "¿" in raw and "í" in raw
    assert "\\u00" not in raw

    # (b) corte a MAX_QUESTION_CHARS sin strip()
    logs_b = tmp_path / "b"
    w = _writer(logs_b)
    long_q = "  " + "q" * (gl.MAX_QUESTION_CHARS + 48)
    assert len(long_q) == gl.MAX_QUESTION_CHARS + 50
    assert _call(w, method, question=long_q) == _ok_value(method)
    lines = _lines(logs_b / _filename(gl, method))
    assert len(lines) == 1
    stored = json.loads(lines[0])["question"]
    assert stored == long_q[: gl.MAX_QUESTION_CHARS]
    assert len(stored) == 1000


# --------------------------------------------------------------------------
# CA6
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case", ["logs_dir_is_file", "target_is_dir", "target_is_symlink"]
)
@pytest.mark.parametrize("method", ["gap", "trace"])
def test_09_ca6_write_failures_return_falsy(tmp_path, method, case):
    """@09 CA6 a–c fallas de disco (OSError) → None/False sin excepción; el symlink no se sigue."""
    gl = _gl()
    logs = tmp_path / "logs"
    other = tmp_path / "otro.txt"
    if case == "logs_dir_is_file":
        logs.write_text("no soy un directorio", encoding="utf-8")
    else:
        logs.mkdir()
        target = logs / _filename(gl, method)
        if case == "target_is_dir":
            target.mkdir()
        else:
            other.write_text("ORIG", encoding="utf-8")
            target.symlink_to(other)

    w = _writer(logs)
    got = _call(w, method)
    assert got is _fail_value(method)
    if case == "target_is_symlink":
        assert other.read_text(encoding="utf-8") == "ORIG"
    if case == "logs_dir_is_file":
        assert logs.read_text(encoding="utf-8") == "no soy un directorio"


@pytest.mark.parametrize("method", ["gap", "trace"])
def test_09_ca6_non_oserror_propagates(tmp_path, monkeypatch, method):
    """@09 CA6 d solo se captura OSError: un RuntimeError de os.write se propaga."""
    gl = _gl()

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(gl.os, "write", boom)
    w = _writer(tmp_path / "logs")
    with pytest.raises(RuntimeError, match="boom"):
        _call(w, method)


# --------------------------------------------------------------------------
# CA7
# --------------------------------------------------------------------------


def _import_roots(tree: ast.AST) -> set[str]:
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                roots.add("." * node.level + (node.module or ""))
            else:
                roots.add((node.module or "").split(".")[0])
    return roots


def test_09_ca7_metadata_only_and_isolation(tmp_path):
    """@09 CA7 imports acotados, claves exactas de Interfaz y append sin leer el archivo previo."""
    gl = _gl()

    # (a) imports
    src = GAPLOG_PY.read_text(encoding="utf-8")
    roots = _import_roots(ast.parse(src))
    assert roots <= ALLOWED_IMPORTS, roots - ALLOWED_IMPORTS
    for banned in (
        "wiki_tools",
        "navigator",
        "coverage",
        "gateway",
        "providers",
        "config",
        "messages",
        "logging",
        "socket",
        "http",
        "urllib",
        "requests",
        "httpx",
    ):
        assert banned not in roots
    assert "# @09 CA7" in src

    # (b) claves exactas en cada línea (corrida CA1 + CA3 + CA9)
    logs = tmp_path / "logs"
    w = _writer(logs)
    w.record_gap(
        access_id="t-01", question=QUESTION, coverage="none", pages=(), missing=()
    )
    w.record_gap(**_gap_kwargs(access_id=None))
    w.record_gap(**_gap_kwargs(missing=("x" * 200,) * 4 + ("y" * 201,)))
    w.record_trace(**_trace_kwargs())
    w.record_trace(
        **_trace_kwargs(
            coverage=None,
            pages=(),
            missing=(),
            provider=None,
            latency_ms=0,
            error="gateway_unavailable",
            gap_id=None,
        )
    )
    w.record_trace(**_trace_kwargs(missing=("x" * 200,) * 5 + ("z",)))
    gap_lines = _lines(logs / gl.GAPS_FILENAME)
    trace_lines = _lines(logs / gl.TRACES_FILENAME)
    assert len(gap_lines) == 3
    assert len(trace_lines) == 3
    for line in gap_lines:
        assert list(json.loads(line).keys()) == GAP_KEYS
    for line in trace_lines:
        assert list(json.loads(line).keys()) == TRACE_KEYS

    # (c) contenido previo no JSON se conserva
    logs_c = tmp_path / "c"
    logs_c.mkdir()
    gaps_c = logs_c / gl.GAPS_FILENAME
    gaps_c.write_text("basura\n", encoding="utf-8")
    w = _writer(logs_c)
    assert w.record_gap(**_gap_kwargs()) == "g1"
    lines = _lines(gaps_c)
    assert len(lines) == 2
    assert lines[0] == "basura\n"
    assert list(json.loads(lines[1]).keys()) == GAP_KEYS


# --------------------------------------------------------------------------
# CA8
# --------------------------------------------------------------------------


def test_09_ca8_concurrent_appends(tmp_path):
    """@09 CA8 4 hilos × 50 record_gap con new_id por defecto: 200 líneas íntegras e ids únicos."""
    gl = _gl()
    logs = tmp_path / "logs"
    w = gl.LogWriter(logs, now=_now)
    returned = []
    returned_lock = threading.Lock()

    def worker(n: int) -> None:
        for i in range(50):
            got = w.record_gap(**_gap_kwargs(question=f"pregunta {n}-{i}"))
            with returned_lock:
                returned.append(got)

    # El executor propaga cualquier excepción de un hilo vía result().
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(worker, n) for n in range(4)]
        for fut in futures:
            fut.result()
    assert len(returned) == 200
    assert all(isinstance(r, str) for r in returned)

    lines = _lines(logs / gl.GAPS_FILENAME)
    assert len(lines) == 200
    ids = set()
    questions = set()
    hex32 = re.compile(r"^[0-9a-f]{32}$")
    for line in lines:
        assert line.endswith("\n")
        obj = json.loads(line)
        assert list(obj.keys()) == GAP_KEYS
        assert obj["ts"] == TS
        assert hex32.match(obj["id"])
        ids.add(obj["id"])
        questions.add(obj["question"])
    assert len(ids) == 200
    assert len(questions) == 200


# --------------------------------------------------------------------------
# CA9
# --------------------------------------------------------------------------

_CA9_CASES = {
    "a_at_threshold": (("x" * 200,) * 5, True, 5),
    "b_over_same_count": (("x" * 200,) * 4 + ("y" * 201,), False, 5),
    "c_over_by_count": (("x" * 200,) * 5 + ("z",), False, 6),
}


@pytest.mark.parametrize("case", list(_CA9_CASES))
@pytest.mark.parametrize("method", ["gap", "trace"])
def test_09_ca9_missing_total_threshold(tmp_path, method, case):
    """@09 CA9 umbral de 1000 caracteres: en el umbral se escribe el texto; sobre él, solo la cantidad."""
    gl = _gl()
    assert gl.MAX_MISSING_TOTAL_CHARS == 1000
    missing, keeps_text, count = _CA9_CASES[case]
    total = sum(len(m) for m in missing)
    assert total == (1000 if keeps_text else 1001)

    logs = tmp_path / "logs"
    w = _writer(logs)
    assert _call(w, method, coverage="partial", missing=missing) == _ok_value(method)

    lines = _lines(logs / _filename(gl, method))
    assert len(lines) == 1
    line = lines[0]
    obj = json.loads(line)
    assert list(obj.keys()) == (GAP_KEYS if method == "gap" else TRACE_KEYS)
    assert obj["missing_count"] == count
    if keeps_text:
        assert obj["missing"] == list(missing)
    else:
        assert obj["missing"] is None
        assert "xxxxxxxxxx" not in line
        assert "y" * 201 not in line
        assert '"z"' not in line
