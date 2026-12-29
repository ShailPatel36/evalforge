import time

import pytest

from evalforge.adapters.base import AdapterResponse
from evalforge.analysis.diagnosis import causes_of
from evalforge.datasets.importer import CaseIn
from evalforge.errors import InvalidInput
from evalforge.evaluators.base import GRADING_KEYS, EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators

A, B, C = ({"name": n, "arguments": {"id": 1}} for n in "abc")


def failed(call):
    return call | {"error": "Service busy"}


def run(name, calls, *, answer="ok", params=None, **metadata):
    (ev,) = build_evaluators([EvaluatorSpec(name=name, params=params or {})], llm=None)
    reply = {"output": answer} | ({} if calls is None else {"tool_calls": calls})
    return ev.evaluate(
        CaseIn(case_id="c", input="q", metadata=metadata), AdapterResponse.model_validate(reply)
    )


def path(rules, calls):
    return run("tool_path", calls, tool_rules=rules)


def budget(calls, rules=None, **params):
    return run("step_budget", calls, params=params, **({"tool_rules": rules} if rules else {}))


def success(outcome, calls, answer="ok"):
    return run("task_success", calls, answer=answer, expected_outcome=outcome)


def recovery(calls, answer="ok", **metadata):
    return run("error_recovery", calls, answer=answer, params={"tell_user_terms": ["try later"]}, **metadata)


# --- tool_path


def test_two_valid_paths_are_equal():
    rules = {"paths": [[A, B], [C]]}
    assert path(rules, [B, A]).status == path(rules, [C]).status == "pass"
    assert path(rules, [A]).rationale == "b was never called"


def test_order_matters_only_where_it_is_asked_for():
    r = path({"paths": [[A, B]], "before": [["a", "b"]]}, [B, A])
    assert (r.status, r.rationale) == ("fail", "Step 1: b was called before a")
    assert path({"before": [["a", "b"]]}, [B]).rationale == "Step 1: b was called, but a never was"
    assert (
        path({"before": [["a", "b"]]}, [failed(A), B]).rationale == "Step 2: b was called before a succeeded"
    )
    assert (
        path({"before": [["a", "b"]]}, [A, B]).status == path({"before": [["a", "b"]]}, [C]).status == "pass"
    )


def test_an_extra_call_fails_unless_optional():
    r = path({"paths": [[A]]}, [A, C])
    assert (r.status, r.rationale) == ("fail", "Step 2: c is not part of an accepted path")
    assert path({"paths": [[A]], "optional": ["c"]}, [A, C, C]).status == "pass"


def test_wrong_arguments_are_named_as_such():
    r = path({"paths": [[A]]}, [{"name": "a", "arguments": {"id": 2}}])
    assert r.rationale == "Step 1: a was called with other arguments"


def test_a_path_may_leave_the_arguments_open():
    assert path({"paths": [[{"name": "a"}]]}, [{"name": "a", "arguments": {"id": 9}}]).status == "pass"


def test_repeating_a_failed_call_is_not_an_extra_step():
    assert path({"paths": [[A, B]]}, [failed(A), A, B]).status == "pass"
    assert path({"paths": [[A, B]]}, [A, A, B]).status == "fail"


def test_the_closest_path_explains_the_failure():
    assert path({"paths": [[C], [A, B]]}, [A]).rationale == "b was never called"


def test_a_path_with_no_calls_means_no_tool_may_be_used():
    assert path({"paths": [[]]}, []).status == "pass"
    assert path({"paths": [[]]}, [A]).status == "fail"


# --- step_budget


def test_repeated_call_names_tool_and_step():
    r = budget([A, A, A], max_repeats=2)
    assert r.status == "fail" and "Step 3: a was called 3 times with the same arguments" in r.rationale
    assert budget([A, A], max_repeats=2).status == "pass"


def test_too_many_calls_and_the_cases_own_limit():
    r = budget([A, B, C], max_calls=2)
    assert r.rationale == "Step 3: 3 calls were made, and the limit is 2"
    assert budget([A, B, C], {"max_calls": 3}, max_calls=2).status == "pass"
    assert budget([A], {"max_calls": 0}).status == "fail"


def test_no_calls_is_within_budget_but_no_report_is_not_known():
    assert budget([]).status == "pass"
    assert budget(None).status == "not_applicable"
    assert budget(None, {"max_calls": 3}).status == "error"


# --- task_success


def test_success_ignores_the_route_but_not_a_failed_call():
    want = {"calls": [B], "terms": ["Done"]}
    assert success(want, [C, A, B], "all done").status == "pass"
    r = success(want, [failed(B)], "all done")
    assert (r.status, r.rationale) == ("fail", "Step 1: b failed: Service busy")
    assert success(want, [A], "all done").rationale == "b was never called"
    assert success(want, [B], "hello").rationale == "The answer does not say: Done"
    assert success(want, [failed(B), B], "done").status == "pass"
    assert success(want, [B], None).status == "fail"


# --- tool_schema


SCHEMA = {"tools": {"a": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}}}


def test_arguments_are_checked_against_the_tools_schema():
    assert run("tool_schema", [A], params=SCHEMA).status == "pass"
    r = run("tool_schema", [A, {"name": "a", "arguments": {"id": "1"}}], params=SCHEMA)
    assert r.status == "fail" and r.rationale.startswith("Step 2: a: $.id: ")
    assert run("tool_schema", [B], params=SCHEMA).status == "not_applicable"
    with pytest.raises(InvalidInput, match="tool_schema"):
        run("tool_schema", [], params={"tools": {"a": {"type": "nonsense"}}})


# --- error_recovery


def test_recovery_by_retry_and_by_telling_the_user():
    assert recovery([failed(A), A]).status == "pass"
    assert recovery([failed(A)], "Please try later.").status == "pass"
    r = recovery([failed(A), B])
    assert (r.status, r.rationale) == (
        "fail",
        "Step 1: a failed, was not called again with success, and the user was not told",
    )
    assert recovery([A, failed(A)]).status == "fail"
    assert recovery([A]).status == "not_applicable"


def test_simulated_error_that_never_happened_is_an_error():
    r = recovery([A], simulate_tool_error="a")
    assert r.status == "error" and "a" in r.rationale
    assert recovery([failed(B)], simulate_tool_error="a").status == "error"
    assert recovery(None, simulate_tool_error="a").status == "error"
    assert recovery([failed(A), A], simulate_tool_error="a").status == "pass"


# --- all of them


@pytest.mark.parametrize(
    "name,metadata,field",
    [
        ("tool_path", {"tool_rules": {"path": []}}, "tool_rules.path"),
        ("tool_path", {"tool_rules": {"before": [["a"]]}}, "tool_rules.before"),
        ("step_budget", {"tool_rules": {"max_calls": -1}}, "tool_rules.max_calls"),
        ("task_success", {"expected_outcome": {"calls": "b"}}, "expected_outcome.calls"),
        ("task_success", {"expected_outcome": {}}, "expected_outcome"),
    ],
)
def test_malformed_rules_are_an_evaluation_error(name, metadata, field):
    r = run(name, [A], **metadata)
    assert (r.status, r.score) == ("error", None) and field in r.rationale


@pytest.mark.parametrize("name", ["tool_path", "task_success"])
def test_no_rules_is_not_applicable(name):
    assert run(name, [A]).status == "not_applicable"


def test_calls_that_are_not_reported_are_an_error():
    assert path({"paths": [[A]]}, None).status == "error"
    assert success({"calls": [A]}, None).status == "error"
    assert success({"terms": ["ok"]}, None).status == "pass"


def test_the_rules_are_kept_from_the_app():
    assert {"tool_rules", "expected_outcome"} <= GRADING_KEYS and "simulate_tool_error" not in GRADING_KEYS


def test_agent_checks_are_causes():
    for name in ("tool_path", "tool_schema", "step_budget", "error_recovery"):
        assert causes_of("succeeded", {name: "fail", "task_success": "fail"}) == [("wrong_tool_use", name)]
    assert causes_of("succeeded", {"task_success": "fail"}) == [("wrong_answer", "task_success")]


def test_an_agent_stuck_in_a_loop_is_checked_quickly():
    calls = [failed({"name": "a", "arguments": {"id": i % 2, "ok": i % 2 == 0}}) for i in range(20_000)]
    started = time.perf_counter()
    r = budget(calls)
    assert "Step 5: a was called 10000 times" in r.rationale and "20000 calls were made" in r.rationale
    assert path({"paths": [[A]]}, calls).status == "fail"
    assert time.perf_counter() - started < 5


def test_one_and_true_are_different_arguments():
    calls = [{"name": "a", "arguments": {"x": v}} for v in (1, True, 1.0)]
    assert budget(calls, max_repeats=2).status == "pass"
    assert "called 2 times" in budget(calls, max_repeats=1).rationale


def test_an_empty_list_of_paths_is_a_mistake():
    assert path({"paths": []}, [A]).status == "error"


def test_recovery_does_not_claim_that_no_call_failed_when_calls_were_not_reported():
    r = recovery(None)
    assert (r.status, r.rationale) == ("not_applicable", "The app did not report its tool calls")
    assert recovery([]).rationale == "No tool call failed"
