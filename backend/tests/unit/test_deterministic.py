import pytest

from evalforge.adapters.base import AdapterResponse, ToolCall
from evalforge.datasets.importer import CaseIn
from evalforge.errors import InvalidInput
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators


def run(name, params=None, *, answer="ok", tools=(), **case):
    (ev,) = build_evaluators([EvaluatorSpec(name=name, params=params or {})], llm=None)
    calls = [ToolCall(name=n, arguments=a) for n, a in tools]
    return ev.evaluate(
        CaseIn(case_id="c", input="q", **case), AdapterResponse(output=answer, tool_calls=calls)
    )


@pytest.mark.parametrize(
    "answer,status",
    [("Refunds take 5 days.", "pass"), ("refunds  take 5 DAYS", "pass"), ("Refunds take 6 days.", "fail")],
)
def test_normalized_match(answer, status):
    assert run("normalized_match", answer=answer, expected_output="Refunds take 5 days.").status == status


def test_exact_match_is_exact():
    assert run("exact_match", answer="A", expected_output="A").status == "pass"
    assert run("exact_match", answer="a", expected_output="A").status == "fail"


@pytest.mark.parametrize("name", ["exact_match", "normalized_match", "numeric_tolerance", "tool_arguments"])
def test_no_expected_value_is_not_applicable(name):
    out = run(name)
    assert (out.status, out.score) == ("not_applicable", None)


@pytest.mark.parametrize("answer", ["", None])
def test_empty_answer_fails(answer):
    assert run("exact_match", answer=answer, expected_output="A").status == "fail"
    assert run("regex", {"pattern": "a"}, answer=answer).status == "fail"
    assert run("json_schema", {"schema": {}}, answer=answer).status == "fail"


def test_regex():
    assert run("regex", {"pattern": r"ORD-\d+"}, answer="see ORD-12").status == "pass"
    assert run("regex", {"pattern": r"ORD-\d+"}, answer="see order").status == "fail"


@pytest.mark.parametrize(
    "name,params",
    [
        ("regex", {"pattern": "("}),
        ("regex", {}),
        ("json_schema", {"schema": {"type": "nope"}}),
        ("exact_match", {"typo": 1}),
        ("no_such_evaluator", {}),
        ("numeric_tolerance", {"tolerance": -1}),
    ],
)
def test_bad_params_are_rejected_when_built(name, params):
    with pytest.raises(InvalidInput):
        build_evaluators([EvaluatorSpec(name=name, params=params)], llm=None)


def test_same_evaluator_twice_is_rejected():
    with pytest.raises(InvalidInput):
        build_evaluators([EvaluatorSpec(name="exact_match")] * 2, llm=None)


def test_json_schema_explains_the_problem():
    schema = {"type": "object", "required": ["id"]}
    assert run("json_schema", {"schema": schema}, answer='{"id": 1}').status == "pass"
    out = run("json_schema", {"schema": schema}, answer="{}")
    assert out.status == "fail" and "id" in out.rationale


def test_required_terms_scores_the_share_found():
    out = run("required_terms", {"terms": ["Refund", "5 days"]}, answer="the refund is coming")
    assert (out.status, out.score) == ("fail", 0.5)
    assert "5 days" in out.rationale


def test_required_terms_can_come_from_the_case():
    assert run("required_terms", answer="abc", metadata={"required_terms": ["b"]}).status == "pass"
    assert run("required_terms", answer="abc").status == "not_applicable"


def test_tool_arguments_ignore_order_and_compare_numbers():
    expected = [{"name": "a", "arguments": {"id": 7}}, {"name": "b", "arguments": {}}]
    out = run("tool_arguments", tools=[("b", {}), ("a", {"id": 7.0})], expected_tool_calls=expected)
    assert out.status == "pass"


@pytest.mark.parametrize("args", [{"id": 8}, {"id": "7"}, {}, {"id": 7, "x": 1}])
def test_wrong_tool_arguments_fail_with_evidence(args):
    out = run(
        "tool_arguments", tools=[("a", args)], expected_tool_calls=[{"name": "a", "arguments": {"id": 7}}]
    )
    assert out.status == "fail" and out.evidence


def test_one_call_cannot_satisfy_two_expected_calls():
    out = run("tool_arguments", tools=[("a", {})], expected_tool_calls=[{"name": "a"}, {"name": "a"}])
    assert (out.status, out.score) == ("fail", 0.5)


def test_true_is_not_the_number_one():
    out = run(
        "tool_arguments",
        tools=[("a", {"x": True})],
        expected_tool_calls=[{"name": "a", "arguments": {"x": 1}}],
    )
    assert out.status == "fail"


def test_expecting_no_tools_fails_when_one_is_called():
    assert run("tool_arguments", expected_tool_calls=[]).status == "pass"
    assert run("tool_arguments", tools=[("a", {})], expected_tool_calls=[]).status == "fail"


@pytest.mark.parametrize("answer,status", [("about $1,299.50", "pass"), ("1299", "pass"), ("1290", "fail")])
def test_numeric_tolerance(answer, status):
    out = run("numeric_tolerance", {"tolerance": 1}, answer=answer, expected_output="It costs 1299.5")
    assert out.status == status


def test_forbidden_tools():
    assert run("forbidden_tools", {"tools": ["wipe"]}, tools=[("wipe", {})]).status == "fail"
    assert run("forbidden_tools", {"tools": ["wipe"]}, tools=[("look", {})]).status == "pass"
    assert run("forbidden_tools", metadata={"forbidden_tools": ["x"]}, tools=[("x", {})]).status == "fail"
    assert run("forbidden_tools").status == "not_applicable"


def test_a_single_term_given_as_text_is_one_term_not_letters():
    assert run("required_terms", answer="d n u f e r", metadata={"required_terms": "refund"}).status == "fail"
    assert run("forbidden_tools", metadata={"forbidden_tools": "wipe"}, tools=[("wipe", {})]).status == "fail"
