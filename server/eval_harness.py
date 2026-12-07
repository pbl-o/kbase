"""Deterministic evaluation harness behind `make eval` and `/eval-runner`.

@07 CA1-CA16. Loads `eval/questions.jsonl`, runs an injected pipeline that
only receives the question text, computes metrics, compares them against
`eval/baseline.json` and writes `eval/results/<date>-<spec>-<chain>.jsonl`
with metadata only (no question, answer or exception text, no paths).
"""

# @07 CA16
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from typing import Any

from config import load_settings
from gateway import Attempt, ChainConfigError, load_chains
from wiki_tools import PAGE_ID_RE

SPEC_RE: re.Pattern[str] = re.compile(r"^\d{2}$", re.ASCII)
DECISIONS: tuple[str, ...] = ("answer", "no_answer")
COVERAGES: tuple[str, ...] = ("full", "partial", "none")
REGRESSION_THRESHOLD: float = 0.02
COMPARED_METRICS: tuple[str, ...] = (
    "decision_accuracy",
    "page_recall",
    "citation_precision",
)
# Used by tests to assert that no absolute path leaks to stderr (@07 CA12 CA13).
ABS_PATH_RE: re.Pattern[str] = re.compile(r"""(?:^|[\s"'(=:])/\w""")

_QUESTION_KEYS = frozenset({"id", "question", "expected_pages", "expect", "specs"})
_PROVIDER_STATS_KEYS = frozenset({"answered", "failed", "fallback_rate"})
_INVALID_OUTCOME = "invalid_outcome"

# Developer-facing CLI texts, fixed in code for now (D10, P3 still open).
MSG_SPEC_INVALID = "spec inválido: use dos dígitos (NN)"
MSG_CHAINS_MISSING = "configuración de cadenas no disponible"
MSG_CHAINS_INVALID = "configuración de cadenas inválida"
MSG_CHAIN_UNKNOWN = "cadena desconocida: {chain}"
MSG_QUESTIONS_MISSING = "preguntas de evaluación no disponibles"
MSG_QUESTIONS_EMPTY = "sin preguntas de evaluación"
MSG_QUESTIONS_INVALID = "preguntas de evaluación inválidas: {detail}"
MSG_BASELINE_INVALID = "línea base inválida: {detail}"
MSG_BASELINE_MISSING = "línea base no disponible"
MSG_PIPELINE_UNAVAILABLE = "pipeline no disponible"
MSG_WRITE_FAILED = "no se pudo escribir el archivo de resultados"


class QuestionsError(Exception):
    """@07 CA2 invalid questions file; says "línea N", never question text or paths."""


class BaselineError(Exception):
    """@07 CA10 invalid baseline file; never includes paths."""


class PipelineUnavailable(Exception):
    """@07 CA13 the real retrieve/answer pipeline is not wired yet."""


@dataclass(frozen=True)
class EvalQuestion:
    """@07 CA1 one validated line of `eval/questions.jsonl`."""

    id: str
    question: str
    expected_pages: tuple[str, ...]
    expect: str
    specs: tuple[str, ...]


@dataclass(frozen=True)
class Outcome:
    """@07 CA3 CA4 what the pipeline returns for one question."""

    decision: str
    coverage: str
    pages_read: tuple[str, ...]
    citations: tuple[str, ...]
    citation_violation: bool
    provider: str | None
    attempts: tuple[Attempt, ...] = ()


RunOne = Callable[[str], Outcome]
PipelineFactory = Callable[[str], RunOne]


@dataclass(frozen=True)
class QuestionRecord:
    """@07 CA3 CA4 CA11 metadata-only result of one question."""

    id: str
    specs: tuple[str, ...]
    expect: str
    expected_pages: tuple[str, ...]
    decision: str | None
    coverage: str | None
    pages_read: tuple[str, ...]
    citations: tuple[str, ...]
    citation_violation: bool
    provider: str | None
    fallback_from: tuple[str, ...]
    latency_ms: int
    error: str | None


@dataclass(frozen=True)
class ProviderStats:
    """@07 CA6 answered/failed counts per provider (informative, D5)."""

    answered: int
    failed: int
    fallback_rate: float


@dataclass(frozen=True)
class Metrics:
    """@07 CA5 CA6 CA7 CA10 aggregate metrics of a set of records."""

    n: int
    decision_accuracy: float | None
    page_recall: float | None
    citation_precision: float | None
    citation_violations: int
    citation_violation_ids: tuple[str, ...]
    errors: int
    latency_ms_p50: int | None
    latency_ms_p95: int | None
    providers: Mapping[str, ProviderStats]


@dataclass(frozen=True)
class Regression:
    """@07 CA9 one metric that got worse than the baseline."""

    metric: str
    baseline: float | None
    current: float | None
    new_ids: tuple[str, ...] = ()


# --- small type checks -------------------------------------------------------


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_page_id(value: Any) -> bool:
    return isinstance(value, str) and PAGE_ID_RE.fullmatch(value) is not None


def _is_spec(value: Any) -> bool:
    return isinstance(value, str) and SPEC_RE.fullmatch(value) is not None


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# --- questions ---------------------------------------------------------------


def _parse_question(line_no: int, raw: str, seen: set[str]) -> EvalQuestion:
    def fail(detail: str) -> QuestionsError:
        return QuestionsError(f"línea {line_no}: {detail}")

    try:
        data = json.loads(raw)
    except ValueError:
        raise fail("no es JSON válido") from None
    if not isinstance(data, dict):
        raise fail("debe ser un objeto JSON")
    keys = set(data)
    if keys != _QUESTION_KEYS:
        missing = sorted(_QUESTION_KEYS - keys)
        extra = sorted(str(k) for k in keys - _QUESTION_KEYS)
        parts = []
        if missing:
            parts.append(f"faltan claves {missing}")
        if extra:
            parts.append(f"claves no permitidas {extra}")
        raise fail("; ".join(parts))

    qid = data["id"]
    if not _is_text(qid):
        raise fail("'id' debe ser texto no vacío")
    if qid in seen:
        raise fail("'id' repetido")
    if not _is_text(data["question"]):
        raise fail("'question' debe ser texto no vacío")
    expect = data["expect"]
    if not isinstance(expect, str) or expect not in DECISIONS:
        raise fail("'expect' debe ser 'answer' o 'no_answer'")

    pages = data["expected_pages"]
    if not isinstance(pages, list):
        raise fail("'expected_pages' debe ser una lista")
    if not all(_is_page_id(p) for p in pages):
        raise fail("'expected_pages' contiene un id de página inválido")
    if expect == "answer" and not pages:
        raise fail("'expected_pages' no puede estar vacía con expect 'answer'")
    if expect == "no_answer" and pages:
        raise fail("'expected_pages' debe estar vacía con expect 'no_answer'")

    specs = data["specs"]
    if not isinstance(specs, list) or not all(_is_spec(s) for s in specs):
        raise fail("'specs' debe ser una lista de ids de dos dígitos")

    seen.add(qid)
    return EvalQuestion(
        id=qid,
        question=data["question"],
        expected_pages=tuple(pages),
        expect=expect,
        specs=tuple(specs),
    )


def load_questions(path: Path) -> tuple[EvalQuestion, ...]:
    """@07 CA1 CA2 load and strictly validate the questions file (D11).

    OSError (missing or unreadable file) propagates; `main` replaces it.
    """
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise QuestionsError("el archivo no es UTF-8 válido") from None
    seen: set[str] = set()
    questions = []
    for line_no, raw in enumerate(text.split("\n"), start=1):
        if raw.strip() == "":
            continue
        questions.append(_parse_question(line_no, raw, seen))
    return tuple(questions)


# --- run ---------------------------------------------------------------------


def _as_tuple(value: Any) -> tuple | None:
    return tuple(value) if isinstance(value, tuple | list) else None


def _validate_outcome(outcome: Any) -> tuple | None:
    """@07 CA4 return normalized fields, or None if the outcome is invalid."""
    if not isinstance(outcome, Outcome):
        return None
    if not isinstance(outcome.decision, str) or outcome.decision not in DECISIONS:
        return None
    if not isinstance(outcome.coverage, str) or outcome.coverage not in COVERAGES:
        return None
    pages = _as_tuple(outcome.pages_read)
    citations = _as_tuple(outcome.citations)
    attempts = _as_tuple(outcome.attempts)
    if pages is None or citations is None or attempts is None:
        return None
    if not all(_is_page_id(p) for p in pages + citations):
        return None
    if not isinstance(outcome.citation_violation, bool):
        return None
    if outcome.provider is not None and not _is_text(outcome.provider):
        return None
    if not all(isinstance(a, Attempt) for a in attempts):
        return None
    return (
        outcome.decision,
        outcome.coverage,
        pages,
        citations,
        outcome.citation_violation,
        outcome.provider,
        tuple(a.provider for a in attempts),
    )


def _empty_record(
    question: EvalQuestion, latency_ms: int, error: str
) -> QuestionRecord:
    return QuestionRecord(
        id=question.id,
        specs=question.specs,
        expect=question.expect,
        expected_pages=question.expected_pages,
        decision=None,
        coverage=None,
        pages_read=(),
        citations=(),
        citation_violation=False,
        provider=None,
        fallback_from=(),
        latency_ms=latency_ms,
        error=error,
    )


def run_eval(
    questions: Sequence[EvalQuestion],
    run_one: RunOne,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[QuestionRecord, ...]:
    """@07 CA3 CA4 run each question; the pipeline only sees the question text (D2)."""
    records = []
    for question in questions:
        start = clock()
        try:
            outcome: Any = run_one(question.question)
        except Exception as exc:  # noqa: BLE001 - recorded by class name only (D3)
            latency_ms = round((clock() - start) * 1000)
            records.append(_empty_record(question, latency_ms, type(exc).__name__))
            continue
        latency_ms = round((clock() - start) * 1000)

        valid = _validate_outcome(outcome)
        if valid is None:
            records.append(_empty_record(question, latency_ms, _INVALID_OUTCOME))
            continue
        decision, coverage, pages, citations, violation, provider, fallback = valid
        records.append(
            QuestionRecord(
                id=question.id,
                specs=question.specs,
                expect=question.expect,
                expected_pages=question.expected_pages,
                decision=decision,
                coverage=coverage,
                pages_read=pages,
                citations=citations,
                citation_violation=violation,
                provider=provider,
                fallback_from=fallback,
                latency_ms=latency_ms,
                error=None,
            )
        )
    return tuple(records)


# --- metrics -----------------------------------------------------------------


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _percentile(sorted_values: list[int], p: int) -> int | None:
    """@07 CA5 nearest-rank percentile (D4)."""
    if not sorted_values:
        return None
    rank = math.ceil(p / 100 * len(sorted_values))
    return sorted_values[max(rank, 1) - 1]


def compute_metrics(records: Sequence[QuestionRecord]) -> Metrics:
    """@07 CA5 CA6 CA7 macro metrics, nearest-rank latency, provider fallback."""
    n = len(records)
    decision_accuracy = (
        sum(1 for r in records if r.decision == r.expect) / n if n else None
    )

    recalls = []
    for r in records:
        if r.expect == "answer" and r.expected_pages:
            expected = set(r.expected_pages)
            recalls.append(len(expected & set(r.pages_read)) / len(expected))

    precisions = []
    for r in records:
        if r.citations:
            cited = set(r.citations)
            precisions.append(len(cited & set(r.expected_pages)) / len(cited))

    violation_ids = tuple(sorted(r.id for r in records if r.citation_violation))
    latencies = sorted(r.latency_ms for r in records)

    answered: dict[str, int] = {}
    failed: dict[str, int] = {}
    for r in records:
        if r.provider is not None:
            answered[r.provider] = answered.get(r.provider, 0) + 1
        for name in r.fallback_from:
            failed[name] = failed.get(name, 0) + 1
    providers = {}
    for name in sorted(set(answered) | set(failed)):
        a, f = answered.get(name, 0), failed.get(name, 0)
        providers[name] = ProviderStats(answered=a, failed=f, fallback_rate=f / (a + f))

    return Metrics(
        n=n,
        decision_accuracy=decision_accuracy,
        page_recall=_mean(recalls),
        citation_precision=_mean(precisions),
        citation_violations=len(violation_ids),
        citation_violation_ids=violation_ids,
        errors=sum(1 for r in records if r.error is not None),
        latency_ms_p50=_percentile(latencies, 50),
        latency_ms_p95=_percentile(latencies, 95),
        providers=providers,
    )


def select_spec(
    records: Sequence[QuestionRecord], spec: str
) -> tuple[QuestionRecord, ...]:
    """@07 CA8 records whose question is tagged with `spec`, in order."""
    return tuple(r for r in records if spec in r.specs)


# --- baseline ----------------------------------------------------------------


def compare(current: Metrics, baseline: Metrics | None) -> tuple[Regression, ...]:
    """@07 CA9 regressions beyond the threshold plus new citation violations (D5)."""
    if baseline is None:
        return ()
    regressions = []
    for name in COMPARED_METRICS:
        base, cur = getattr(baseline, name), getattr(current, name)
        if base is None or cur is None:
            continue
        if round(base - cur, 6) > REGRESSION_THRESHOLD:
            regressions.append(Regression(name, base, cur))
    new_ids = tuple(
        sorted(
            set(current.citation_violation_ids) - set(baseline.citation_violation_ids)
        )
    )
    if new_ids:
        regressions.append(
            Regression("citation_violations", None, None, new_ids=new_ids)
        )
    return tuple(regressions)


def _parse_provider_stats(name: Any, raw: Any) -> ProviderStats:
    if not isinstance(raw, dict) or set(raw) != _PROVIDER_STATS_KEYS:
        raise BaselineError(
            "cada proveedor debe tener exactamente answered, failed y fallback_rate"
        )
    if not _is_count(raw["answered"]) or not _is_count(raw["failed"]):
        raise BaselineError("answered y failed deben ser enteros >= 0")
    if not _is_number(raw["fallback_rate"]):
        raise BaselineError("fallback_rate debe ser un número")
    return ProviderStats(raw["answered"], raw["failed"], float(raw["fallback_rate"]))


def _parse_baseline(data: Any) -> Metrics:
    if not isinstance(data, dict):
        raise BaselineError("la raíz debe ser un objeto JSON")
    expected = {f.name for f in fields(Metrics)}
    keys = set(data)
    if keys != expected:
        missing = sorted(expected - keys)
        extra = sorted(str(k) for k in keys - expected)
        parts = []
        if missing:
            parts.append(f"faltan claves {missing}")
        if extra:
            parts.append(f"claves no permitidas {extra}")
        raise BaselineError("; ".join(parts))

    for key in ("n", "citation_violations", "errors"):
        if not _is_count(data[key]):
            raise BaselineError(f"'{key}' debe ser un entero >= 0")
    for key in COMPARED_METRICS:
        if data[key] is not None and not _is_number(data[key]):
            raise BaselineError(f"'{key}' debe ser un número o null")
    for key in ("latency_ms_p50", "latency_ms_p95"):
        value = data[key]
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int)
        ):
            raise BaselineError(f"'{key}' debe ser un entero o null")
    ids = data["citation_violation_ids"]
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise BaselineError("'citation_violation_ids' debe ser una lista de textos")
    raw_providers = data["providers"]
    if not isinstance(raw_providers, dict):
        raise BaselineError("'providers' debe ser un objeto")
    providers = {
        name: _parse_provider_stats(name, raw) for name, raw in raw_providers.items()
    }

    def as_float(value: Any) -> float | None:
        return None if value is None else float(value)

    return Metrics(
        n=data["n"],
        decision_accuracy=as_float(data["decision_accuracy"]),
        page_recall=as_float(data["page_recall"]),
        citation_precision=as_float(data["citation_precision"]),
        citation_violations=data["citation_violations"],
        citation_violation_ids=tuple(ids),
        errors=data["errors"],
        latency_ms_p50=data["latency_ms_p50"],
        latency_ms_p95=data["latency_ms_p95"],
        providers=providers,
    )


def load_baseline(path: Path) -> Metrics | None:
    """@07 CA10 strict baseline loader; None if the file does not exist (D7).

    Other OSError propagates; `main` replaces it with a fixed message.
    """
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BaselineError("no es JSON válido") from None
    return _parse_baseline(data)


# --- results -----------------------------------------------------------------


def _metrics_json(metrics: Metrics) -> dict[str, Any]:
    return {
        "n": metrics.n,
        "decision_accuracy": metrics.decision_accuracy,
        "page_recall": metrics.page_recall,
        "citation_precision": metrics.citation_precision,
        "citation_violations": metrics.citation_violations,
        "citation_violation_ids": list(metrics.citation_violation_ids),
        "errors": metrics.errors,
        "latency_ms_p50": metrics.latency_ms_p50,
        "latency_ms_p95": metrics.latency_ms_p95,
        "providers": {
            name: {
                "answered": s.answered,
                "failed": s.failed,
                "fallback_rate": s.fallback_rate,
            }
            for name, s in metrics.providers.items()
        },
    }


def _record_json(record: QuestionRecord) -> dict[str, Any]:
    return {
        "type": "question",
        "id": record.id,
        "specs": list(record.specs),
        "expect": record.expect,
        "expected_pages": list(record.expected_pages),
        "decision": record.decision,
        "coverage": record.coverage,
        "pages_read": list(record.pages_read),
        "citations": list(record.citations),
        "citation_violation": record.citation_violation,
        "provider": record.provider,
        "fallback_from": list(record.fallback_from),
        "latency_ms": record.latency_ms,
        "error": record.error,
    }


def write_results(
    results_dir: Path,
    today: date,
    spec: str,
    chain: str,
    records: Sequence[QuestionRecord],
    total: Metrics,
    spec_subset: Metrics,
    baseline_present: bool,
    regressions: Sequence[Regression],
) -> Path:
    """@07 CA11 CA14 write metadata-only results; never overwrite (D6, D12)."""
    summary = {
        "type": "summary",
        "chain": chain,
        "spec": spec,
        "date": today.isoformat(),
        "total": _metrics_json(total),
        "spec_subset": _metrics_json(spec_subset),
        "baseline": "present" if baseline_present else "missing",
        "regressions": [
            {
                "metric": r.metric,
                "baseline": r.baseline,
                "current": r.current,
                "new_ids": list(r.new_ids),
            }
            for r in regressions
        ],
        "review": "pending",
    }
    lines = [_record_json(r) for r in records] + [summary]
    content = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)

    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{today.isoformat()}-{spec}-{chain}"
    suffix = 1
    while True:
        name = f"{stem}.jsonl" if suffix == 1 else f"{stem}-{suffix}.jsonl"
        target = results_dir / name
        try:
            with target.open("x", encoding="utf-8") as handle:
                handle.write(content)
        except FileExistsError:
            suffix += 1
            continue
        return target


# --- command -----------------------------------------------------------------


def build_pipeline(chain: str) -> RunOne:
    """@07 CA13 the real pipeline is not wired yet: never calls a model."""
    raise PipelineUnavailable(chain)


def _error(message: str) -> int:
    print(message, file=sys.stderr)
    return 2


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    today: date | None = None,
    pipeline_factory: PipelineFactory | None = None,
    clock: Callable[[], float] | None = None,
) -> int:
    """@07 CA12 CA13 CA14 validate, run, write results; exit 0/1/2 (D8).

    Never forwards foreign exception text, which may carry paths (D9).
    """
    parser = argparse.ArgumentParser(prog="eval_harness")
    parser.add_argument("--chain", required=True)
    parser.add_argument("--spec", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2

    chain, spec = args.chain, args.spec
    if SPEC_RE.fullmatch(spec) is None:
        return _error(MSG_SPEC_INVALID)

    settings = load_settings(env)
    eval_dir = settings.repo_root / "server" / "eval"  # @19 CA3

    try:
        questions = load_questions(eval_dir / "questions.jsonl")
    except QuestionsError as exc:
        return _error(MSG_QUESTIONS_INVALID.format(detail=exc))
    except OSError:
        return _error(MSG_QUESTIONS_MISSING)
    if not questions:
        return _error(MSG_QUESTIONS_EMPTY)

    if not settings.chains_path.is_file():
        return _error(MSG_CHAINS_MISSING)
    try:
        chains = load_chains(settings.chains_path)
    except (ChainConfigError, OSError):
        return _error(MSG_CHAINS_INVALID)
    if chain not in chains:
        return _error(MSG_CHAIN_UNKNOWN.format(chain=chain))

    try:
        baseline = load_baseline(eval_dir / "baseline.json")
    except BaselineError as exc:
        return _error(MSG_BASELINE_INVALID.format(detail=exc))
    except OSError:
        return _error(MSG_BASELINE_MISSING)

    factory = pipeline_factory if pipeline_factory is not None else build_pipeline
    try:
        run_one = factory(chain)
    except PipelineUnavailable:
        return _error(MSG_PIPELINE_UNAVAILABLE)

    records = run_eval(
        questions, run_one, clock if clock is not None else time.monotonic
    )
    total = compute_metrics(records)
    subset_records = select_spec(records, spec)
    spec_subset = compute_metrics(subset_records)
    regressions = compare(total, baseline)

    try:
        path = write_results(
            eval_dir / "results",
            today if today is not None else date.today(),
            spec,
            chain,
            records,
            total,
            spec_subset,
            baseline is not None,
            regressions,
        )
    except OSError:
        return _error(MSG_WRITE_FAILED)

    relative = path.relative_to(settings.repo_root).as_posix()
    print(f"resultados: {relative}")
    if not subset_records:
        print(f"subconjunto @{spec} vacío")
    print(f"regresiones: {len(regressions)}")
    print(f"revisión pendiente: {relative} (persona o /eval-runner @{spec})")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
