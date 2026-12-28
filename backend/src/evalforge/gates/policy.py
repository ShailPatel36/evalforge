"""Decides whether a candidate may ship. Anything that cannot be measured counts as a failure."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from evalforge.analysis.compare import MIN_PAIRS, Comparison
from evalforge.analysis.metrics import RunSummary, RunView

Rate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
CheckStatus = Literal["pass", "fail", "unavailable"]


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    min_pass_rate: dict[str, Rate]
    max_regression_points: float | None = Field(default=None, ge=0, le=100)
    max_p95_ratio: float | None = Field(default=None, gt=0)
    max_avg_cost_usd: Decimal | None = Field(default=None, ge=0)
    max_eval_error_rate: Rate
    min_coverage: Rate
    critical_tag: str = "critical"
    forbid_tool_violations: bool = False


class Check(BaseModel):
    name: str
    status: CheckStatus
    actual: float | None
    limit: float | None
    reason: str


class GateDecision(BaseModel):
    passed: bool
    checks: list[Check]


def _limit(name: str, actual: float | None, limit: float, *, at_least: bool, missing: str) -> Check:
    if actual is None:
        return Check(name=name, status="unavailable", actual=None, limit=limit, reason=missing)
    # Rounding first, so that a value exactly on the limit passes despite binary fractions.
    a, b = round(actual, 9), round(limit, 9)
    ok = a >= b if at_least else a <= b
    word = "at least" if at_least else "at most"
    return Check(
        name=name, status="pass" if ok else "fail", actual=a, limit=limit, reason=f"{a:g}, needs {word} {b:g}"
    )


def critical_failures(view: RunView, policy: PolicyIn) -> list[str]:
    """Critical cases that were never run, not answered, not scored, or failed an evaluator that applies."""
    never_run = [case_id for case_id, tags in view.not_run.items() if policy.critical_tag in tags]
    return never_run + [
        c.case_id
        for c in view.cases
        if policy.critical_tag in c.tags
        and (
            c.status != "succeeded"
            or any(
                name not in c.results or c.results[name].status not in ("pass", "not_applicable")
                for name in view.evaluator_versions
            )
        )
    ]


def _evaluators_to_check(policy: PolicyIn, candidate: RunSummary, comparison: Comparison | None) -> list[str]:
    """The evaluators the policy names. If it names none, every one used in either run that applies."""
    if policy.min_pass_rate:
        return list(policy.min_pass_rate)
    names = set(candidate.evaluators) | {m.name for m in (comparison.metrics if comparison else [])}
    return sorted(
        n
        for n in names
        if n not in candidate.evaluators or candidate.evaluators[n].not_applicable < candidate.cases_total
    )


def _critical_check(policy: PolicyIn, candidate: RunSummary, failed: list[str]) -> Check:
    check = Check(name="critical_cases", status="pass", actual=len(failed), limit=0, reason="")
    if failed:
        check.status, check.reason = "fail", f"Did not pass: {', '.join(failed[:20])}"
    elif policy.critical_tag in candidate.by_tag:
        check.reason = "No critical case failed"
    else:
        check.reason = f"No case has the tag '{policy.critical_tag}'"
        if policy.critical_tag != PolicyIn.model_fields["critical_tag"].default:
            check.status, check.actual = "unavailable", None  # most likely a misspelled tag
    return check


def evaluate_policy(
    policy: PolicyIn,
    candidate: RunSummary,
    comparison: Comparison | None,
    critical_failures: list[str],
) -> GateDecision:
    done = candidate.run_status == "completed"
    checks = [
        Check(
            name="run_completed",
            status="pass" if done else "fail",
            actual=None,
            limit=None,
            reason=f"The candidate run is {candidate.run_status}",
        ),
        _limit(
            "dataset_coverage",
            candidate.succeeded / candidate.dataset_cases if candidate.succeeded else None,
            policy.min_coverage,
            at_least=True,
            missing="The app answered no cases",
        ),
    ]
    names = _evaluators_to_check(policy, candidate, comparison)
    for name in names:
        metric = candidate.evaluators.get(name)
        missing = f"{name} has no scored cases in this run"
        if name in policy.min_pass_rate:
            checks.append(
                _limit(
                    f"min_pass_rate:{name}",
                    metric.pass_rate if metric else None,
                    policy.min_pass_rate[name],
                    at_least=True,
                    missing=missing,
                )
            )
        checks += [
            _limit(
                f"min_coverage:{name}",
                metric.coverage if metric else None,
                policy.min_coverage,
                at_least=True,
                missing=missing,
            ),
            _limit(
                f"max_eval_error_rate:{name}",
                metric.error_rate if metric else None,
                policy.max_eval_error_rate,
                at_least=False,
                missing=missing,
            ),
        ]
    checks += _baseline_checks(policy, names, candidate, comparison)
    if policy.max_avg_cost_usd is not None:
        average = candidate.avg_app_cost_usd
        checks.append(
            _limit(
                "max_avg_cost_usd",
                None if average is None else float(average),
                float(policy.max_avg_cost_usd),
                at_least=False,
                missing="The app's cost is not known for every answered case",
            )
        )
    if policy.forbid_tool_violations:
        tools = candidate.evaluators.get("forbidden_tools")
        checks.append(
            _limit(
                "forbidden_tools",
                None if tools is None or tools.pass_rate is None else tools.failed,
                0,
                at_least=False,
                missing="The forbidden_tools evaluator scored no cases in this run",
            )
        )
    checks.append(_critical_check(policy, candidate, critical_failures))
    return GateDecision(passed=all(c.status == "pass" for c in checks), checks=checks)


def _too_few_pairs(pairs: int, scored: int, policy: PolicyIn) -> str | None:
    """A baseline that covers only some of the cases could hide a regression in the others."""
    if pairs < min(MIN_PAIRS, scored) or pairs < scored * policy.min_coverage - 1e-9:
        return f"Only {pairs} of the candidate's {scored} cases can be compared with the baseline"
    return None


def _baseline_checks(
    policy: PolicyIn, names: list[str], candidate: RunSummary, comparison: Comparison | None
) -> list[Check]:
    if policy.max_regression_points is None and policy.max_p95_ratio is None:
        return []
    checks = []
    if comparison is not None:
        checks.append(
            Check(
                name="baseline_completed",
                status="pass" if comparison.baseline_status == "completed" else "fail",
                actual=None,
                limit=None,
                reason=f"The baseline run is {comparison.baseline_status}",
            )
        )
    no_baseline = "No baseline run was given"
    if policy.max_regression_points is not None:
        deltas = {m.name: m for m in comparison.metrics} if comparison else {}
        if not names:
            checks.append(
                _limit(
                    "max_regression_points",
                    None,
                    -policy.max_regression_points,
                    at_least=True,
                    missing="No evaluator scored any case",
                )
            )
        for name in names:
            m = deltas.get(name)
            change = m.delta * 100 if m and m.delta is not None else None
            why = m.note if m else no_baseline if comparison is None else f"{name} was not compared"
            metric = candidate.evaluators.get(name)
            few = _too_few_pairs(m.pairs, metric.passed + metric.failed, policy) if m and metric else None
            if few and change is not None:
                change, why = None, few
            checks.append(
                _limit(
                    f"max_regression_points:{name}",
                    change,
                    -policy.max_regression_points,
                    at_least=True,
                    missing=why,
                )
            )
    if policy.max_p95_ratio is not None:
        ratio = comparison.p95_ratio if comparison else None
        why = "No latency to compare" if comparison else no_baseline
        few = _too_few_pairs(comparison.latency_pairs, candidate.succeeded, policy) if comparison else None
        if few and ratio is not None:
            ratio, why = None, few
        checks.append(
            _limit(
                "max_p95_ratio",
                ratio,
                policy.max_p95_ratio,
                at_least=False,
                missing=why,
            )
        )
    return checks
