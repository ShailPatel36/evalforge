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

from evalforge.models import (
    Case,
    Dataset,
    DatasetVersion,
    EvaluationResult,
    EvaluatorVersion,
    ExperimentConfig,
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
    coverage = (passed + failed) / applicable. error_rate = errors / applicable."""

    passed: int
    failed: int
    errors: int
    missing: int  # no result at all: the app failed, or the case was never run
    not_applicable: int
    pass_rate: float | None
    coverage: float | None
    error_rate: float | None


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
    input_tokens: int
    output_tokens: int
    app_cost_usd: Decimal | None  # None: at least one answered case has no known cost
    avg_app_cost_usd: Decimal | None
    judge_cost_usd: Decimal
    by_tag: dict[str, TagSlice]
    simulated: bool


def percentile(values: Sequence[float], q: float) -> float | None:
    return float(np.percentile(values, q)) if values else None


def _metric(cases: Sequence[CaseView], name: str) -> EvaluatorMetric:
    counts = Counter(c.results[name].status if name in c.results else "missing" for c in cases)
    scored = counts["pass"] + counts["fail"]
    applicable = len(cases) - counts["not_applicable"]
    return EvaluatorMetric(
        passed=counts["pass"],
        failed=counts["fail"],
        errors=counts["error"],
        missing=counts["missing"],
        not_applicable=counts["not_applicable"],
        pass_rate=counts["pass"] / scored if scored else None,
        coverage=scored / applicable if applicable else None,
        error_rate=counts["error"] / applicable if applicable else None,
    )


def _metrics(cases: Sequence[CaseView], names: Sequence[str]) -> dict[str, EvaluatorMetric]:
    return {n: _metric(cases, n) for n in names}


def summarize(view: RunView, tag: str | None = None) -> RunSummary:
    cases = [c for c in view.cases if tag is None or tag in c.tags]
    names = sorted(view.evaluator_versions)
    answered = [c for c in cases if c.status == "succeeded"]
    statuses = Counter(c.status for c in cases)
    costs = [c.app_cost_usd for c in answered if c.app_cost_usd is not None]
    total = sum(costs, Decimal(0)) if answered and len(costs) == len(answered) else None
    latencies = [c.latency_ms for c in answered if c.latency_ms is not None]
    results = [r for c in cases for r in c.results.values()]
    tags = sorted({t for c in cases for t in c.tags})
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
        input_tokens=sum(c.input_tokens or 0 for c in answered),
        output_tokens=sum(c.output_tokens or 0 for c in answered),
        app_cost_usd=total,
        avg_app_cost_usd=total / len(answered) if total is not None else None,
        judge_cost_usd=sum((r.judge_cost_usd for r in results if r.judge_cost_usd), Decimal(0)),
        by_tag={t: TagSlice(cases_total=len(s), evaluators=_metrics(s, names)) for t, s in slices.items()},
        simulated=is_simulated(view),
    )


def is_simulated(view: RunView) -> bool:
    return any(c.simulated or any(r.simulated for r in c.results.values()) for c in view.cases)


def load_run_view(db: Session, run_id: uuid.UUID, project_id: uuid.UUID | None = None) -> RunView:
    run = get_owned(db, Run, run_id, project_id)
    version = db.get_one(DatasetVersion, run.dataset_version_id)
    config = db.get_one(ExperimentConfig, run.config_id)
    results: dict[uuid.UUID, dict[str, ResultView]] = {}
    for r in db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id)):
        results.setdefault(r.run_case_id, {})[r.name] = ResultView(
            status=r.status,
            score=r.score,
            rationale=r.rationale,
            evidence=r.evidence,
            judge_cost_usd=r.judge_cost_usd,
            simulated=r.simulated,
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
