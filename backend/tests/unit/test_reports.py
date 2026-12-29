import csv
import io
import json

from evalforge.analysis.agreement import agreement
from evalforge.analysis.compare import compare
from evalforge.analysis.metrics import summarize
from evalforge.gates.policy import PolicyIn, evaluate_policy
from evalforge.reports import render_report
from evalforge.reviews.judges import JudgeCheck
from tests.unit.views import EVALUATOR, case, many, view

BASE = view(many("p" * 12))
CAND = view([*many("p" * 9 + "ff"), case("c011", status="app_failed")])
POLICY = PolicyIn(name="p", min_pass_rate={EVALUATOR: 0.9}, max_eval_error_rate=0, min_coverage=1)


def render(fmt, v=CAND):
    s, c = summarize(v), compare(BASE, v)
    return render_report(v, s, c, evaluate_policy(POLICY, s, c, []), fmt)


def test_reports_match_the_summary():
    s = summarize(CAND)
    data = json.loads(render("json"))
    assert data["summary"]["evaluators"][EVALUATOR]["passed"] == s.evaluators[EVALUATOR].passed == 9
    assert data["gate"]["passed"] is False and data["provenance"] == {"config": "cfg v1"}
    rows = list(csv.DictReader(io.StringIO(render("csv"))))
    assert len({r["case_id"] for r in rows}) == s.cases_total
    assert sum(r["result"] == "pass" for r in rows) == 9
    md = render("markdown")
    assert "9 of 11" in md and "FAIL" in md and "cfg v1" in md


def test_simulated_results_are_labelled():
    cases = many("pp")
    for c in cases:
        c.simulated = True
    v = view(cases)
    assert "Simulated" in render("markdown", v)
    assert json.loads(render("json", v))["simulated"] is True
    assert next(csv.DictReader(io.StringIO(render("csv", v))))["simulated"] == "true"
    assert "Simulated" not in render("markdown")


def test_csv_cells_cannot_start_a_formula():
    c = case("=1+1", "fail")
    c.results[EVALUATOR].rationale = "@SUM(A1)"
    row = next(csv.DictReader(io.StringIO(render("csv", view([c])))))
    assert (row["case_id"], row["rationale"]) == ("'=1+1", "'@SUM(A1)")


def test_markdown_cells_cannot_break_the_table():
    base, bad = view(["a|b"]), case("a|b", "fail")
    bad.results[EVALUATOR].rationale = "one | two\n<script>"
    v = view([bad])
    md = render_report(v, summarize(v), compare(base, v), None, "markdown")
    line = next(x for x in md.splitlines() if "one" in x)
    assert r"one \| two &lt;script&gt;" in line


def test_report_without_a_baseline_or_gate():
    for fmt in ("json", "csv", "markdown"):
        assert render_report(CAND, summarize(CAND), None, None, fmt)


def test_real_candidate_against_a_simulated_baseline_is_labelled():
    base = view(many("p" * 12))
    for c in base.cases:
        c.simulated = True
    v = view(many("p" * 12))
    s, comparison = summarize(v), compare(base, v)
    assert "Simulated" in render_report(v, s, comparison, None, "markdown")
    assert json.loads(render_report(v, s, comparison, None, "json"))["simulated"] is True


def test_markdown_from_an_app_cannot_add_links_or_images():
    bad = case("a", "fail")
    bad.results[EVALUATOR].rationale = r"![x](http://evil.test/p.png) \[y](http://evil.test)"
    v = view([bad])
    md = render_report(v, summarize(v), compare(view(["a"]), v), None, "markdown")
    assert r"!\[x\](http" in md and r"\\\[y\](http" in md


def test_unknown_tokens_are_not_printed_as_none():
    silent = case("a")
    silent.input_tokens = silent.output_tokens = None
    md = render("markdown", view([silent]))
    assert "unavailable / unavailable" in md and "None / None" not in md


def test_reports_say_why_cases_failed():
    md = render("markdown")
    assert (
        "## Why cases failed" in md
        and "| App failed | 1 of 3 |" in md
        and "| Cause not known | 2 of 3 |" in md
    )
    assert "A case can have several causes" in md
    assert json.loads(render("json"))["summary"]["causes"] == {"app_failed": 1, "not_known": 2}
    assert "Why cases failed" not in render("markdown", view(many("ppp")))


def test_reports_say_whether_a_judge_was_checked_by_people():
    s = summarize(CAND)
    checked = JudgeCheck(
        review="calibration",
        judge_model="m",
        simulated=False,
        result=agreement([(True, True)] * 20 + [(False, False)] * 10 + [(True, False)] * 10),
    )
    calibration = {"judge_correctness": checked, "judge_groundedness": None}
    md = render_report(CAND, s, None, None, "markdown", calibration)
    assert "| judge_correctness | 30 of 40 answers | 0.50 " in md
    assert "| judge_groundedness | not done | not done |" in md
    assert "did not show the judge's scores" in md
    none = render_report(CAND, s, None, None, "markdown", {"judge_correctness": None})
    assert "People rated" not in none and "No finished review" in none
    data = json.loads(render_report(CAND, s, None, None, "json", calibration))["calibration"]
    assert data["judge_correctness"]["result"]["n"] == 40 and data["judge_groundedness"] is None
    assert "checked by people" not in render("markdown")  # this run used no judge
