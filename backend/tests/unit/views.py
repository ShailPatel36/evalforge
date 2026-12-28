"""Builders for run views, so metric tests need no database."""

import uuid

from evalforge.analysis.metrics import CaseView, ResultView, RunView

EVALUATOR = "judge_correctness"
DATASET = uuid.UUID(int=1)


def case(
    case_id,
    result="pass",
    *,
    tags=(),
    status="succeeded",
    score=None,
    latency=100.0,
    cost="0.001",
    name=EVALUATOR,
):
    results = {}
    if result is not None and status == "succeeded":
        default = {"pass": 1.0, "fail": 0.0}.get(result)
        results[name] = ResultView(status=result, score=default if score is None else score, rationale=result)
    ok = status == "succeeded"
    return CaseView(
        run_case_id=uuid.uuid4(),
        case_id=case_id,
        tags=list(tags),
        status=status,
        latency_ms=latency if ok else None,
        input_tokens=10 if ok else None,
        output_tokens=5 if ok else None,
        app_cost_usd=cost if ok else None,
        trace_id=uuid.uuid4(),
        results=results,
    )


def view(
    cases,
    *,
    names=(EVALUATOR,),
    status="completed",
    dataset=DATASET,
    dataset_cases=None,
    versions=None,
    not_run=None,
):
    cases = [case(c) if isinstance(c, str) else c for c in cases]
    return RunView(
        run_id=uuid.uuid4(),
        status=status,
        dataset_version_id=dataset,
        dataset_cases=len(cases) if dataset_cases is None else dataset_cases,
        evaluator_versions=versions or {n: "v1" for n in names},
        cases=cases,
        not_run=not_run or {},
        provenance={"config": "cfg v1"},
    )


def many(outcomes, **kw):
    """many("ppf") makes cases c000, c001, c002 that pass, pass and fail."""
    words = {"p": "pass", "f": "fail", "e": "error", "n": "not_applicable"}
    return [case(f"c{i:03}", words[o], **kw) for i, o in enumerate(outcomes)]
