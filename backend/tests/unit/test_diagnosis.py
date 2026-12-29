import json

import pytest
from demo.support_assistant.app import answer_good, answer_weak

from evalforge.analysis.diagnosis import causes_of, diagnose
from evalforge.analysis.metrics import ResultView, summarize
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.judge import mock_judge_reply
from evalforge.evaluators.registry import build_evaluators
from evalforge.llm.mock import MockLLM
from tests.unit.test_demo import CASES, DEMO, ask
from tests.unit.views import case, view

NAMES = {
    "recall": "retrieval_recall",
    "grounded": "judge_groundedness",
    "correct": "judge_correctness",
    "tools": "tool_arguments",
    "banned": "forbidden_tools",
    "terms": "required_terms",
}


def kinds(app="succeeded", **results):
    return [kind for kind, _ in causes_of(app, {NAMES[k]: v for k, v in results.items() if v})]


def test_a_miss_and_an_invented_claim_are_both_named():
    assert kinds(recall="fail", grounded="fail", correct="fail") == ["retrieval_miss", "unsupported_claim"]


def test_right_documents_but_wrong_answer():
    assert kinds(recall="pass", grounded="pass", correct="fail") == ["wrong_answer"]
    assert kinds(recall="not_applicable", correct="fail") == ["wrong_answer"]


@pytest.mark.parametrize("recall", [None, "error"])
def test_without_the_recall_check_the_cause_is_not_guessed(recall):
    assert kinds(recall=recall, grounded="pass", correct="fail") == ["not_known"]


def test_a_known_cause_is_enough_without_the_recall_check():
    assert kinds(tools="fail", correct="fail") == ["wrong_tool_use"]


def test_two_failed_tool_checks_are_one_cause():
    assert kinds(tools="fail", banned="fail") == ["wrong_tool_use"]


def test_app_failure_is_the_only_cause():
    assert kinds(app="app_failed") == ["app_failed"]


def test_a_case_that_did_not_fail_has_no_cause():
    assert kinds(recall="pass", correct="pass", terms="not_applicable", grounded="error") == []
    assert kinds(app="skipped") == []


def test_another_failed_check_is_said_plainly():
    assert kinds(recall="pass", correct="pass", terms="fail") == ["other_check"]


def test_the_reason_comes_from_the_check_that_found_it():
    c = case("a", "fail")
    c.results["retrieval_recall"] = ResultView(status="fail", score=0, rationale="Not found: returns-policy")
    (cause,) = diagnose(c.status, c.results, None)
    assert (cause.kind, cause.evaluator, cause.reason) == (
        "retrieval_miss",
        "retrieval_recall",
        "Not found: returns-policy",
    )


def test_unknown_cause_says_what_is_missing():
    c = case("a", "fail")
    (cause,) = diagnose(c.status, c.results, None)
    assert cause.kind == "not_known" and "retrieval_recall" in cause.reason


def test_app_failure_gives_the_apps_message():
    assert [c.reason for c in diagnose("app_failed", {}, "timed out")] == ["timed out"]


def demo_view(app):
    config = json.loads((DEMO / "configs" / "good.json").read_text(encoding="utf-8"))
    suite = build_evaluators(
        [EvaluatorSpec.model_validate(e) for e in config["evaluators"]], MockLLM(mock_judge_reply)
    )
    cases = []
    for c in CASES.valid:
        row, reply = case(c.case_id, None, tags=c.tags), ask(app, c)
        row.results = {e.name: ResultView(**e.evaluate(c, reply).model_dump()) for e in suite}
        cases.append(row)
    return view(cases, names=[e.name for e in suite])


def test_weak_demo_causes():
    s = summarize(demo_view(answer_weak))
    assert s.causes == {"retrieval_miss": 46, "unsupported_claim": 35, "wrong_tool_use": 5, "wrong_answer": 1}
    assert s.failed_cases == 61
    good = summarize(demo_view(answer_good))
    assert sum(good.causes.values()) == good.failed_cases <= 1


def test_causes_follow_the_tag():
    v = view([case("a", "fail", tags=["vip"]), case("b", "fail"), case("c", status="app_failed")])
    assert summarize(v).causes == {"app_failed": 1, "not_known": 2}
    s = summarize(v, tag="vip")
    assert (s.causes, s.failed_cases) == ({"not_known": 1}, 1)
