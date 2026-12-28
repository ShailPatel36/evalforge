import uuid

import numpy as np
import pytest

from evalforge.analysis.compare import compare, resampled_means
from evalforge.errors import InvalidInput
from tests.unit.views import case, many, view


def test_no_shared_cases():
    c = compare(view(["a"]), view(["b"]))
    assert c.paired_cases == 0 and c.metrics[0].verdict == "unavailable"
    assert {e.case_id for e in c.excluded} == {"a", "b"}


def test_identical_runs_are_inconclusive():
    v = view(many("ppppppppppffffffffff"))
    (m,) = compare(v, v).metrics
    assert (m.delta, m.ci_low, m.ci_high, m.ties, m.verdict) == (0, 0, 0, 20, "inconclusive")


def test_large_drop_is_regressed():
    (m,) = compare(view(many("p" * 40 + "f" * 10)), view(many("p" * 10 + "f" * 40))).metrics
    assert m.verdict == "regressed" and m.ci_high < 0
    assert (round(m.delta, 6), m.losses, m.wins) == (-0.6, 30, 0)


def test_large_gain_is_improved():
    (m,) = compare(view(many("p" * 10 + "f" * 40)), view(many("p" * 40 + "f" * 10))).metrics
    assert m.verdict == "improved"


def test_small_change_is_inconclusive():
    (m,) = compare(view(many("p" * 40 + "f" * 10)), view(many("p" * 39 + "f" * 11))).metrics
    assert m.delta < 0 and m.verdict == "inconclusive"


def test_very_few_pairs_never_give_a_verdict():
    (m,) = compare(view(many("fff")), view(many("ppp"))).metrics
    assert m.verdict == "inconclusive" and "3" in m.note


def test_interval_is_repeatable():
    a, b = view(many("ppfpfppfpp" * 3)), view(many("pffpfpffpp" * 3))
    assert compare(a, b).metrics == compare(a, b).metrics


def test_only_cases_scored_in_both_are_compared():
    (m,) = compare(view(many("ppp")), view(many("pep"))).metrics
    assert m.pairs == 2


def test_critical_regressions_rank_first():
    base = view([case("a"), case("b", tags=["critical"]), case("c")])
    cand = view(
        [
            case("a", "fail", score=0.0),
            case("b", "fail", score=0.6, tags=["critical"]),
            case("c", "fail", score=0.3),
        ]
    )
    c = compare(base, cand)
    assert [r.case_id for r in c.regressions] == ["b", "a", "c"]
    assert all(r.baseline_trace_id and r.candidate_trace_id and r.rationale for r in c.regressions)


def test_app_failure_on_a_case_the_baseline_answered_is_a_regression():
    c = compare(view(["a", "b"]), view(["a", case("b", status="app_failed")]))
    assert [(r.case_id, r.evaluator) for r in c.regressions] == [("b", "app")]
    assert [(e.case_id, e.reason) for e in c.excluded] == [("b", "app_failed in candidate")]


def test_different_dataset_versions_are_rejected():
    with pytest.raises(InvalidInput):
        compare(view(["a"]), view(["a"], dataset=uuid.uuid4()))


def test_scores_from_different_evaluator_versions_are_not_compared():
    (m,) = compare(view(many("p" * 20)), view(many("f" * 20), versions={"judge_correctness": "v2"})).metrics
    assert m.verdict == "unavailable" and "version" in m.note


def test_latency_ratio_uses_paired_cases():
    base = view([case("a", latency=100), case("b", latency=9000)])
    cand = view([case("a", latency=110), case("b", status="app_failed")])
    assert compare(base, cand).p95_ratio == pytest.approx(1.1)


def test_comparison_is_simulated_if_either_run_is():
    real, mock = view(many("pp")), view(many("pp"))
    for c in mock.cases:
        c.simulated = True
    assert not compare(real, real).simulated
    assert compare(mock, real).simulated and compare(real, mock).simulated


@pytest.mark.parametrize("n", [1, 7, 100, 101, 1501])
def test_resampling_in_blocks_equals_resampling_one_round_at_a_time(n):
    diff = np.random.default_rng(1).integers(-1, 2, n).astype(float)
    rng = np.random.default_rng(42)
    expected = [diff[rng.integers(0, n, n)].mean() for _ in range(500)]
    assert resampled_means(diff, 500, 42) == pytest.approx(expected, abs=1e-12)
