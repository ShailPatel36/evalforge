import pytest
from sqlalchemy import event, func, update

from evalforge.adapters.base import AdapterError
from evalforge.api.routes import runs
from evalforge.db import get_engine
from evalforge.models import Run
from tests.integration.test_api import app, client, execute, ok, setup_run, start  # noqa: F401
from tests.integration.test_executor import App
from tests.integration.test_isolation import POLICY


class Mixed(App):
    """c000 fails outright, c001 answers wrongly, the rest answer correctly."""

    def invoke(self, case, timeout_s):
        if case.case_id == "c000":
            raise AdapterError("bad_response", "broken")
        good = super().invoke(case, timeout_s)
        return good.model_copy(update={"output": "wrong"}) if case.case_id == "c001" else good


@pytest.fixture
def body(client):  # noqa: F811
    return setup_run(client, n=6, tags=["critical"])


@pytest.fixture
def mixed(client, body):  # noqa: F811
    run_id = ok(start(client, body), 202)["id"]
    execute(run_id, Mixed())
    return run_id


def test_list_numbers_match_the_run_page(client, mixed):  # noqa: F811
    row = ok(client.get("/runs"))["items"][0]
    run = ok(client.get(f"/runs/{mixed}"))
    for name, metric in run["summary"]["evaluators"].items():
        expected = {"passed": metric["passed"], "scored": metric["passed"] + metric["failed"]}
        assert row["evaluators"][name] == expected
    assert row["evaluators"]["judge_correctness"] == {"passed": 4, "scored": 5}
    assert row["progress"] == run["progress"]
    assert row["dataset"]["name"] == run["provenance"]["dataset"]["name"]
    assert (row["dataset"]["version"], row["config"]) == (1, {"name": "c", "version": 1})
    assert (row["status"], row["simulated"], row["gate"]) == ("completed", run["summary"]["simulated"], None)


def test_waiting_run_lists_its_evaluators_with_nothing_scored(client, body):  # noqa: F811
    ok(start(client, body), 202)
    row = ok(client.get("/runs"))["items"][0]
    assert row["evaluators"]["judge_correctness"] == {"passed": 0, "scored": 0}
    assert (row["status"], row["progress"]["pending"], row["simulated"]) == ("queued", 6, False)


def test_list_is_newest_first_and_filters(client, body, mixed):  # noqa: F811
    second = ok(start(client, body, "second"), 202)["id"]
    other = ok(start(client, setup_run(client), "other"), 202)["id"]
    ids = lambda **p: [r["id"] for r in ok(client.get("/runs", params=p))["items"]]  # noqa: E731
    assert ids() == [other, second, mixed]
    assert ids(status="completed") == [mixed]
    assert ids(dataset_version_id=body["dataset_version_id"]) == [second, mixed]
    page = ok(client.get("/runs", params={"limit": 2}))
    assert ids(limit=2, cursor=page["next_cursor"]) == [mixed]


def test_list_uses_a_fixed_number_of_queries(client, body, mixed):  # noqa: F811
    def count():
        seen = []
        listen = lambda *args: seen.append(args[2])  # noqa: E731
        event.listen(get_engine(), "before_cursor_execute", listen)
        ok(client.get("/runs"))
        event.remove(get_engine(), "before_cursor_execute", listen)
        return len(seen)

    one = count()
    for i in range(12):
        ok(start(client, body, f"more{i}"), 202)
    assert count() == one


def test_result_filter(client, mixed):  # noqa: F811
    def cases(**params):
        page = ok(client.get(f"/runs/{mixed}/cases", params=params))
        assert page["total"] == 6
        assert page["matched"] == len(page["items"])
        return [c["case_id"] for c in page["items"]]

    assert cases(evaluator="judge_correctness", result="fail") == ["c001"]
    assert cases(evaluator="judge_correctness", result="pass") == ["c002", "c003", "c004", "c005"]
    assert cases(evaluator="judge_correctness", result="missing") == ["c000"]  # the app failed
    assert cases(evaluator="judge_correctness", result="error") == []
    assert cases(evaluator="judge_correctness", result="fail", tag="nope") == []


def test_result_filter_needs_a_known_evaluator_and_a_result(client, mixed):  # noqa: F811
    url = f"/runs/{mixed}/cases"
    for params in (
        {"evaluator": "judge_correctness"},
        {"result": "fail"},
        {"evaluator": "judge_corectness", "result": "missing"},  # a typo must not look like missing data
    ):
        assert client.get(url, params=params).status_code == 422, params


def test_tag_summary(client, body, mixed):  # noqa: F811
    summary = ok(client.get(f"/runs/{mixed}", params={"tag": "critical"}))["summary"]
    assert (summary["cases_total"], summary["dataset_cases"]) == (6, 6)


def test_unknown_tag_gives_an_empty_summary_not_zero_rates(client, mixed):  # noqa: F811
    summary = ok(client.get(f"/runs/{mixed}", params={"tag": "nope"}))["summary"]
    metric = summary["evaluators"]["judge_correctness"]
    assert (summary["cases_total"], summary["dataset_cases"]) == (0, 6)
    assert metric["pass_rate"] is metric["coverage"] is summary["p95_ms"] is summary["app_cost_usd"] is None


def test_gate_history_keeps_every_decision(client, body):  # noqa: F811
    run_id = ok(start(client, body), 202)["id"]
    execute(run_id)
    # A critical tag that no case has must block, so this policy fails on a perfect run.
    unmet = ok(client.post("/gate-policies", json=POLICY | {"critical_tag": "typo"}), 201)["id"]
    met = ok(client.post("/gate-policies", json=POLICY), 201)["id"]
    first = ok(client.post(f"/runs/{run_id}/gate", json={"policy_id": unmet}), 201)
    assert ok(client.get("/runs"))["items"][0]["gate"] == "fail"
    second = ok(client.post(f"/runs/{run_id}/gate", json={"policy_id": met}), 201)
    assert ok(client.get("/runs"))["items"][0]["gate"] == "pass"
    history = ok(client.get(f"/runs/{run_id}/gate-results"))["items"]
    assert [g["id"] for g in history] == [second["id"], first["id"]]
    assert ok(client.get(f"/gate-results/{first['id']}")) == first


def test_a_running_run_says_when_it_has_been_asked_to_stop(client, body, db):  # noqa: F811
    run_id = ok(start(client, body), 202)["id"]
    db.execute(update(Run).values(status="running", heartbeat_at=func.now()))
    db.commit()
    assert ok(client.get(f"/runs/{run_id}"))["cancel_requested"] is False
    assert ok(client.post(f"/runs/{run_id}/cancel"))["cancel_requested"] is True
    run = ok(client.get(f"/runs/{run_id}"))
    assert (run["status"], run["cancel_requested"]) == ("running", True)


def test_a_final_status_never_comes_with_older_totals(client, body, monkeypatch):  # noqa: F811
    """The page stops asking once a run has ended, so that reply must hold the final numbers."""
    run_id = ok(start(client, body), 202)["id"]
    real = runs.load_run_view

    def run_ends_just_after(*args, **kwargs):
        view = real(*args, **kwargs)
        execute(run_id, Mixed())
        return view

    monkeypatch.setattr(runs, "load_run_view", run_ends_just_after)
    first = ok(client.get(f"/runs/{run_id}"))
    assert first["summary"]["succeeded"] == 0
    assert first["status"] == "queued"
    monkeypatch.undo()
    assert ok(client.get(f"/runs/{run_id}"))["summary"]["succeeded"] == 5
