import ast
import json
import re
import uuid
from pathlib import Path

import pytest
from demo.support_assistant.app import answer_fixed, answer_good, answer_weak
from demo.support_assistant.search import load_articles, search

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import parse_cases
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators
from evalforge.reviews.answers import answer_hash

DEMO = Path(__file__).parents[3] / "demo"
CASES = parse_cases((DEMO / "data" / "support_v1.jsonl").read_bytes(), "jsonl")
WITH_DOCS = [c for c in CASES.valid if c.reference_context]


def ask(app, case):
    return AdapterResponse.model_validate(app({"case_id": case.case_id, "input": case.input, "metadata": {}}))


def test_dataset_shape():
    assert len(CASES.valid) == 100 and not CASES.errors and not CASES.duplicates
    assert sum("critical" in c.tags for c in CASES.valid) == 10
    assert sum(c.expected_tool_calls is not None for c in CASES.valid) >= 25
    assert all(c.expected_output for c in CASES.valid)


def test_every_reference_doc_exists_and_contains_its_text():
    articles = {a.doc_id: a.text for a in load_articles()}
    assert len(articles) == 20 and WITH_DOCS
    for case in WITH_DOCS:
        for ref in case.reference_context:
            assert ref.text in articles[ref.doc_id], (case.case_id, ref.doc_id)


def test_inputs_are_all_different():
    plain = [" ".join(re.findall(r"\w+", c.input.lower())) for c in CASES.valid]
    assert len(set(plain)) == 100


def recall_at_3(mode):
    hits = 0
    for case in WITH_DOCS:
        found = {d["doc_id"] for d in search(case.input, 3, mode)}
        hits += {r.doc_id for r in case.reference_context} <= found
    return hits / len(WITH_DOCS)


def test_weak_search_misses_more():
    assert recall_at_3("bm25") >= 0.90
    assert recall_at_3("weak") <= 0.70


@pytest.mark.parametrize("app", [answer_good, answer_weak, answer_fixed])
def test_same_input_gives_same_output(app):
    for case in CASES.valid[::9]:
        a, b = ask(app, case), ask(app, case)
        assert a.model_dump(exclude={"spans"}) == b.model_dump(exclude={"spans"})
        assert a.simulated and a.output and a.latency_ms and a.spans


def test_demo_does_not_import_evalforge_or_read_the_dataset():
    for path in (DEMO / "support_assistant").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            names = [n.name for n in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.startswith("evalforge") for n in names), path
        assert "support_v1" not in source and "jsonl" not in source


def test_no_real_contact_details():
    text = (DEMO / "data" / "support_v1.jsonl").read_text(encoding="utf-8")
    text += "".join(a.text for a in load_articles())
    assert all(m.endswith("example.com") for m in re.findall(r"[\w.]+@[\w.]+\w", text))
    assert not re.findall(r"\d{3}[ -]\d{3}[ -]\d{4}", text)


def test_question_outside_the_help_pages_is_not_answered_with_a_guess():
    out = AdapterResponse.model_validate(answer_good({"case_id": "x", "input": "zzz qqq", "metadata": {}}))
    assert "could not find" in out.output and out.retrieved == []


def test_unknown_order_is_reported_not_invented():
    out = AdapterResponse.model_validate(
        answer_good({"case_id": "x", "input": "Where is ORD-9999?", "metadata": {}})
    )
    assert out.tool_calls[0].error and "could not find" in out.output


def test_weak_version_has_each_planned_fault():
    weak, good = [ask(answer_weak, c) for c in CASES.valid], [ask(answer_good, c) for c in CASES.valid]
    assert 10 <= sum("free express delivery for life" in w.output for w in weak) <= 30
    assert not any("free express delivery for life" in g.output for g in good)
    wrong = [
        c.case_id
        for c, w, g in zip(CASES.valid, weak, good, strict=True)
        if [t.arguments for t in w.tool_calls] != [t.arguments for t in g.tool_calls]
    ]
    assert 2 <= len(wrong) <= 12


def outcomes(app, *names):
    """Results of these evaluators for every case, with the settings of the demo configurations."""
    config = json.loads((DEMO / "configs" / "good.json").read_text(encoding="utf-8"))
    specs = [EvaluatorSpec.model_validate(e) for e in config["evaluators"] if e["name"] in names]
    assert len(specs) == len(names)
    suite = build_evaluators(specs, None)
    return {c.case_id: [e.evaluate(c, ask(app, c)) for e in suite] for c in CASES.valid}


@pytest.mark.parametrize(
    "app,misses,mrr", [(answer_good, 0, 0.979), (answer_weak, 46, 0.326), (answer_fixed, 0, 0.979)]
)
def test_demo_retrieval_numbers(app, misses, mrr):
    found = [
        r
        for r in outcomes(app, "retrieval_recall", "retrieval_rank").values()
        if r[0].status != "not_applicable"
    ]
    assert len(found) == 73
    assert sum(recall.status == "fail" for recall, _ in found) == misses
    assert round(sum(rank.score for _, rank in found) / 73, 3) == mrr


@pytest.mark.parametrize("app", [answer_good, answer_fixed])
def test_critical_cases_pass_both_retrieval_checks(app):
    critical = {c.case_id for c in CASES.valid if "critical" in c.tags}
    results = outcomes(app, "retrieval_recall", "retrieval_rank")
    assert all(r.status in ("pass", "not_applicable") for c in critical for r in results[c])


def test_demo_configurations_use_the_same_evaluators():
    suites = [
        json.loads((DEMO / "configs" / f"{v}.json").read_text())["evaluators"]
        for v in ("good", "weak", "fixed")
    ]
    assert suites[0] == suites[1] == suites[2]


def calibration():
    cases = parse_cases((DEMO / "data" / "calibration_v1.jsonl").read_bytes(), "jsonl")
    assert len(cases.valid) == 24 and not cases.errors and not cases.duplicates
    return cases.valid


def test_calibration_questions_are_new():
    def plain(cases):
        return {" ".join(re.findall(r"\w+", c.input.lower())) for c in cases}

    cases, articles = calibration(), {a.doc_id: a.text for a in load_articles()}
    assert len(plain(cases)) == 24 and not plain(cases) & plain(CASES.valid)
    assert all(c.expected_output for c in cases)
    assert all(r.text in articles[r.doc_id] for c in cases for r in c.reference_context)


def test_calibration_gives_enough_different_answers():
    answers = set()
    for case in calibration():
        for app in (answer_good, answer_weak):
            reply = ask(app, case).model_dump(mode="json")
            pk = uuid.uuid5(uuid.NAMESPACE_OID, case.case_id)
            answers.add(answer_hash(pk, reply["output"], reply["retrieved"], reply["tool_calls"]))
    assert 35 <= len(answers) <= 48


def test_calibration_uses_the_judges_of_the_demo():
    for version in ("good", "weak"):
        demo, own = (
            json.loads((DEMO / "configs" / f"{prefix}{version}.json").read_text(encoding="utf-8"))
            for prefix in ("", "calibration_")
        )
        judges = [e for e in demo["evaluators"] if e["name"].startswith("judge_")]
        assert own["evaluators"] == judges and own["adapter"] == demo["adapter"]
