import pytest

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import CaseIn
from evalforge.errors import InvalidInput
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators


def run(name, *, want=(), found=(), answer="ok", reported=True, **params):
    (ev,) = build_evaluators([EvaluatorSpec(name=name, params=params)], llm=None)
    case = CaseIn(case_id="c", input="q", reference_context=[{"doc_id": d, "text": d} for d in want])
    docs = [{"doc_id": d, "text": d, "rank": i} for i, d in enumerate(found, 1)]
    reply = {"output": answer} | ({"retrieved": docs} if reported else {})
    return ev.evaluate(case, AdapterResponse.model_validate(reply))


def recall(**kw):
    return run("retrieval_recall", **kw)


def rank(**kw):
    return run("retrieval_rank", **kw)


def cite(answer, **kw):
    return run("citation_validity", answer=answer, **kw)


def test_recall_counts_each_right_document_once():
    r = recall(want=["a", "b"], found=["b", "x", "b"])
    assert (r.status, r.score) == ("fail", 0.5)
    assert r.evidence == [{"missing": ["a"], "found": ["b", "x"]}]


def test_the_same_label_twice_is_one_document():
    assert recall(want=["a", "a"], found=["a"]).score == 1


def test_k_limits_what_counts():
    assert recall(want=["a"], found=["x", "y", "a"], k=2).status == "fail"
    assert recall(want=["a"], found=["x", "y", "a"], k=3).status == "pass"


def test_rank_decides_the_order_not_the_position_in_the_list():
    (ev,) = build_evaluators([EvaluatorSpec(name="retrieval_recall", params={"k": 1})], llm=None)
    case = CaseIn(case_id="c", input="q", reference_context=[{"doc_id": "a", "text": "a"}])
    docs = [{"doc_id": "x", "text": "x", "rank": 2}, {"doc_id": "a", "text": "a", "rank": 1}]
    assert ev.evaluate(case, AdapterResponse(output="ok", retrieved=docs)).status == "pass"


def test_pass_mark_allows_part_of_the_documents():
    assert recall(want=["a", "b"], found=["a"], pass_mark=0.5).status == "pass"


@pytest.mark.parametrize("name", ["retrieval_recall", "retrieval_rank"])
def test_no_labels_is_not_applicable_and_an_empty_search_is_a_miss(name):
    assert run(name, found=["x"]).status == "not_applicable"
    missed = run(name, want=["a"])
    assert (missed.status, missed.score) == ("fail", 0)


@pytest.mark.parametrize("name", ["retrieval_recall", "retrieval_rank"])
def test_search_that_is_not_reported_is_an_error(name):
    r = run(name, want=["a"], reported=False)
    assert (r.status, r.score) == ("error", None) and "did not report" in r.rationale


def test_rank_scores_one_over_the_position():
    assert rank(want=["a"], found=["x", "a"]).score == 0.5
    assert rank(want=["a"], found=["x"]).score == 0
    late = rank(want=["a"], found=["w", "x", "y", "a"])
    assert (late.status, late.score) == ("fail", 0.25)
    assert rank(want=["a"], found=["w", "x", "y", "a"], within=4).status == "pass"


def test_citations():
    assert cite("See [a].", found=["a"]).status == "pass"
    assert cite("See [b].", found=["a"]).evidence == [{"not_found_by_the_app": ["b"]}]
    assert cite("See [a] and [b].", found=["a"]).score == 0.5
    assert cite("No source.", found=["a"]).status == "not_applicable"
    assert cite("No source.", found=["a"], required=True).status == "fail"
    assert cite("See [a].", reported=False).status == "error"


@pytest.mark.parametrize("pattern", ["[", "no group", "(a)(b)"])
def test_citation_pattern_must_have_one_group(pattern):
    with pytest.raises(InvalidInput, match="Invalid settings"):
        cite("x", pattern=pattern)


@pytest.mark.parametrize("found,wanted,mark", [(1, 5, 0.2), (3, 10, 0.3), (2, 3, 2 / 3)])
def test_recall_at_exactly_its_pass_mark_passes(found, wanted, mark):
    names = [str(n) for n in range(wanted)]
    r = recall(want=names, found=names[:found], pass_mark=mark)
    assert (r.status, r.score) == ("pass", found / wanted)
