"""Turns stored results into numbers. Missing data is reported as missing, never as zero."""

import uuid
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import numpy as np
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from evalforge.analysis.diagnosis import CAUSE_KINDS, CauseKind, causes_of
from evalforge.models import (
    Case,
    Dataset,
    DatasetVersion,
    EvaluationResult,
    EvaluatorVersion,
    ExperimentConfig,
    ResultOverride,
    Run,
    RunCase,
)
from evalforge.projects import get_owned


class ResultView(BaseModel):
    status: str
    score: float | None
    rationale: str = ""
    evidence: list[dict[str, Any]] = []
    judge_cost_usd: Decimal | None = None
    simulated: bool = False
    override: str | None = None  # what a person says it should be. Only shown, never used by a gate


class CaseView(BaseModel):
    run_case_id: uuid.UUID
    case_id: str
    tags: list[str]
    status: str
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    app_cost_usd: Decimal | None
    trace_id: uuid.UUID | None
    output: str | None = None
    error_kind: str | None = None
    simulated: bool = False
    results: dict[str, ResultView] = {}


class RunView(BaseModel):
    run_id: uuid.UUID
    status: str
    dataset_version_id: uuid.UUID
    dataset_cases: int
    evaluator_versions: dict[str, str]
    cases: list[CaseView]
    not_run: dict[str, list[str]] = {}  # dataset cases this run left out, with their tags
    provenance: dict[str, Any]


class EvaluatorMetric(BaseModel):
    """applicable = cases - not_applicable. pass_rate = passed / (passed + failed).
    coverage = (passed + failed) / applicable. error_rate = errors / applicable.
    mean_score covers passed and failed cases."""

    passed: int
    failed: int
    errors: int
    missing: int  # no result at all: the app failed, or the case was never run
    not_applicable: int
    pass_rate: float | None
    mean_score: float | None
    coverage: float | None
    error_rate: float | None
    overridden: int  # results a person sees differently
    pass_rate_with_overrides: float | None  # None: nothing is overridden


class TagSlice(BaseModel):
    cases_total: int
    evaluators: dict[str, EvaluatorMetric]


class RunSummary(BaseModel):
    run_status: str
    dataset_cases: int
    cases_total: int
    succeeded: int
    app_failed: int
    skipped: int
    evaluators: dict[str, EvaluatorMetric]
    p50_ms: float | None
    p95_ms: float | None
    # None for tokens and costs: at least one answered case has no known value, or nothing was answered
    input_tokens: int | None
    output_tokens: int | None
    app_cost_usd: Decimal | None
    avg_app_cost_usd: Decimal | None
    judge_cost_usd: Decimal | None  # None: at least one judgment has no known cost. 0: no judge was asked
    by_tag: dict[str, TagSlice]
    failed_cases: int  # the app failed, or at least one check did
    causes: dict[CauseKind, int]  # cases per cause. One case can have several, so these can add up to more
    simulated: bool


def _total[N: (int, Decimal)](values: Sequence[N | None], zero: N) -> N | None:
    known = [v for v in values if v is not None]
    return sum(known, zero) if len(known) == len(values) else None


def percentile(values: Sequence[float], q: float) -> float | None:
    return float(np.percentile(values, q)) if values else None


def _metric(cases: Sequence[CaseView], name: str) -> EvaluatorMetric:
    counts = Counter(c.results[name].status if name in c.results else "missing" for c in cases)
    scored = counts["pass"] + counts["fail"]
    applicable = len(cases) - counts["not_applicable"]
    results = [c.results[name] for c in cases if name in c.results]
    scores = [r.score for r in results if r.status in ("pass", "fail") and r.score is not None]
    overridden = sum(r.override not in (None, r.status) for r in results)
    seen = Counter(r.override or r.status for r in results)
    return EvaluatorMetric(
        passed=counts["pass"],
        failed=counts["fail"],
        errors=counts["error"],
        missing=counts["missing"],
        not_applicable=counts["not_applicable"],
        pass_rate=counts["pass"] / scored if scored else None,
        mean_score=sum(scores) / len(scores) if scores else None,
        coverage=scored / applicable if applicable else None,
        error_rate=counts["error"] / applicable if applicable else None,
        overridden=overridden,
        pass_rate_with_overrides=seen["pass"] / (seen["pass"] + seen["fail"]) if overridden else None,
    )


def case_causes(case: CaseView) -> list[tuple[CauseKind, str | None]]:
    return causes_of(case.status, {name: r.status for name, r in case.results.items()})


def _metrics(cases: Sequence[CaseView], names: Sequence[str]) -> dict[str, EvaluatorMetric]:
    return {n: _metric(cases, n) for n in names}


def summarize(view: RunView, tag: str | None = None) -> RunSummary:
    cases = [c for c in view.cases if tag is None or tag in c.tags]
    names = sorted(view.evaluator_versions)
    answered = [c for c in cases if c.status == "succeeded"]
    statuses = Counter(c.status for c in cases)
    total = _total([c.app_cost_usd for c in answered], Decimal(0)) if answered else None
    latencies = [c.latency_ms for c in answered if c.latency_ms is not None]
    judged = [
        r.judge_cost_usd
        for c in cases
        for name, r in c.results.items()
        if name.startswith("judge_") and r.status != "not_applicable"
    ]
    tags = sorted({t for c in cases for t in c.tags})
    causes = [{kind for kind, _ in case_causes(c)} for c in cases]
    counts = Counter(kind for found in causes for kind in found)
    slices = {t: [c for c in cases if t in c.tags] for t in tags}
    return RunSummary(
        run_status=view.status,
        dataset_cases=view.dataset_cases,
        cases_total=len(cases),
        succeeded=statuses["succeeded"],
        app_failed=statuses["app_failed"],
        skipped=statuses["skipped"],
        evaluators=_metrics(cases, names),
        p50_ms=percentile(latencies, 50),
        p95_ms=percentile(latencies, 95),
        input_tokens=_total([c.input_tokens for c in answered], 0) if answered else None,
        output_tokens=_total([c.output_tokens for c in answered], 0) if answered else None,
        app_cost_usd=total,
        avg_app_cost_usd=total / len(answered) if total is not None else None,
        judge_cost_usd=_total(judged, Decimal(0)),
        by_tag={t: TagSlice(cases_total=len(s), evaluators=_metrics(s, names)) for t, s in slices.items()},
        failed_cases=sum(bool(found) for found in causes),
        causes={kind: counts[kind] for kind in CAUSE_KINDS if counts[kind]},
        simulated=is_simulated(view),
    )


def is_simulated(view: RunView) -> bool:
    return any(c.simulated or any(r.simulated for r in c.results.values()) for c in view.cases)


def load_run_view(db: Session, run_id: uuid.UUID, project_id: uuid.UUID | None = None) -> RunView:
    run = get_owned(db, Run, run_id, project_id)
    version = db.get_one(DatasetVersion, run.dataset_version_id)
    config = db.get_one(ExperimentConfig, run.config_id)
    overrides = {
        result_id: status
        for result_id, status in db.execute(
            select(ResultOverride.evaluation_result_id, ResultOverride.status)
            .join(EvaluationResult, EvaluationResult.id == ResultOverride.evaluation_result_id)
            .where(EvaluationResult.run_id == run_id)
            .order_by(ResultOverride.created_at, ResultOverride.id)  # the newest comes last and stays
        )
    }
    results: dict[uuid.UUID, dict[str, ResultView]] = {}
    for r in db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id)):
        results.setdefault(r.run_case_id, {})[r.name] = ResultView(
            status=r.status,
            score=r.score,
            rationale=r.rationale,
            evidence=r.evidence,
            judge_cost_usd=r.judge_cost_usd,
            simulated=r.simulated,
            override=overrides.get(r.id),
        )
    used = db.execute(
        select(EvaluatorVersion.name, EvaluatorVersion.version)
        .where(
            EvaluatorVersion.id.in_(
                select(EvaluationResult.evaluator_version_id).where(EvaluationResult.run_id == run_id)
            )
        )
        .order_by(EvaluatorVersion.name)
    )
    # Evaluators that never produced a result still appear, so they show up as missing.
    versions = {e["name"]: "" for e in config.body["evaluators"]} | {name: v for name, v in used}
    rows = db.execute(
        select(RunCase, Case.tags)
        .join(Case, Case.id == RunCase.case_pk)
        .where(RunCase.run_id == run_id)
        .order_by(RunCase.case_id)
    )
    left_out = db.execute(
        select(Case.case_id, Case.tags).where(
            Case.version_id == version.id,
            Case.id.not_in(select(RunCase.case_pk).where(RunCase.run_id == run_id)),
        )
    )
    return RunView(
        run_id=run.id,
        status=run.status,
        dataset_version_id=version.id,
        dataset_cases=version.case_count,
        evaluator_versions=versions,
        cases=[
            CaseView(
                run_case_id=c.id,
                case_id=c.case_id,
                tags=tags,
                status=c.status,
                latency_ms=c.latency_ms,
                input_tokens=c.input_tokens,
                output_tokens=c.output_tokens,
                app_cost_usd=c.app_cost_usd,
                trace_id=c.trace_pk,
                output=c.output,
                error_kind=c.error_kind,
                simulated=c.simulated,
                results=results.get(c.id, {}),
            )
            for c, tags in rows
        ],
        not_run={case_id: tags for case_id, tags in left_out},
        provenance={
            "dataset": {
                "name": db.get_one(Dataset, version.dataset_id).name,
                "version": version.number,
                "split": version.split,
                "content_hash": version.content_hash,
            },
            "config": {
                "name": config.name,
                "version": config.version,
                "content_hash": config.content_hash,
                "model": config.body["model"],
                "prompt_version": config.body["prompt_version"],
            },
            "evaluators": versions,
            "pricing_version": run.pricing_version,
            "stop_reason": run.stop_reason,
        },
    )
