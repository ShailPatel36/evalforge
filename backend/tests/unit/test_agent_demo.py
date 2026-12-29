import json
from collections import Counter

import pytest
from demo.support_assistant.agent import MAX_STEPS, answer_agent_good, answer_agent_weak

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import parse_cases
from evalforge.evaluators.agent import ALL, ExpectedOutcome, ToolRules
from evalforge.evaluators.base import GRADING_KEYS, EvaluatorSpec
from evalforge.evaluators.judge import mock_judge_reply
from evalforge.evaluators.registry import build_evaluators
from evalforge.experiments import ConfigIn
from evalforge.llm.mock import MockLLM
from tests.unit.test_demo import CASES as SUPPORT
from tests.unit.test_demo import DEMO

CASES = parse_cases((DEMO / "data" / "agent_v1.jsonl").read_bytes(), "jsonl")
AGENT_CHECKS = {e.name for e in ALL}


def ask(app, case):
    seen = {k: v for k, v in case.metadata.items() if k not in GRADING_KEYS}
    return AdapterResponse.model_validate(
        app({"case_id": case.case_id, "input": case.input, "metadata": seen})
    )


def scores(app, version):
    config = ConfigIn.model_validate_json(
        (DEMO / "configs" / f"agent_{version}.json").read_text(encoding="utf-8")
    )
    specs = [EvaluatorSpec.model_validate(e.model_dump()) for e in config.evaluators]
    suite = build_evaluators(specs, MockLLM(mock_judge_reply))
    return {c.case_id: {e.name: e.evaluate(c, ask(app, c)) for e in suite} for c in CASES.valid}


def test_dataset_is_valid_and_every_case_has_an_outcome():
    assert len(CASES.valid) == 15 and not CASES.errors and not CASES.duplicates
    for case in CASES.valid:
        assert ExpectedOutcome.model_validate(case.metadata["expected_outcome"])
        assert ToolRules.model_validate(case.metadata["tool_rules"]).paths and case.expected_output
    kinds = Counter(t for c in CASES.valid for t in c.tags)
    assert kinds == {"order-and-refund": 5, "refund-request": 4, "two-ways": 3, "tool-error": 3}
    assert sum("simulate_tool_error" in c.metadata for c in CASES.valid) == 3
    assert sum(len(c.metadata["tool_rules"]["paths"]) > 1 for c in CASES.valid) >= 3
    assert not {c.input for c in CASES.valid} & {c.input for c in SUPPORT.valid}


def test_good_agent_passes_every_check():
    for case_id, results in scores(answer_agent_good, "good").items():
        assert results.keys() >= AGENT_CHECKS
        assert {
            n: r.rationale for n, r in results.items() if r.status not in ("pass", "not_applicable")
        } == {}, case_id


def test_weak_agent_fails_each_check_at_least_once():
    results = scores(answer_agent_weak, "weak")
    failed = Counter(n for r in results.values() for n, o in r.items() if o.status == "fail")
    assert failed.keys() >= AGENT_CHECKS
    assert not [o.rationale for r in results.values() for o in r.values() if o.status == "error"]
    fine = sum(all(o.status != "fail" for o in r.values()) for r in results.values())
    assert 4 <= fine <= 10  # a believable bad version gets some cases right


def test_weak_agent_stops_at_12_steps():
    longest = max(len(ask(answer_agent_weak, c).tool_calls) for c in CASES.valid)
    assert longest == MAX_STEPS == 12


def test_weak_agent_claims_a_ticket_it_never_opened():
    case = next(c for c in CASES.valid if c.metadata.get("simulate_tool_error") == "create_ticket")
    reply = ask(answer_agent_weak, case)
    assert "opened a ticket" in reply.output and all(c.error for c in reply.tool_calls)


@pytest.mark.parametrize("app", [answer_agent_good, answer_agent_weak])
def test_answers_repeat_exactly_and_are_labelled(app):
    for case in CASES.valid:
        a, b = ask(app, case), ask(app, case)
        assert a.model_dump(exclude={"spans"}) == b.model_dump(exclude={"spans"})
        assert a.simulated and a.latency_ms and len(a.spans) == len(a.tool_calls) + 1


def test_good_agent_says_so_when_a_tool_stays_broken():
    out = answer_agent_good({"case_id": "x", "input": "Where is ORD-9999?", "metadata": {}})
    assert "try again later" in out["output"] and len(out["tool_calls"]) == 2


def test_configurations_use_the_same_checks():
    a, b = (
        json.loads((DEMO / "configs" / f"agent_{v}.json").read_text(encoding="utf-8"))
        for v in ("good", "weak")
    )
    assert a["evaluators"] == b["evaluators"] and a["name"] == b["name"]
