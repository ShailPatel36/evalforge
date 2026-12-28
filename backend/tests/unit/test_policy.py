from decimal import Decimal

import pytest

from evalforge.analysis.compare import compare
from evalforge.analysis.metrics import summarize
from evalforge.gates.policy import PolicyIn, critical_failures, evaluate_policy
from tests.unit.views import EVALUATOR, case, many, view

POLICY = PolicyIn(name="p", min_pass_rate={EVALUATOR: 0.85}, max_eval_error_rate=0.02, min_coverage=0.95)


def decide(policy, candidate, baseline=None):
    comparison = compare(baseline, candidate) if baseline else None
    return evaluate_policy(policy, summarize(candidate), comparison, critical_failures(candidate, policy))


def policy(**update):
    return PolicyIn.model_validate(POLICY.model_dump() | update)


def check(decision, name):
    return next(c for c in decision.checks if c.name == name)


def test_exact_limits_pass():
    # 100 cases: 95 scored (81 pass is 0.8526), 2 evaluation errors, 3 app failures
    cases = [*many("p" * 81 + "f" * 14 + "ee"), *(case(f"x{i}", status="app_failed") for i in range(3))]
    assert decide(POLICY, view(cases)).passed
    assert decide(policy(min_pass_rate={EVALUATOR: 0.85}), view(many("p" * 17 + "f" * 3))).passed


def test_regression_and_latency_limits_are_inclusive():
    base = view(many("p" * 90 + "f" * 10, latency=100.0))
    cand = view(many("p" * 87 + "f" * 13, latency=120.0))
    p = policy(max_regression_points=3, max_p95_ratio=1.2)
    assert decide(p, cand, base).passed
    assert not decide(p, view(many("p" * 86 + "f" * 14, latency=120.0)), base).passed
    assert not decide(p, view(many("p" * 87 + "f" * 13, latency=121.0)), base).passed


def test_low_pass_rate_fails():
    d = decide(POLICY, view(many("p" * 8 + "f" * 2)))
    c = check(d, f"min_pass_rate:{EVALUATOR}")
    assert not d.passed and (c.status, c.actual, c.limit) == ("fail", 0.8, 0.85)


def test_missing_required_metric_fails_with_reason():
    d = decide(policy(min_pass_rate={EVALUATOR: 0.5, "judge_groundedness": 0.9}), view(many("p" * 20)))
    assert not d.passed
    assert "judge_groundedness" in check(d, "min_pass_rate:judge_groundedness").reason
    assert check(d, "min_pass_rate:judge_groundedness").status == "unavailable"


def test_too_many_evaluation_errors_fail():
    d = decide(policy(min_coverage=0.5), view(many("p" * 9 + "e")))
    assert check(d, f"max_eval_error_rate:{EVALUATOR}").status == "fail"


@pytest.mark.parametrize("status", ["failed", "cancelled", "running", "queued"])
def test_unfinished_run_fails(status):
    d = decide(POLICY, view(many("p" * 20), status=status))
    assert not d.passed and check(d, "run_completed").status == "fail"


def test_unfinished_baseline_fails():
    d = decide(policy(max_regression_points=3), view(many("p" * 20)), view(many("p" * 20), status="failed"))
    assert not d.passed


def test_run_of_a_few_cases_cannot_pass_for_the_whole_dataset():
    d = decide(POLICY, view(many("p" * 10), dataset_cases=100))
    assert check(d, "dataset_coverage").status == "fail"


def test_no_paired_cases_fails():
    d = decide(policy(max_regression_points=3), view(["a"]), view(["b"]))
    assert not d.passed
    assert check(d, f"max_regression_points:{EVALUATOR}").status == "unavailable"


@pytest.mark.parametrize("limit", [{"max_regression_points": 3}, {"max_p95_ratio": 1.2}])
def test_no_baseline_fails_baseline_checks(limit):
    d = decide(policy(**limit), view(many("p" * 20)))
    assert not d.passed and any(c.status == "unavailable" for c in d.checks)


@pytest.mark.parametrize(
    "bad",
    [
        case("k", "fail", tags=["critical"]),
        case("k", "error", tags=["critical"]),
        case("k", status="app_failed", tags=["critical"]),
    ],
)
def test_critical_case_that_did_not_pass_fails_the_gate(bad):
    d = decide(policy(min_coverage=0, max_eval_error_rate=1), view([*many("p" * 60), bad]))
    assert not d.passed and "k" in check(d, "critical_cases").reason


def test_unknown_cost_fails_a_cost_limit():
    p = policy(max_avg_cost_usd=Decimal("0.01"))
    assert decide(p, view(many("p" * 20))).passed
    d = decide(p, view([*many("p" * 20), case("x", cost=None)]))
    assert check(d, "max_avg_cost_usd").status == "unavailable" and not d.passed


def test_forbidden_tool_use_fails():
    p = PolicyIn(
        name="p", min_pass_rate={}, max_eval_error_rate=1, min_coverage=0, forbid_tool_violations=True
    )
    names = ("forbidden_tools",)
    assert decide(p, view(many("ppn", name="forbidden_tools"), names=names)).passed
    assert not decide(p, view(many("pf", name="forbidden_tools"), names=names)).passed
    assert check(decide(p, view(many("pp"))), "forbidden_tools").status == "unavailable"


@pytest.mark.parametrize(
    "bad", [{"min_coverage": 1.5}, {"min_pass_rate": {"x": 85}}, {"max_p95_ratio": -1}, {"typo": 1}]
)
def test_policy_values_are_checked(bad):
    with pytest.raises(ValueError):
        policy(**bad)


def test_demo_policy_has_the_prd_limits():
    import json
    from pathlib import Path

    path = Path(__file__).parents[3] / "demo" / "policies" / "support.json"
    p = PolicyIn.model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert p.min_pass_rate["judge_correctness"] == 0.85 and p.min_pass_rate["judge_groundedness"] == 0.90
    assert (p.max_regression_points, p.max_p95_ratio) == (3, 1.2)
    assert (p.max_eval_error_rate, p.min_coverage, p.forbid_tool_violations) == (0.02, 0.95, True)
