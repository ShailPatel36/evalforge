from decimal import Decimal

from evalforge.analysis.metrics import summarize
from tests.unit.views import EVALUATOR, case, many, view


def test_counts_and_denominators():
    s = summarize(view([*many("ppppppffe"), case("x", status="app_failed")]))
    m = s.evaluators[EVALUATOR]
    assert (m.pass_rate, m.coverage, m.error_rate) == (0.75, 0.8, 0.1)
    assert (m.errors, m.missing) == (1, 1)
    assert (s.cases_total, s.succeeded, s.app_failed) == (10, 9, 1)


def test_nothing_scored_is_unavailable():
    m = summarize(view(many("ee"))).evaluators[EVALUATOR]
    assert m.pass_rate is None and m.coverage == 0 and m.error_rate == 1


def test_not_applicable_leaves_the_denominator():
    m = summarize(view(many("pfnn"))).evaluators[EVALUATOR]
    assert (m.pass_rate, m.coverage, m.not_applicable) == (0.5, 1.0, 2)


def test_only_not_applicable_is_unavailable():
    m = summarize(view(many("nn"))).evaluators[EVALUATOR]
    assert (m.pass_rate, m.coverage, m.error_rate) == (None, None, None)


def test_tag_slice_reports_its_own_total():
    v = view([case("a", tags=["vip"]), case("b", "fail", tags=["vip"]), case("c")])
    assert summarize(v, tag="vip").cases_total == 2
    s = summarize(v)
    assert s.cases_total == 3
    assert (s.by_tag["vip"].cases_total, s.by_tag["vip"].evaluators[EVALUATOR].pass_rate) == (2, 0.5)


def test_latency_uses_only_answered_cases():
    cases = [case(f"c{i}", latency=float(i)) for i in range(1, 101)] + [case("bad", status="app_failed")]
    s = summarize(view(cases))
    assert (s.p50_ms, round(s.p95_ms, 2)) == (50.5, 95.05)


def test_empty_run_has_no_latency():
    s = summarize(view([case("a", status="skipped")]))
    assert (s.p50_ms, s.p95_ms, s.app_cost_usd, s.skipped) == (None, None, None, 1)


def test_cost_is_unknown_if_any_answered_case_is_unknown():
    assert summarize(view([case("a"), case("b")])).app_cost_usd == Decimal("0.002")
    assert summarize(view([case("a"), case("b", cost=None)])).app_cost_usd is None


def test_average_cost_is_per_answered_case():
    s = summarize(view([case("a"), case("b"), case("c", status="app_failed")]))
    assert s.avg_app_cost_usd == Decimal("0.001")


def test_one_simulated_case_marks_the_run():
    c = case("a")
    c.simulated = True
    assert summarize(view([c, case("b")])).simulated
    assert not summarize(view([case("b")])).simulated


def test_tokens_are_unknown_if_any_answered_case_did_not_report_them():
    silent = case("b")
    silent.output_tokens = None
    s = summarize(view([case("a"), silent, case("c", status="app_failed")]))
    assert (s.input_tokens, s.output_tokens) == (20, None)
    nothing = summarize(view([case("a", status="skipped")]))
    assert (nothing.input_tokens, nothing.output_tokens) == (None, None)


def test_judge_cost_is_unknown_if_any_judgment_has_no_known_cost():
    def cost(*results, name=EVALUATOR):
        cases = [case(f"c{i}", status, name=name) for i, (status, _) in enumerate(results)]
        for c, (_, usd) in zip(cases, results, strict=True):
            c.results[name].judge_cost_usd = usd
        return summarize(view(cases, names=(name,))).judge_cost_usd

    assert cost(("pass", Decimal("0.1")), ("error", Decimal("0.2"))) == Decimal("0.3")
    assert cost(("pass", Decimal("0.1")), ("fail", None)) is None
    assert cost(("pass", Decimal("0.1")), ("not_applicable", None)) == Decimal("0.1")
    assert cost(("pass", None), name="regex") == 0  # no judge ran, so nothing was spent


def test_mean_score_covers_only_scored_cases():
    cases = [
        case("a", score=1.0),
        case("b", "fail", score=0.5),
        case("c", "error"),
        case("d", "not_applicable"),
    ]
    assert summarize(view(cases)).evaluators[EVALUATOR].mean_score == 0.75


def test_mean_score_is_none_when_nothing_was_scored():
    assert summarize(view(many("en"))).evaluators[EVALUATOR].mean_score is None
