"""Tests de @07: harness de evaluación (server/eval_harness.py) y destino `make eval`.

Sin red ni modelos: el pipeline y el reloj son falsos y se definen aquí. Los
archivos (preguntas, línea base, server/chains.yaml) son sintéticos y se escriben
en tmp_path con KB_ROOT apuntando ahí; nunca contenido real de wiki/ (regla 7).
El módulo bajo prueba se importa dentro de cada test para que su ausencia haga
fallar cada test por separado y no la colección del archivo completo.
"""

import ast
import importlib
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "server"
EVAL_HARNESS_PY = API_DIR / "eval_harness.py"
MAKEFILE = ROOT / "Makefile"

TODAY = date(2026, 12, 1)
SECRET_EXC = "secreto-x"
SECRET_VALUE = "valorsecretoinvalido"

# CA12: expresión de ruta absoluta definida en el plan.
ABS_PATH_PATTERN = r"""(?:^|[\s"'(=:])/\w"""
ABS_PATH_RE = re.compile(ABS_PATH_PATTERN, re.MULTILINE)

# CA3: reloj falso (inicio, fin) por pregunta → 100, 200, 300, 400 ms.
CLOCK_VALUES = (0.0, 0.1, 1.0, 1.2, 2.0, 2.3, 3.0, 3.4)
EXPECTED_LATENCIES = (100, 200, 300, 400)

QUESTION_KEYS = {
    "type",
    "id",
    "specs",
    "expect",
    "expected_pages",
    "decision",
    "coverage",
    "pages_read",
    "citations",
    "citation_violation",
    "provider",
    "fallback_from",
    "latency_ms",
    "error",
}
SUMMARY_KEYS = {
    "type",
    "chain",
    "spec",
    "date",
    "total",
    "spec_subset",
    "baseline",
    "regressions",
    "review",
}
METRICS_KEYS = {
    "n",
    "decision_accuracy",
    "page_recall",
    "citation_precision",
    "citation_violations",
    "citation_violation_ids",
    "errors",
    "latency_ms_p50",
    "latency_ms_p95",
    "providers",
}


def _eh():
    mod = importlib.import_module("eval_harness")
    assert Path(mod.__file__).resolve() == EVAL_HARNESS_PY
    return mod


def _gw():
    return importlib.import_module("gateway")


# --------------------------------------------------------------------------
# Dobles: reloj falso y pipeline falso
# --------------------------------------------------------------------------


class FakeClock:
    """Devuelve los valores dados en orden; registra cada llamada en `log`."""

    def __init__(self, values=CLOCK_VALUES, log: list | None = None) -> None:
        self._values = list(values)
        self.calls = 0
        self.log = log if log is not None else []

    def __call__(self) -> float:
        self.log.append("clock")
        value = self._values[self.calls]
        self.calls += 1
        return value


class FakePipeline:
    """run_one falso: respuesta por texto de pregunta; registra argumentos."""

    def __init__(self, by_text: dict, log: list | None = None) -> None:
        self.by_text = by_text
        self.args: list = []
        self.log = log if log is not None else []

    def __call__(self, *args, **kwargs):
        self.log.append("run")
        self.args.append((args, kwargs))
        result = self.by_text[args[0]]
        if isinstance(result, BaseException):
            raise result
        if callable(result):
            return result()
        return result


class FakeFactory:
    """pipeline_factory falso: registra el nombre de la cadena recibido."""

    def __init__(self, pipeline_builder: Callable[[], object] | None = None) -> None:
        self.calls: list = []
        self._builder = pipeline_builder

    def __call__(self, chain):
        self.calls.append(chain)
        assert self._builder is not None, "pipeline_factory no debía llamarse"
        return self._builder()


# --------------------------------------------------------------------------
# Conjunto de ejemplo (CA5, CA6, CA14)
# --------------------------------------------------------------------------

EXAMPLE_QUESTIONS = [
    {
        "id": "q1",
        "question": "PREGUNTA_SINTETICA_UNO sobre alfa",
        "expected_pages": ["alfa", "beta"],
        "expect": "answer",
        "specs": ["07"],
    },
    {
        "id": "q2",
        "question": "PREGUNTA_SINTETICA_DOS sobre gamma",
        "expected_pages": ["gamma"],
        "expect": "answer",
        "specs": ["07", "05"],
    },
    {
        "id": "q3",
        "question": "PREGUNTA_SINTETICA_TRES sin cobertura",
        "expected_pages": [],
        "expect": "no_answer",
        "specs": ["05"],
    },
    {
        "id": "q4",
        "question": "PREGUNTA_SINTETICA_CUATRO que falla",
        "expected_pages": [],
        "expect": "no_answer",
        "specs": [],
    },
]
QUESTION_TEXTS = [q["question"] for q in EXAMPLE_QUESTIONS]


def _example_outcomes(eh, gw) -> dict:
    """Texto de pregunta → Outcome o excepción (tabla "Conjunto de ejemplo")."""
    return {
        QUESTION_TEXTS[0]: eh.Outcome(
            decision="answer",
            coverage="full",
            pages_read=("alfa",),
            citations=("alfa",),
            citation_violation=False,
            provider="p1",
        ),
        QUESTION_TEXTS[1]: eh.Outcome(
            decision="answer",
            coverage="partial",
            pages_read=("gamma", "delta"),
            citations=("gamma", "delta", "epsilon"),
            citation_violation=True,
            provider="p2",
            attempts=(gw.Attempt("p1", "m1", "rate_limit"),),
        ),
        QUESTION_TEXTS[2]: eh.Outcome(
            decision="no_answer",
            coverage="none",
            pages_read=(),
            citations=(),
            citation_violation=False,
            provider=None,
        ),
        QUESTION_TEXTS[3]: RuntimeError(SECRET_EXC),
    }


def _example_eval_questions(eh) -> tuple:
    return tuple(
        eh.EvalQuestion(
            id=q["id"],
            question=q["question"],
            expected_pages=tuple(q["expected_pages"]),
            expect=q["expect"],
            specs=tuple(q["specs"]),
        )
        for q in EXAMPLE_QUESTIONS
    )


def _rec(eh, rid, **kw):
    fields = {
        "id": rid,
        "specs": (),
        "expect": "answer",
        "expected_pages": (),
        "decision": None,
        "coverage": None,
        "pages_read": (),
        "citations": (),
        "citation_violation": False,
        "provider": None,
        "fallback_from": (),
        "latency_ms": 0,
        "error": None,
    }
    fields.update(kw)
    return eh.QuestionRecord(**fields)


def _example_records(eh) -> tuple:
    return (
        _rec(
            eh,
            "q1",
            specs=("07",),
            expected_pages=("alfa", "beta"),
            decision="answer",
            coverage="full",
            pages_read=("alfa",),
            citations=("alfa",),
            provider="p1",
            latency_ms=100,
        ),
        _rec(
            eh,
            "q2",
            specs=("07", "05"),
            expected_pages=("gamma",),
            decision="answer",
            coverage="partial",
            pages_read=("gamma", "delta"),
            citations=("gamma", "delta", "epsilon"),
            citation_violation=True,
            provider="p2",
            fallback_from=("p1",),
            latency_ms=200,
        ),
        _rec(
            eh,
            "q3",
            specs=("05",),
            expect="no_answer",
            decision="no_answer",
            coverage="none",
            latency_ms=300,
        ),
        _rec(eh, "q4", expect="no_answer", latency_ms=400, error="RuntimeError"),
    )


def _metrics(eh, **kw):
    fields = {
        "n": 4,
        "decision_accuracy": 0.75,
        "page_recall": 0.75,
        "citation_precision": 0.5,
        "citation_violations": 1,
        "citation_violation_ids": ("q2",),
        "errors": 1,
        "latency_ms_p50": 200,
        "latency_ms_p95": 400,
        "providers": {},
    }
    fields.update(kw)
    return eh.Metrics(**fields)


# --------------------------------------------------------------------------
# KB_ROOT sintético
# --------------------------------------------------------------------------

CHAINS = {
    "providers": {"fake_a": {"no_training": True}, "fake_b": {"no_training": True}},
    "chains": {
        "dev": {
            "first_token_timeout_s": 5,
            "fast": [
                {"provider": "fake_a", "model": "fa-1"},
                {"provider": "fake_b", "model": "fb-1"},
            ],
            "smart": [
                {"provider": "fake_a", "model": "fa-2"},
                {"provider": "fake_b", "model": "fb-2"},
            ],
        }
    },
}


def _jsonl(rows) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _make_kb(root: Path, questions=EXAMPLE_QUESTIONS) -> Path:
    (root / "server" / "eval").mkdir(parents=True, exist_ok=True)
    (root / "server").mkdir(parents=True, exist_ok=True)
    (root / "server" / "eval" / "questions.jsonl").write_text(
        _jsonl(questions), "utf-8"
    )
    (root / "server" / "chains.yaml").write_text(yaml.safe_dump(CHAINS), "utf-8")
    # Sanidad del doble: el chains.yaml sintético es válido para load_chains.
    assert "dev" in _gw().load_chains(root / "server" / "chains.yaml")
    return root


def _env(root: Path) -> dict:
    return {"KB_ROOT": str(root)}


def _result_files(root: Path) -> list:
    results = root / "server" / "eval" / "results"
    if not results.exists():
        return []
    return sorted(p for p in results.rglob("*") if p.is_file())


def _assert_clean_stderr(err: str, tmp_path: Path, texts=QUESTION_TEXTS) -> None:
    assert str(tmp_path) not in err
    assert not ABS_PATH_RE.search(err), err
    for text in texts:
        assert text not in err


def _read_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


# --------------------------------------------------------------------------
# CA1 · CA2 · load_questions
# --------------------------------------------------------------------------


def test_07_ca1_load_valid_questions(tmp_path):
    """@07 CA1 tres líneas válidas con una en blanco intermedia; archivo vacío."""
    eh = _eh()
    rows = EXAMPLE_QUESTIONS[:3]
    path = tmp_path / "questions.jsonl"
    text = _jsonl(rows[:2]) + "   \n" + _jsonl(rows[2:])
    path.write_text(text, "utf-8")

    result = eh.load_questions(path)

    assert isinstance(result, tuple)
    assert len(result) == 3
    for q, row in zip(result, rows, strict=True):
        assert isinstance(q, eh.EvalQuestion)
        assert q.id == row["id"]
        assert q.question == row["question"]
        assert q.expect == row["expect"]
        assert isinstance(q.expected_pages, tuple)
        assert isinstance(q.specs, tuple)
        assert q.expected_pages == tuple(row["expected_pages"])
        assert q.specs == tuple(row["specs"])

    empty = tmp_path / "empty.jsonl"
    empty.write_text("", "utf-8")
    assert eh.load_questions(empty) == ()


SECRET_Q = "PREGUNTA_SECRETA_LINEA_DEFECTUOSA"


def _valid_row(qid: str, **over) -> dict:
    row = {
        "id": qid,
        "question": SECRET_Q,
        "expected_pages": ["alfa"],
        "expect": "answer",
        "specs": ["07"],
    }
    row.update(over)
    return row


def _drop(key):
    def f(row):
        del row[key]
        return row

    return f


def _set(**over):
    def f(row):
        row.update(over)
        return row

    return f


# (nombre, transformación de la fila defectuosa o línea cruda, posición N)
INVALID_QUESTION_CASES = [
    ("not_json", '{"id": "qx", "question": "' + SECRET_Q + '", ', 1),
    ("not_object", json.dumps([SECRET_Q]), 2),
    ("missing_key", _drop("specs"), 3),
    ("extra_key", _set(extra=1), 1),
    ("id_empty", _set(id=""), 2),
    ("id_not_text", _set(id=5), 3),
    ("id_repeated", _set(id="ok1"), 2),
    ("question_empty", _set(question=""), 3),
    ("question_not_text", _set(question=5), 1),
    ("expect_invalid", _set(expect="maybe"), 2),
    ("pages_not_list", _set(expected_pages="alfa"), 3),
    ("pages_bad_id", _set(expected_pages=["../x"]), 1),
    ("pages_empty_answer", _set(expected_pages=[]), 2),
    ("pages_nonempty_no_answer", _set(expect="no_answer"), 3),
    ("specs_not_list", _set(specs="07"), 1),
    ("specs_one_digit", _set(specs=["7"]), 2),
    ("specs_three_digits", _set(specs=["007"]), 3),
    ("specs_int", _set(specs=[7]), 2),
]


@pytest.mark.parametrize(
    ("defect", "n"),
    [(c[1], c[2]) for c in INVALID_QUESTION_CASES],
    ids=[c[0] for c in INVALID_QUESTION_CASES],
)
def test_07_ca2_invalid_questions_rejected(tmp_path, defect, n):
    """@07 CA2 línea N defectuosa → QuestionsError con "línea N", sin texto ni ruta."""
    eh = _eh()
    if isinstance(defect, str):
        bad_line = defect
    else:
        bad_line = json.dumps(defect(_valid_row("qbad")), ensure_ascii=False)
    lines = [
        json.dumps(_valid_row(f"ok{i}", question=f"Pregunta válida {i}"))
        for i in range(1, 4)
    ]
    lines.insert(n - 1, bad_line)
    path = tmp_path / "questions.jsonl"
    path.write_text("\n".join(lines) + "\n", "utf-8")

    with pytest.raises(eh.QuestionsError) as info:
        eh.load_questions(path)

    message = str(info.value)
    assert f"línea {n}" in message
    assert SECRET_Q not in message
    assert str(tmp_path) not in message


# --------------------------------------------------------------------------
# CA3 · CA4 · run_eval
# --------------------------------------------------------------------------


def test_07_ca3_run_eval_passes_only_question_text():
    """@07 CA3 run_one recibe solo el texto; orden, reloj y latency_ms."""
    eh = _eh()
    gw = _gw()
    questions = _example_eval_questions(eh)
    outcomes = _example_outcomes(eh, gw)
    # q4 responde en vez de fallar; q3 devuelve listas (se aceptan como tuplas).
    outcomes[QUESTION_TEXTS[3]] = eh.Outcome(
        decision="no_answer",
        coverage="none",
        pages_read=[],
        citations=[],
        citation_violation=False,
        provider=None,
        attempts=[],
    )
    log: list = []
    clock = FakeClock(log=log)
    pipeline = FakePipeline(outcomes, log=log)

    records = eh.run_eval(questions, pipeline, clock)

    assert pipeline.args == [((text,), {}) for text in QUESTION_TEXTS]
    assert all(type(args[0]) is str for args, _ in pipeline.args)
    assert log == ["clock", "run", "clock"] * 4
    assert isinstance(records, tuple)
    assert all(isinstance(r, eh.QuestionRecord) for r in records)
    assert tuple(r.id for r in records) == ("q1", "q2", "q3", "q4")
    assert tuple(r.latency_ms for r in records) == EXPECTED_LATENCIES

    r1, r2, _, r4 = records
    assert r1.specs == ("07",)
    assert r1.expect == "answer"
    assert r1.expected_pages == ("alfa", "beta")
    assert r1.decision == "answer"
    assert r1.coverage == "full"
    assert r1.pages_read == ("alfa",)
    assert r1.citations == ("alfa",)
    assert r1.citation_violation is False
    assert r1.provider == "p1"
    assert r1.fallback_from == ()
    assert r1.error is None
    assert r2.fallback_from == ("p1",)
    assert r2.citation_violation is True
    assert r4.pages_read == ()
    assert r4.citations == ()
    assert isinstance(r4.pages_read, tuple)
    assert isinstance(r4.citations, tuple)


def _outcome_kwargs(**over):
    kw = {
        "decision": "answer",
        "coverage": "full",
        "pages_read": ("alfa",),
        "citations": ("alfa",),
        "citation_violation": False,
        "provider": SECRET_VALUE,
    }
    kw.update(over)
    return kw


# (nombre, fábrica del resultado inválido, error esperado)
INVALID_OUTCOME_CASES = [
    ("none", lambda eh: None),
    ("dict", lambda eh: _outcome_kwargs()),
    ("str", lambda eh: SECRET_VALUE),
    ("decision", lambda eh: eh.Outcome(**_outcome_kwargs(decision="maybe"))),
    ("coverage", lambda eh: eh.Outcome(**_outcome_kwargs(coverage="most"))),
    ("pages_str", lambda eh: eh.Outcome(**_outcome_kwargs(pages_read="alfa"))),
    ("pages_dotdot", lambda eh: eh.Outcome(**_outcome_kwargs(pages_read=("../x",)))),
    ("pages_empty_id", lambda eh: eh.Outcome(**_outcome_kwargs(pages_read=("",)))),
    ("pages_int", lambda eh: eh.Outcome(**_outcome_kwargs(pages_read=(7,)))),
    ("citations_str", lambda eh: eh.Outcome(**_outcome_kwargs(citations="alfa"))),
    ("citations_dotdot", lambda eh: eh.Outcome(**_outcome_kwargs(citations=["../x"]))),
    ("violation_int", lambda eh: eh.Outcome(**_outcome_kwargs(citation_violation=1))),
    (
        "provider_empty",
        lambda eh: eh.Outcome(
            **_outcome_kwargs(provider="", pages_read=(SECRET_VALUE,))
        ),
    ),
    ("provider_int", lambda eh: eh.Outcome(**_outcome_kwargs(provider=5))),
    ("attempts_str", lambda eh: eh.Outcome(**_outcome_kwargs(attempts="p1"))),
    ("attempts_items", lambda eh: eh.Outcome(**_outcome_kwargs(attempts=("p1",)))),
]

PIPELINE_ERROR_CASES = [("exception", None)] + [
    (name, factory) for name, factory in INVALID_OUTCOME_CASES
]


@pytest.mark.parametrize(
    ("case", "factory"),
    PIPELINE_ERROR_CASES,
    ids=[c[0] for c in PIPELINE_ERROR_CASES],
)
def test_07_ca4_pipeline_errors_recorded_without_text(case, factory):
    """@07 CA4 excepción o resultado inválido → registro vacío con error y latencia."""
    eh = _eh()
    gw = _gw()
    questions = _example_eval_questions(eh)[:3]
    outcomes = _example_outcomes(eh, gw)
    target = QUESTION_TEXTS[1]
    if factory is None:
        outcomes[target] = RuntimeError(SECRET_EXC)
        expected_error = "RuntimeError"
    else:
        invalid = factory(eh)
        outcomes[target] = lambda: invalid
        expected_error = "invalid_outcome"
    pipeline = FakePipeline(outcomes)

    records = eh.run_eval(questions, pipeline, FakeClock())

    assert len(pipeline.args) == 3  # la corrida continúa
    assert tuple(r.id for r in records) == ("q1", "q2", "q3")
    assert tuple(r.latency_ms for r in records) == EXPECTED_LATENCIES[:3]
    assert records[0].error is None
    assert records[2].error is None
    bad = records[1]
    assert bad.error == expected_error
    assert bad.decision is None
    assert bad.coverage is None
    assert bad.pages_read == ()
    assert bad.citations == ()
    assert bad.citation_violation is False
    assert bad.provider is None
    assert bad.fallback_from == ()
    assert bad.latency_ms == 200
    dumped = repr(bad)
    assert SECRET_EXC not in dumped
    assert SECRET_VALUE not in dumped


# --------------------------------------------------------------------------
# CA5 · CA6 · CA7 · compute_metrics
# --------------------------------------------------------------------------


def test_07_ca5_metrics_example_set():
    """@07 CA5 métricas del conjunto de ejemplo."""
    eh = _eh()
    m = eh.compute_metrics(_example_records(eh))

    assert isinstance(m, eh.Metrics)
    assert m.n == 4
    assert m.decision_accuracy == 0.75
    assert m.page_recall == 0.75
    assert m.citation_precision == pytest.approx(2 / 3)
    assert m.citation_violations == 1
    assert m.citation_violation_ids == ("q2",)
    assert m.errors == 1
    assert m.latency_ms_p50 == 200
    assert m.latency_ms_p95 == 400


def test_07_ca6_provider_fallback_stats():
    """@07 CA6 respaldo por proveedor: answered, failed y fallback_rate."""
    eh = _eh()
    m = eh.compute_metrics(_example_records(eh))

    assert dict(m.providers) == {
        "p1": eh.ProviderStats(answered=1, failed=1, fallback_rate=0.5),
        "p2": eh.ProviderStats(answered=1, failed=0, fallback_rate=0.0),
    }


def test_07_ca7_empty_sets_metrics_none():
    """@07 CA7 conjunto vacío y conjunto solo no_answer sin citas."""
    eh = _eh()
    m = eh.compute_metrics(())
    assert m.n == 0
    assert m.errors == 0
    assert m.citation_violations == 0
    assert m.citation_violation_ids == ()
    assert dict(m.providers) == {}
    assert m.decision_accuracy is None
    assert m.page_recall is None
    assert m.citation_precision is None
    assert m.latency_ms_p50 is None
    assert m.latency_ms_p95 is None

    only_no_answer = (
        _rec(eh, "n1", expect="no_answer", decision="no_answer", coverage="none"),
        _rec(eh, "n2", expect="no_answer", decision="no_answer", coverage="none"),
    )
    m2 = eh.compute_metrics(only_no_answer)
    assert m2.n == 2
    assert m2.page_recall is None
    assert m2.citation_precision is None


# --------------------------------------------------------------------------
# CA8 · CA9 · CA10 · subconjunto y línea base
# --------------------------------------------------------------------------


def test_07_ca8_select_spec_subset():
    """@07 CA8 select_spec devuelve los registros etiquetados, en orden."""
    eh = _eh()
    records = (
        _rec(eh, "a", specs=("07",)),
        _rec(eh, "b", specs=("07", "05")),
        _rec(eh, "c", specs=("05",)),
        _rec(eh, "d", specs=()),
    )
    assert eh.select_spec(records, "07") == records[:2]
    assert eh.select_spec(records, "09") == ()


def test_07_ca9_compare_regressions():
    """@07 CA9 regla >0,02 tras redondeo; None no se compara; latencia no cuenta."""
    eh = _eh()
    baseline = _metrics(
        eh,
        decision_accuracy=0.90,
        page_recall=0.80,
        citation_precision=None,
        citation_violation_ids=("q2",),
        citation_violations=1,
        latency_ms_p95=300,
        providers={"p1": eh.ProviderStats(answered=4, failed=0, fallback_rate=0.0)},
    )
    current = _metrics(
        eh,
        decision_accuracy=0.87,
        page_recall=0.78,
        citation_precision=0.50,
        citation_violation_ids=("q2", "q9"),
        citation_violations=2,
        latency_ms_p95=900,
        providers={"p1": eh.ProviderStats(answered=1, failed=3, fallback_rate=0.75)},
    )

    assert eh.compare(current, baseline) == (
        eh.Regression("decision_accuracy", 0.90, 0.87),
        eh.Regression("citation_violations", None, None, new_ids=("q9",)),
    )
    assert eh.compare(current, None) == ()


def _baseline_dict() -> dict:
    return {
        "n": 4,
        "decision_accuracy": 0.75,
        "page_recall": 1,
        "citation_precision": None,
        "citation_violations": 1,
        "citation_violation_ids": ["q2"],
        "errors": 1,
        "latency_ms_p50": 200,
        "latency_ms_p95": None,
        "providers": {"p1": {"answered": 1, "failed": 1, "fallback_rate": 0.5}},
    }


def _bmod(fn):
    def f():
        data = _baseline_dict()
        fn(data)
        return json.dumps(data)

    return f


def _put(key, value):
    return _bmod(lambda d: d.__setitem__(key, value))


def _put_p1(value):
    return _bmod(lambda d: d["providers"].__setitem__("p1", value))


def _put_p1_field(key, value):
    return _bmod(lambda d: d["providers"]["p1"].__setitem__(key, value))


INVALID_BASELINE_CASES = [
    ("invalid_json", lambda: "{not json"),
    ("root_list", lambda: json.dumps([_baseline_dict()])),
    ("missing_key", _bmod(lambda d: d.pop("errors"))),
    ("extra_key", _put("extra", 1)),
    ("n_negative", _put("n", -1)),
    ("n_bool", _put("n", True)),
    ("n_float", _put("n", 4.0)),
    ("violations_str", _put("citation_violations", "1")),
    ("errors_bool", _put("errors", False)),
    ("accuracy_bool", _put("decision_accuracy", True)),
    ("accuracy_str", _put("decision_accuracy", "0.75")),
    ("recall_list", _put("page_recall", [1])),
    ("precision_str", _put("citation_precision", "x")),
    ("p50_float", _put("latency_ms_p50", 200.5)),
    ("p95_str", _put("latency_ms_p95", "400")),
    ("ids_str", _put("citation_violation_ids", "q2")),
    ("ids_int_item", _put("citation_violation_ids", [1])),
    ("providers_list", _put("providers", [])),
    ("provider_value_int", _put_p1(1)),
    ("provider_missing_key", _put_p1({"answered": 1, "failed": 1})),
    (
        "provider_extra_key",
        _put_p1({"answered": 1, "failed": 1, "fallback_rate": 0.5, "x": 0}),
    ),
    ("provider_answered_negative", _put_p1_field("answered", -1)),
    ("provider_failed_float", _put_p1_field("failed", 1.5)),
    ("provider_answered_bool", _put_p1_field("answered", True)),
    ("provider_rate_str", _put_p1_field("fallback_rate", "0.5")),
]


CA10_CASES = [("absent_and_valid", None)] + INVALID_BASELINE_CASES


@pytest.mark.parametrize(
    "build",
    [c[1] for c in CA10_CASES],
    ids=[c[0] for c in CA10_CASES],
)
def test_07_ca10_load_baseline(tmp_path, build):
    """@07 CA10 ausente → None; válida → Metrics; inválida → BaselineError sin rutas."""
    eh = _eh()
    path = tmp_path / "baseline.json"
    if build is not None:
        path.write_text(build(), "utf-8")
        with pytest.raises(eh.BaselineError) as info:
            eh.load_baseline(path)
        assert str(tmp_path) not in str(info.value)
        return

    assert eh.load_baseline(path) is None

    path.write_text(json.dumps(_baseline_dict()), "utf-8")
    m = eh.load_baseline(path)

    assert isinstance(m, eh.Metrics)
    assert m.n == 4
    assert m.decision_accuracy == 0.75
    assert m.page_recall == 1
    assert m.citation_precision is None
    assert m.citation_violations == 1
    assert tuple(m.citation_violation_ids) == ("q2",)
    assert m.errors == 1
    assert m.latency_ms_p50 == 200
    assert m.latency_ms_p95 is None
    assert dict(m.providers) == {
        "p1": eh.ProviderStats(answered=1, failed=1, fallback_rate=0.5)
    }


# --------------------------------------------------------------------------
# CA11 · write_results
# --------------------------------------------------------------------------


def test_07_ca11_write_results_metadata_only(tmp_path):
    """@07 CA11 nombre con sufijos, líneas question/summary, sin textos."""
    eh = _eh()
    records = _example_records(eh)
    providers = {"p1": eh.ProviderStats(answered=1, failed=1, fallback_rate=0.5)}
    total = _metrics(eh, providers=providers)
    subset = _metrics(eh, n=2, errors=0, providers={})
    regressions = (
        eh.Regression("decision_accuracy", 0.9, 0.75),
        eh.Regression("citation_violations", None, None, new_ids=("q2",)),
    )
    results_dir = tmp_path / "results"
    results_dir.mkdir()

    def write():
        return eh.write_results(
            results_dir,
            today=TODAY,
            spec="07",
            chain="dev",
            records=records,
            total=total,
            spec_subset=subset,
            baseline_present=False,
            regressions=regressions,
        )

    first = write()
    assert first == results_dir / "2026-12-01-07-dev.jsonl"
    first_bytes = first.read_bytes()

    rows = _read_jsonl(first)
    assert len(rows) == len(records) + 1
    for row, rec in zip(rows[:-1], records, strict=True):
        assert set(row) == QUESTION_KEYS
        assert row["type"] == "question"
        assert row["id"] == rec.id
        assert row["specs"] == list(rec.specs)
        assert row["expected_pages"] == list(rec.expected_pages)
        assert row["pages_read"] == list(rec.pages_read)
        assert row["citations"] == list(rec.citations)
        assert row["fallback_from"] == list(rec.fallback_from)
        assert row["latency_ms"] == rec.latency_ms
        assert row["error"] == rec.error

    summary = rows[-1]
    assert set(summary) == SUMMARY_KEYS
    assert summary["type"] == "summary"
    assert summary["chain"] == "dev"
    assert summary["spec"] == "07"
    assert summary["date"] == "2026-12-01"
    assert summary["baseline"] == "missing"
    assert summary["review"] == "pending"
    assert set(summary["total"]) == METRICS_KEYS
    assert summary["total"]["n"] == 4
    assert summary["total"]["citation_violation_ids"] == ["q2"]
    assert summary["total"]["providers"] == {
        "p1": {"answered": 1, "failed": 1, "fallback_rate": 0.5}
    }
    assert summary["spec_subset"]["n"] == 2
    assert summary["regressions"] == [
        {
            "metric": "decision_accuracy",
            "baseline": 0.9,
            "current": 0.75,
            "new_ids": [],
        },
        {
            "metric": "citation_violations",
            "baseline": None,
            "current": None,
            "new_ids": ["q2"],
        },
    ]

    text = first.read_text("utf-8")
    for question in QUESTION_TEXTS:
        assert question not in text
    assert SECRET_EXC not in text

    second = write()
    third = write()
    assert second == results_dir / "2026-12-01-07-dev-2.jsonl"
    assert third == results_dir / "2026-12-01-07-dev-3.jsonl"
    assert first.read_bytes() == first_bytes
    assert len(list(results_dir.iterdir())) == 3

    present = eh.write_results(
        results_dir,
        today=TODAY,
        spec="07",
        chain="dev",
        records=records,
        total=total,
        spec_subset=subset,
        baseline_present=True,
        regressions=(),
    )
    assert _read_jsonl(present)[-1]["baseline"] == "present"
    assert _read_jsonl(present)[-1]["regressions"] == []


# --------------------------------------------------------------------------
# CA12 · CA13 · CA14 · main
# --------------------------------------------------------------------------

ARGS_OK = ["--chain", "dev", "--spec", "07"]


def _break_chains_yaml(root: Path) -> None:
    (root / "server" / "chains.yaml").write_text("providers: [sin cerrar\n", "utf-8")


def _break_chains_schema(root: Path) -> None:
    data = json.loads(json.dumps(CHAINS))
    data["providers"]["fake_a"]["no_training"] = False
    (root / "server" / "chains.yaml").write_text(yaml.safe_dump(data), "utf-8")


def _invalid_question_line(root: Path) -> None:
    bad = dict(EXAMPLE_QUESTIONS[1], expect="maybe")
    rows = [EXAMPLE_QUESTIONS[0], bad]
    (root / "server" / "eval" / "questions.jsonl").write_text(_jsonl(rows), "utf-8")


def _invalid_baseline(root: Path) -> None:
    data = _baseline_dict()
    data["extra"] = 1
    (root / "server" / "eval" / "baseline.json").write_text(json.dumps(data), "utf-8")


# (nombre, argv, preparación del KB_ROOT, texto esperado en stderr)
CLI_VALIDATION_CASES = [
    (
        "spec_one_digit",
        ["--chain", "dev", "--spec", "7"],
        None,
        "spec inválido: use dos dígitos (NN)",
    ),
    (
        "spec_letters",
        ["--chain", "dev", "--spec", "abc"],
        None,
        "spec inválido: use dos dígitos (NN)",
    ),
    ("missing_chain", ["--spec", "07"], None, "usage:"),
    ("missing_spec", ["--chain", "dev"], None, "usage:"),
    (
        "unknown_chain",
        ["--chain", "nope", "--spec", "07"],
        None,
        "cadena desconocida: nope",
    ),
    (
        "chains_missing",
        ARGS_OK,
        lambda r: (r / "server" / "chains.yaml").unlink(),
        "configuración de cadenas no disponible",
    ),
    (
        "chains_broken_yaml",
        ARGS_OK,
        _break_chains_yaml,
        "configuración de cadenas inválida",
    ),
    (
        "chains_bad_schema",
        ARGS_OK,
        _break_chains_schema,
        "configuración de cadenas inválida",
    ),
    (
        "questions_invalid_line",
        ARGS_OK,
        _invalid_question_line,
        "preguntas de evaluación inválidas: ",
    ),
    (
        "questions_empty",
        ARGS_OK,
        lambda r: (r / "server" / "eval" / "questions.jsonl").write_text("", "utf-8"),
        "sin preguntas de evaluación",
    ),
    (
        "questions_missing",
        ARGS_OK,
        lambda r: (r / "server" / "eval" / "questions.jsonl").unlink(),
        "preguntas de evaluación no disponibles",
    ),
    ("baseline_invalid", ARGS_OK, _invalid_baseline, "línea base inválida: "),
]


@pytest.mark.parametrize(
    ("argv", "prepare", "expected"),
    [c[1:] for c in CLI_VALIDATION_CASES],
    ids=[c[0] for c in CLI_VALIDATION_CASES],
)
def test_07_ca12_cli_validation_exit_2(tmp_path, capsys, argv, prepare, expected):
    """@07 CA12 validaciones: código 2, mensaje prefabricado, sin rutas ni archivos."""
    eh = _eh()
    root = _make_kb(tmp_path / "kb")
    if prepare is not None:
        prepare(root)
    factory = FakeFactory()

    code = eh.main(
        list(argv),
        _env(root),
        today=TODAY,
        pipeline_factory=factory,
        clock=FakeClock(),
    )

    out, err = capsys.readouterr()
    assert code == 2
    assert any(line.startswith(expected) for line in err.splitlines()), err
    assert factory.calls == []
    assert _result_files(root) == []
    _assert_clean_stderr(err, tmp_path)
    assert str(tmp_path) not in out


def test_07_ca13_default_pipeline_unavailable(tmp_path, capsys):
    """@07 CA13 build_pipeline lanza PipelineUnavailable; main sale con 2."""
    eh = _eh()
    with pytest.raises(eh.PipelineUnavailable):
        eh.build_pipeline("dev")

    root = _make_kb(tmp_path / "kb")
    code = eh.main(ARGS_OK, _env(root), today=TODAY, clock=FakeClock())

    _, err = capsys.readouterr()
    assert code == 2
    assert "pipeline no disponible" in err
    _assert_clean_stderr(err, tmp_path)
    assert _result_files(root) == []


def _run_main(eh, root: Path, argv, capsys):
    gw = _gw()
    pipelines: list = []

    def builder():
        pipeline = FakePipeline(_example_outcomes(eh, gw))
        pipelines.append(pipeline)
        return pipeline

    factory = FakeFactory(builder)
    code = eh.main(
        list(argv),
        _env(root),
        today=TODAY,
        pipeline_factory=factory,
        clock=FakeClock(),
    )
    out, err = capsys.readouterr()
    return code, out, err, factory, pipelines


def _last_line(out: str) -> str:
    return out.rstrip("\n").splitlines()[-1]


def test_07_ca14_cli_full_run_with_fake_pipeline(tmp_path, capsys):
    """@07 CA14 corrida completa: casos a (sin base), b (regresión), c (@09), d (-2)."""
    eh = _eh()
    rel = "server/eval/results/2026-12-01-07-dev.jsonl"

    # a) sin baseline.json
    root_a = _make_kb(tmp_path / "a")
    code, out, err, factory, pipelines = _run_main(eh, root_a, ARGS_OK, capsys)
    assert code == 0, err
    assert factory.calls == ["dev"]
    assert [args for args, _ in pipelines[0].args] == [(t,) for t in QUESTION_TEXTS]
    result_a = root_a / rel
    assert _result_files(root_a) == [result_a]
    assert f"resultados: {rel}" in out
    assert "regresiones: 0" in out
    assert _last_line(out) == f"revisión pendiente: {rel} (persona o /eval-runner @07)"
    rows = _read_jsonl(result_a)
    summary = rows[-1]
    assert summary["total"]["n"] == 4
    assert summary["spec_subset"]["n"] == 2
    assert summary["review"] == "pending"
    assert summary["baseline"] == "missing"
    text = result_a.read_text("utf-8")
    for question in QUESTION_TEXTS:
        assert question not in text
    assert SECRET_EXC not in text
    assert not (root_a / "server" / "eval" / "baseline.json").exists()

    # b) baseline igual al total de a) salvo decision_accuracy 1.0
    root_b = _make_kb(tmp_path / "b")
    baseline = dict(summary["total"], decision_accuracy=1.0)
    baseline_path = root_b / "server" / "eval" / "baseline.json"
    baseline_path.write_text(json.dumps(baseline), "utf-8")
    baseline_bytes = baseline_path.read_bytes()
    code, out, err, _, _ = _run_main(eh, root_b, ARGS_OK, capsys)
    assert code == 1, err
    assert "regresiones: 1" in out
    assert _last_line(out) == f"revisión pendiente: {rel} (persona o /eval-runner @07)"
    summary_b = _read_jsonl(root_b / rel)[-1]
    assert summary_b["baseline"] == "present"
    assert summary_b["total"]["n"] == 4
    assert summary_b["spec_subset"]["n"] == 2
    assert summary_b["review"] == "pending"
    assert baseline_path.read_bytes() == baseline_bytes

    # c) sin baseline.json y --spec 09 (sin preguntas etiquetadas)
    root_c = _make_kb(tmp_path / "c")
    rel_c = "server/eval/results/2026-12-01-09-dev.jsonl"
    code, out, err, _, _ = _run_main(
        eh, root_c, ["--chain", "dev", "--spec", "09"], capsys
    )
    assert code == 0, err
    assert "subconjunto @09 vacío" in out
    assert f"resultados: {rel_c}" in out
    assert _last_line(out) == (
        f"revisión pendiente: {rel_c} (persona o /eval-runner @09)"
    )
    summary_c = _read_jsonl(root_c / rel_c)[-1]
    assert summary_c["spec_subset"]["n"] == 0
    assert summary_c["total"]["n"] == 4
    assert summary_c["review"] == "pending"

    # d) dos corridas seguidas: la segunda usa sufijo -2; la primera no cambia
    root_d = _make_kb(tmp_path / "d")
    rel_d2 = "server/eval/results/2026-12-01-07-dev-2.jsonl"
    code1, _, err1, _, _ = _run_main(eh, root_d, ARGS_OK, capsys)
    assert code1 == 0, err1
    first_bytes = (root_d / rel).read_bytes()
    code2, out2, err2, _, _ = _run_main(eh, root_d, ARGS_OK, capsys)
    assert code2 == 0, err2
    assert (root_d / rel_d2).is_file()
    assert f"resultados: {rel_d2}" in out2
    assert _last_line(out2) == (
        f"revisión pendiente: {rel_d2} (persona o /eval-runner @07)"
    )
    assert (root_d / rel).read_bytes() == first_bytes


# --------------------------------------------------------------------------
# CA15 · Makefile
# --------------------------------------------------------------------------


def _target_block(lines: list, name: str) -> tuple:
    for i, line in enumerate(lines):
        if line.startswith(f"{name}:"):
            recipe = []
            for nxt in lines[i + 1 :]:
                if not nxt.startswith("\t"):
                    break
                recipe.append(nxt.strip())
            return line, recipe
    raise AssertionError(f"destino {name} no encontrado")


def test_07_ca15_makefile_eval_target():
    """@07 CA15 destino eval: uso, comando del harness y etiquetas intactas."""
    text = MAKEFILE.read_text("utf-8")
    lines = text.splitlines()

    eval_line, recipe = _target_block(lines, "eval")
    assert "# @07 CA15" in eval_line
    assert any(
        "uso: make eval CHAIN=dev SPEC=NN" in r and "exit 2" in r for r in recipe
    )
    assert (
        "cd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)"
        in recipe
    )
    assert "se implementa en un spec" not in text

    test_line, _ = _target_block(lines, "test")
    lint_line, _ = _target_block(lines, "lint")
    assert "# @01 CA4" in test_line
    assert "# @01 CA5 @02 CA6" in lint_line


# --------------------------------------------------------------------------
# CA16 · imports directos
# --------------------------------------------------------------------------

ALLOWED_IMPORTS = {
    "__future__",
    "argparse",
    "collections",
    "dataclasses",
    "datetime",
    "json",
    "math",
    "pathlib",
    "re",
    "sys",
    "time",
    "typing",
    "config",
    "gateway",
    "wiki_tools",
}
FORBIDDEN_IMPORTS = {
    "providers",
    "messages",
    "logging",
    "httpx",
    "socket",
    "http",
    "urllib",
    "requests",
    "openai",
    "anthropic",
    "google",
    "groq",
    "mistralai",
    "cohere",
    "ollama",
}


def test_07_ca16_allowed_imports_only():
    """@07 CA16 imports directos en la lista permitida; cabecera `# @07 CA16`."""
    source = EVAL_HARNESS_PY.read_text("utf-8")
    tree = ast.parse(source)

    imported: list = []
    import_lines: list = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name.split(".")[0] for alias in node.names]
            import_lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "sin imports relativos"
            assert node.module is not None
            imported.append(node.module.split(".")[0])
            import_lines.append(node.lineno)

    assert imported, "el módulo debe tener imports"
    assert set(imported) <= ALLOWED_IMPORTS, set(imported) - ALLOWED_IMPORTS
    assert not set(imported) & FORBIDDEN_IMPORTS

    lines = source.splitlines()
    marker = [i + 1 for i, line in enumerate(lines) if "# @07 CA16" in line]
    assert marker, "falta la cabecera de imports `# @07 CA16`"
    assert marker[0] < min(import_lines)

    # La expresión de rutas absolutas del módulo es la del plan (CA12, CA13).
    eh = _eh()
    assert eh.ABS_PATH_RE.pattern == ABS_PATH_PATTERN
