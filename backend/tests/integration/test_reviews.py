import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from evalforge.models import ReviewRating, RunCase
from evalforge.projects import archive_project
from evalforge.reviews.answers import answer_hash
from tests.integration.test_api import app, client, client_for, execute, ok, setup_run, start  # noqa: F401
from tests.integration.test_executor import App

QUESTIONS = ["correctness", "groundedness"]
FOUND = [{"doc_id": "refund-timing", "text": "Within 5 days", "score": 0.93, "rank": 1}]


def new_set(client, run_ids, **changed):  # noqa: F811
    body = {
        "name": f"calibration {uuid.uuid4()}",
        "questions": QUESTIONS,
        "reviewers": ["A", "B"],
        "run_ids": run_ids,
        "select": "all",
        "limit": 200,
    }
    return client.post("/review-sets", json=body | changed)


def items(client, set_id, reviewer="A"):  # noqa: F811
    return ok(client.get(f"/review-sets/{set_id}/items", params={"reviewer": reviewer}))


def item(client, item_id, reviewer="A"):  # noqa: F811
    return ok(client.get(f"/review-items/{item_id}", params={"reviewer": reviewer}))


def rate(client, item_id, reviewer="A", correctness="pass", groundedness="pass", **more):  # noqa: F811
    answers = {"correctness": correctness, "groundedness": groundedness}
    body = {"reviewer": reviewer, "answers": {k: v for k, v in answers.items() if v}} | more
    return client.post(f"/review-items/{item_id}/ratings", json=body)


@pytest.fixture
def review(client):  # noqa: F811
    """Two runs of the same three cases with different answers, and a set made from both."""
    body = setup_run(client)
    runs = [ok(start(client, body, k), 202)["id"] for k in ("good", "weak")]
    execute(runs[0], App(retrieved=FOUND, model="secret-model", simulated=True))
    execute(runs[1], App(output="wrong", retrieved=FOUND, simulated=True))
    made = ok(new_set(client, runs), 201)
    return SimpleNamespace(
        set=made["id"],
        items=[i["id"] for i in items(client, made["id"])],
        item=items(client, made["id"])[0]["id"],
        run_ids=runs,
        config_ids=[body["config_id"]],
    )


# --- making a set


def test_the_same_answer_from_two_runs_is_one_item(client):  # noqa: F811
    body = setup_run(client)
    runs = [ok(start(client, body, k), 202)["id"] for k in "ab"]
    for run in runs:
        execute(run, App())
    made = ok(new_set(client, runs), 201)
    assert made["items"] == 3 and len(items(client, made["id"])) == 3


def test_answers_of_the_two_runs_are_mixed(client):  # noqa: F811
    body = setup_run(client, n=12)
    runs = [ok(start(client, body, k), 202)["id"] for k in "ab"]
    execute(runs[0], App())
    execute(runs[1], App(output="wrong"))
    listed = items(client, ok(new_set(client, runs), 201)["id"])
    assert [i["position"] for i in listed] == list(range(1, 25))
    wrong = [item(client, i["id"])["output"] == "wrong" for i in listed]
    assert sum(wrong) == 12 and wrong != sorted(wrong) and wrong != sorted(wrong, reverse=True)


def test_select_failed_and_limit(client, review):  # noqa: F811
    failed = ok(new_set(client, review.run_ids, select="failed"), 201)
    assert {item(client, i["id"])["output"] for i in items(client, failed["id"])} == {"wrong"}
    assert ok(new_set(client, review.run_ids, limit=2), 201)["items"] == 2


def test_select_disputed_takes_errors_and_scores_near_the_pass_mark(client):  # noqa: F811
    body = setup_run(client, evaluators=("judge_correctness", "judge_groundedness"))

    # c000 has no context, so groundedness is an evaluation error. The others are clear passes.
    class Odd(App):
        def invoke(self, case, timeout_s):
            text = f"alpha{case.case_id[-1]} beta{case.case_id[-1]}"
            self.response = (
                {} if case.case_id == "c000" else {"retrieved": [{"doc_id": "d", "text": text, "rank": 1}]}
            )
            return super().invoke(case, timeout_s)

    run = ok(start(client, body), 202)["id"]
    execute(run, Odd())
    made = ok(new_set(client, [run], select="disputed"), 201)
    assert [i["input"] for i in items(client, made["id"])] == ["question 0"]


@pytest.mark.parametrize(
    "score,mark,disputed",
    [(0.6, 0.7, True), (0.8, 0.7, True), (0.59, 0.7, False), (0.9, None, False), (0.75, None, True)],
)
def test_near_the_pass_mark(score, mark, disputed):
    from evalforge.reviews.service import is_disputed

    definition = {"judge_model": "m", "params": {} if mark is None else {"pass_mark": mark}}
    assert is_disputed("pass", score, definition) is disputed
    assert (
        is_disputed("pass", score, {"params": {}}) is False
    )  # a rule's score has no pass mark to be near to
    assert is_disputed("error", None, {"params": {}}) is True


def test_a_set_that_cannot_be_made_is_refused(client, review):  # noqa: F811
    waiting = ok(start(client, setup_run(client), "later"), 202)["id"]
    for changed, words in [
        ({"run_ids": [waiting]}, "finished"),
        ({"reviewers": ["A", " a "]}, "reviewer"),
        ({"reviewers": ["  "]}, "reviewers"),
        ({"questions": []}, "questions"),
        ({"questions": ["correctness", "correctness"]}, "question"),
        ({"select": "failed", "run_ids": review.run_ids[:1]}, "No answers"),
        ({"limit": 201}, "limit"),
        ({"run_ids": []}, "run_ids"),
    ]:
        r = new_set(client, **{"run_ids": review.run_ids} | changed)
        assert r.status_code == 422 and words in r.text, (changed, r.text)
    assert ok(new_set(client, review.run_ids, name="twice"), 201)
    assert new_set(client, review.run_ids, name="twice").status_code == 409


# --- what a reviewer sees


def test_an_item_does_not_say_where_the_answer_came_from(client, review):  # noqa: F811
    seen = [client.get(f"/review-items/{i}?reviewer=A").json() for i in review.items]
    seen += [
        items(client, review.set),
        ok(client.get(f"/review-sets/{review.set}")),
        ok(client.get("/review-sets")),
    ]
    text = json.dumps(seen)
    for hidden in (
        *review.run_ids,
        *review.config_ids,
        "secret-model",
        "judge",
        "score",
        "0.93",
        "simulated",
        "c000",
    ):
        assert str(hidden) not in text, hidden


def test_an_item_shows_what_is_needed_to_rate_it(client, review):  # noqa: F811
    shown = item(client, review.item)
    assert shown["input"].startswith("question") and shown["expected_output"].startswith("alpha")
    assert shown["retrieved"] == [{"doc_id": "refund-timing", "text": "Within 5 days"}]
    assert (shown["questions"], shown["position"], shown["total"]) == (QUESTIONS, 1, 6)
    assert (shown["own"], shown["others"], shown["final"]) == ([], None, None)


def test_other_ratings_stay_hidden_until_you_have_rated(client, review):  # noqa: F811
    ok(rate(client, review.item, "B", "fail", note="Nobody may see this yet"), 201)
    ok(rate(client, review.item, "A", groundedness=None), 201)  # only one of the two questions
    before = item(client, review.item)
    assert before["others"] is None and "Nobody" not in json.dumps([before, items(client, review.set)])
    ok(rate(client, review.item, "A", correctness=None), 201)
    after = item(client, review.item)
    assert {(o["reviewer"], o["question"], o["verdict"]) for o in after["others"]} == {
        ("B", "correctness", "fail"),
        ("B", "groundedness", "pass"),
    }
    assert after["needs_decision"] == ["correctness"]


def test_only_named_reviewers(client, review):  # noqa: F811
    assert client.get(f"/review-items/{review.item}", params={"reviewer": "C"}).status_code == 422
    assert client.get(f"/review-sets/{review.set}/items", params={"reviewer": "C"}).status_code == 422
    assert rate(client, review.item, "C").status_code == 422


# --- rating


def test_a_changed_mind_keeps_both_ratings_and_the_newest_counts(client, db, review):  # noqa: F811
    ok(rate(client, review.item, correctness="pass"), 201)
    ok(rate(client, review.item, correctness="fail", note="Read it again"), 201)
    own = {r["question"]: r for r in item(client, review.item)["own"]}
    assert (own["correctness"]["verdict"], own["correctness"]["note"]) == ("fail", "Read it again")
    kept = db.scalars(select(ReviewRating.verdict).where(ReviewRating.question == "correctness")).all()
    assert sorted(kept) == ["fail", "pass"]


def test_sending_the_same_rating_twice_stores_it_once(client, db, review):  # noqa: F811
    for _ in range(2):
        ok(rate(client, review.item), 201)
    assert len(db.scalars(select(ReviewRating)).all()) == 2  # one for each question


def test_progress_counts_answers_with_every_question_rated(client, review):  # noqa: F811
    ok(rate(client, review.items[0]), 201)
    ok(rate(client, review.items[1], groundedness=None), 201)
    found = ok(client.get(f"/review-sets/{review.set}"))
    assert found["items"] == 6 and found["progress"] == {"A": 1, "B": 0}
    assert ok(client.get("/review-sets"))["items"][0]["progress"] == {"A": 1, "B": 0}
    assert [i["rated"] for i in items(client, review.set)] == [True] + [False] * 5


def test_ratings_must_fit_the_set(client, review):  # noqa: F811
    one = ok(new_set(client, review.run_ids, questions=["correctness"]), 201)
    target = items(client, one["id"])[0]["id"]
    assert rate(client, target).status_code == 422  # groundedness is not asked here
    assert rate(client, target, groundedness=None, correctness="maybe").status_code == 422
    assert rate(client, target, groundedness=None, correctness=None).status_code == 422


def test_final_decision_needs_a_disagreement_and_a_note(client, review):  # noqa: F811
    def decide(reviewer="A", note="The policy page settles it", correctness="fail", groundedness=None):
        return rate(client, review.item, reviewer, correctness, groundedness, note=note, final=True)

    ok(rate(client, review.item, "B", "fail"), 201)
    refused = decide()
    assert refused.status_code == 422 and "Rate" in refused.text  # and it does not tell what B said
    ok(rate(client, review.item, "A", "pass"), 201)
    assert decide(note=" ").status_code == 422
    assert decide(correctness=None, groundedness="pass").status_code == 422  # they agree on this one
    assert decide(correctness="unsure").status_code == 422  # that decides nothing
    ok(decide(), 201)
    shown = item(client, review.item)
    assert shown["needs_decision"] == []
    assert [(f["question"], f["verdict"], f["reviewer"]) for f in shown["final"]] == [
        ("correctness", "fail", "A")
    ]
    assert {r["question"]: r["verdict"] for r in shown["own"]}[
        "correctness"
    ] == "pass"  # the own rating stays


# --- overrides


def override(client, result_id, status="pass", reason="The judge missed a synonym", author="A"):  # noqa: F811
    body = {"status": status, "reason": reason, "author": author}
    return client.post(f"/evaluation-results/{result_id}/overrides", json=body)


@pytest.fixture
def failed_run(client):  # noqa: F811
    run = ok(start(client, setup_run(client, tags=["critical"])), 202)["id"]
    execute(run, App(output="wrong"))
    return run


def results_of(client, run, name):  # noqa: F811
    rows = ok(client.get(f"/runs/{run}/cases"))["items"]
    found = [ok(client.get(f"/run-cases/{r['run_case_id']}")) for r in rows]
    return [r for case in found for r in case["results"] if r["name"] == name]


def test_override_keeps_the_score_and_the_gate_ignores_it(client, failed_run):  # noqa: F811
    policy = {
        "name": "p",
        "min_pass_rate": {"judge_correctness": 0.9},
        "max_eval_error_rate": 0,
        "min_coverage": 1,
    }
    policy_id = ok(client.post("/gate-policies", json=policy), 201)["id"]

    def gate():
        return ok(client.post(f"/runs/{failed_run}/gate", json={"policy_id": policy_id}), 201)

    def metric():
        return ok(client.get(f"/runs/{failed_run}"))["summary"]["evaluators"]["judge_correctness"]

    before, plain = gate(), metric()
    assert (plain["overridden"], plain["pass_rate_with_overrides"]) == (0, None)
    for r in results_of(client, failed_run, "judge_correctness"):
        ok(override(client, r["id"]), 201)
    after = gate()
    assert after["passed"] is before["passed"] is False and after["checks"] == before["checks"]
    assert (metric()["overridden"], metric()["pass_rate_with_overrides"], metric()["pass_rate"]) == (
        3,
        1.0,
        0.0,
    )
    shown = results_of(client, failed_run, "judge_correctness")[0]
    assert (shown["status"], shown["score"]) == ("fail", 0.0)
    (kept,) = shown["overrides"]
    assert (kept["status"], kept["reason"], kept["author"]) == ("pass", "The judge missed a synonym", "A")
    assert kept["created_at"]


def test_the_newest_override_counts_and_the_history_stays(client, failed_run):  # noqa: F811
    first = results_of(client, failed_run, "judge_correctness")[0]["id"]
    ok(override(client, first), 201)
    assert override(client, first).status_code == 422  # it says "pass" already
    ok(override(client, first, "fail", "I was wrong"), 201)
    shown = next(r for r in results_of(client, failed_run, "judge_correctness") if r["id"] == first)
    assert [o["status"] for o in shown["overrides"]] == ["fail", "pass"]  # newest first
    metric = ok(client.get(f"/runs/{failed_run}"))["summary"]["evaluators"]["judge_correctness"]
    assert (metric["overridden"], metric["pass_rate_with_overrides"]) == (0, None)  # back to the original


def test_an_override_needs_a_reason_and_a_name(client, failed_run):  # noqa: F811
    first = results_of(client, failed_run, "judge_correctness")[0]["id"]
    assert override(client, first, reason="  ").status_code == 422
    assert override(client, first, author=" ").status_code == 422
    assert override(client, first, status="error").status_code == 422
    assert override(client, first, status="fail").status_code == 422  # nothing would change


def test_a_result_that_does_not_apply_cannot_be_overridden(client):  # noqa: F811
    run = ok(start(client, setup_run(client, evaluators=("tool_path",))), 202)["id"]
    execute(run)
    r = override(client, results_of(client, run, "tool_path")[0]["id"])
    assert r.status_code == 422 and "does not apply" in r.text


# --- who may


def test_archived_project_and_read_only_key_cannot_rate(app, db, project, client, review):  # noqa: F811
    result = results_of(client, review.run_ids[1], "judge_correctness")[0]["id"]
    reader = client_for(app, db, project, "read")
    assert item(reader, review.item)["own"] == []
    assert rate(reader, review.item).status_code == override(reader, result).status_code == 403
    assert new_set(reader, review.run_ids).status_code == 403
    archive_project(db, project.id)
    db.commit()
    assert rate(client, review.item).status_code == override(client, result).status_code == 409
    assert new_set(client, review.run_ids).status_code == 409
    assert item(client, review.item)["own"] == []


def test_every_answered_case_has_a_hash_of_what_is_stored(client, db, review):  # noqa: F811
    rows = db.scalars(select(RunCase)).all()
    assert len(rows) == 6
    for r in rows:
        assert r.answer_hash == answer_hash(
            r.case_pk, r.output, r.response["retrieved"], r.response["tool_calls"]
        )
