import uuid
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Header, Response
from redis import RedisError
from sqlalchemy import any_, func, literal, select
from sqlalchemy.orm import Session

from evalforge.analysis.compare import Comparison, compare
from evalforge.analysis.diagnosis import CauseKind, causes_of, diagnose
from evalforge.analysis.listing import RunListItem, list_items
from evalforge.analysis.metrics import load_run_view, summarize
from evalforge.api.deps import Db, Queue, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, newest_first, paginate
from evalforge.api.schemas import (
    GateIn,
    GateOut,
    OverrideOut,
    ResultOut,
    RunCaseDetail,
    RunCasePage,
    RunCaseRow,
    RunDetail,
    RunIn,
    RunOut,
)
from evalforge.datasets.service import to_case_in
from evalforge.errors import InvalidInput
from evalforge.gates.policy import Check, GateDecision
from evalforge.gates.service import run_gate
from evalforge.models import (
    Case,
    EvaluationResult,
    EvaluatorVersion,
    ExperimentConfig,
    GateResult,
    Run,
    RunCase,
)
from evalforge.projects import get_owned
from evalforge.reports import ReportFormat, render_report
from evalforge.reviews.judges import check_judges
from evalforge.reviews.service import load_overrides
from evalforge.runs.service import create_run, request_cancel, run_progress

log = structlog.get_logger()
router = APIRouter(tags=["runs"])
_MEDIA = {
    "json": ("application/json", "json"),
    "csv": ("text/csv", "csv"),
    "markdown": ("text/markdown", "md"),
}


@router.post("/runs", status_code=202)
def start(
    body: RunIn,
    db: Db,
    queue: Queue,
    project_id: Writer,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=200)],
) -> RunOut:
    run = create_run(db, project_id, body.dataset_version_id, body.config_id, body.limits, idempotency_key)
    db.commit()  # a worker must be able to see the run before it hears about it
    if run.status == "queued":
        try:
            queue.push(run.id)
        except RedisError:
            log.warning("queue_unavailable", run_id=str(run.id), note="a worker will find the run later")
    return RunOut.model_validate(run)


@router.get("/runs")
def list_all(
    db: Db,
    project_id: Reader,
    status: Literal["queued", "running", "completed", "failed", "cancelled"] | None = None,
    dataset_version_id: uuid.UUID | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
) -> Page[RunListItem]:
    """Newest first."""
    query = select(Run).where(Run.project_id == project_id)
    if status:
        query = query.where(Run.status == status)
    if dataset_version_id:
        query = query.where(Run.dataset_version_id == dataset_version_id)
    rows, after = paginate(db, query, newest_first(Run), limit, cursor, descending=True)
    return Page(items=list_items(db, rows), next_cursor=after)


@router.get("/runs/{run_id}")
def detail(run_id: uuid.UUID, db: Db, project_id: Reader, tag: str | None = None) -> RunDetail:
    """With a tag, `summary` covers only the cases with that tag."""
    # The status is read first. If the run ends meanwhile, the reply says it is still going and the page asks
    # again. Read last, a final status could come with older totals, and those would stay on screen.
    run = RunOut.model_validate(get_owned(db, Run, run_id, project_id))
    view = load_run_view(db, run_id, project_id)
    return RunDetail(
        **run.model_dump(),
        progress=run_progress(db, run_id),
        summary=summarize(view, tag),
        provenance=view.provenance,
    )


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: uuid.UUID, db: Db, project_id: Writer) -> RunOut:
    get_owned(db, Run, run_id, project_id)
    return RunOut.model_validate(request_cancel(db, run_id))


def _cases_with(db: Session, run_id: uuid.UUID, cause: CauseKind) -> list[uuid.UUID]:
    """The rule for causes lives in one place, in Python, so the filter reads the run's results."""
    rows = db.execute(select(RunCase.id, RunCase.status).where(RunCase.run_id == run_id)).all()
    results: dict[uuid.UUID, dict[str, str]] = {}
    for r in db.execute(
        select(EvaluationResult.run_case_id, EvaluationResult.name, EvaluationResult.status).where(
            EvaluationResult.run_id == run_id
        )
    ):
        results.setdefault(r.run_case_id, {})[r.name] = r.status
    return [i for i, status in rows if cause in {k for k, _ in causes_of(status, results.get(i, {}))}]


@router.get("/runs/{run_id}/cases")
def cases(
    run_id: uuid.UUID,
    db: Db,
    project_id: Reader,
    status: Literal["pending", "running", "succeeded", "app_failed", "skipped"] | None = None,
    tag: str | None = None,
    evaluator: str | None = None,
    result: Literal["pass", "fail", "error", "not_applicable", "missing"] | None = None,
    cause: CauseKind | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
) -> RunCasePage:
    run = get_owned(db, Run, run_id, project_id)
    if (evaluator is None) != (result is None):
        raise InvalidInput("Send 'evaluator' and 'result' together")
    query = select(RunCase).join(Case, Case.id == RunCase.case_pk).where(RunCase.run_id == run_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    if status:
        query = query.where(RunCase.status == status)
    if tag:
        query = query.where(literal(tag) == any_(Case.tags))
    if evaluator is not None:
        used = [e["name"] for e in db.get_one(ExperimentConfig, run.config_id).body["evaluators"]]
        if evaluator not in used:
            raise InvalidInput(f"This run has no evaluator '{evaluator}'. It has: {', '.join(used)}")
        found = select(EvaluationResult.id).where(
            EvaluationResult.run_case_id == RunCase.id, EvaluationResult.name == evaluator
        )
        if result == "missing":
            query = query.where(~found.exists())
        else:
            query = query.where(found.where(EvaluationResult.status == result).exists())
    if cause:
        query = query.where(RunCase.id.in_(_cases_with(db, run_id, cause)))
    matched = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows, after = paginate(db, query, [(RunCase.case_id, str)], limit, cursor)
    ids = [r.id for r in rows]
    tags = {
        c.id: c.tags
        for c in db.execute(select(Case.id, Case.tags).where(Case.id.in_([r.case_pk for r in rows])))
    }
    results: dict[uuid.UUID, dict[str, str]] = {}
    for r in db.execute(
        select(EvaluationResult.run_case_id, EvaluationResult.name, EvaluationResult.status).where(
            EvaluationResult.run_case_id.in_(ids)
        )
    ):
        results.setdefault(r.run_case_id, {})[r.name] = r.status
    return RunCasePage(
        items=[
            RunCaseRow(
                run_case_id=r.id,
                case_id=r.case_id,
                status=r.status,
                tags=tags[r.case_pk],
                latency_ms=r.latency_ms,
                error_kind=r.error_kind,
                trace_id=r.trace_pk,
                simulated=r.simulated,
                results=results.get(r.id, {}),
                causes=[kind for kind, _ in causes_of(r.status, results.get(r.id, {}))],
            )
            for r in rows
        ],
        next_cursor=after,
        matched=matched,
        total=total,
    )


@router.get("/run-cases/{run_case_id}")
def case_detail(run_case_id: uuid.UUID, db: Db, project_id: Reader) -> RunCaseDetail:
    row = get_owned(db, RunCase, run_case_id, project_id)
    results = db.execute(
        select(EvaluationResult, EvaluatorVersion.version)
        .join(EvaluatorVersion, EvaluatorVersion.id == EvaluationResult.evaluator_version_id)
        .where(EvaluationResult.run_case_id == run_case_id)
        .order_by(EvaluationResult.name)
    ).all()
    overrides = load_overrides(db, [r.id for r, _ in results])
    return RunCaseDetail(
        run_case_id=row.id,
        run_id=row.run_id,
        status=row.status,
        case=to_case_in(db.get_one(Case, row.case_pk)),
        output=row.output,
        response=row.response,
        latency_ms=row.latency_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        app_cost_usd=row.app_cost_usd,
        error_kind=row.error_kind,
        error_message=row.error_message,
        trace_id=row.trace_pk,
        simulated=row.simulated,
        results=[
            ResultOut(
                id=r.id,
                name=r.name,
                status=r.status,
                score=r.score,
                rationale=r.rationale,
                evidence=r.evidence,
                judge_cost_usd=r.judge_cost_usd,
                judge_latency_ms=r.judge_latency_ms,
                simulated=r.simulated,
                evaluator_version=version,
                overrides=[OverrideOut.model_validate(o) for o in overrides[r.id]],
            )
            for r, version in results
        ],
        causes=diagnose(row.status, {r.name: r for r, _ in results}, row.error_message),
    )


@router.get("/comparisons")
def comparison(baseline: uuid.UUID, candidate: uuid.UUID, db: Db, project_id: Reader) -> Comparison:
    return compare(load_run_view(db, baseline, project_id), load_run_view(db, candidate, project_id))


@router.post("/runs/{run_id}/gate", status_code=201)
def gate(run_id: uuid.UUID, body: GateIn, db: Db, project_id: Writer) -> GateOut:
    get_owned(db, Run, run_id, project_id)
    result = run_gate(db, run_id, body.baseline_run_id, body.policy_id)
    db.refresh(result)
    return GateOut.model_validate(result)


@router.get("/runs/{run_id}/gate-results")
def gate_history(
    run_id: uuid.UUID, db: Db, project_id: Reader, limit: Limit = 50, cursor: Cursor = None
) -> Page[GateOut]:
    """Every decision made about this run, newest first."""
    get_owned(db, Run, run_id, project_id)
    query = select(GateResult).where(GateResult.candidate_run_id == run_id)
    rows, after = paginate(db, query, newest_first(GateResult), limit, cursor, descending=True)
    return Page(items=[GateOut.model_validate(r) for r in rows], next_cursor=after)


@router.get("/gate-results/{gate_result_id}")
def gate_result(gate_result_id: uuid.UUID, db: Db, project_id: Reader) -> GateOut:
    return GateOut.model_validate(get_owned(db, GateResult, gate_result_id, project_id))


@router.get("/runs/{run_id}/export")
def export(
    run_id: uuid.UUID,
    db: Db,
    project_id: Reader,
    format: ReportFormat = "json",
    baseline: uuid.UUID | None = None,
    gate_result_id: uuid.UUID | None = None,
) -> Response:
    """The run as a report. With a gate result, it includes that decision and its baseline."""
    view = load_run_view(db, run_id, project_id)
    decision = None
    if gate_result_id:
        stored = get_owned(db, GateResult, gate_result_id, project_id)
        if stored.candidate_run_id != run_id:
            raise InvalidInput("That gate result belongs to a different run")
        baseline = stored.baseline_run_id
        checks = [Check.model_validate(c) for c in stored.checks]
        decision = GateDecision(passed=stored.passed, checks=checks)
    comparison = compare(load_run_view(db, baseline, project_id), view) if baseline else None
    checks_of_judges = check_judges(db, project_id, view.evaluator_versions) if format != "csv" else {}
    media, extension = _MEDIA[format]
    return Response(
        render_report(view, summarize(view), comparison, decision, format, checks_of_judges),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="run-{run_id}.{extension}"'},
    )
