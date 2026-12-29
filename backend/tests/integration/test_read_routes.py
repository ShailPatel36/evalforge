"""List and read routes that the dashboard needs."""

import uuid
from datetime import UTC, datetime, timedelta

from evalforge.adapters.base import AdapterError
from evalforge.settings import get_settings
from tests.integration.helpers import make_cases
from tests.integration.test_api import app, client, execute, ok, setup_run, start  # noqa: F401
from tests.integration.test_executor import App

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def config(name="c", **extra):
    return {
        "name": name,
        "adapter": {"type": "mock"},
        "model": "mock",
        "evaluators": [{"name": "exact_match"}],
    } | extra


def policy(name="p", errors=0.02):
    return {"name": name, "min_pass_rate": {}, "max_eval_error_rate": errors, "min_coverage": 0}


def walk(client, path, **params):  # noqa: F811
    items, cursor = [], None
    while True:
        page = ok(client.get(path, params=params | ({"cursor": cursor} if cursor else {})))
        items += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return items


def draft(client, cases):  # noqa: F811
    dataset = ok(client.post("/datasets", json={"name": "support"}), 201)
    body = {"split": "holdout", "cases": [c.model_dump(mode="json") for c in cases]}
    return ok(client.post(f"/datasets/{dataset['id']}/versions", json=body), 201)


def test_newest_first_paging_visits_every_row_once(client):  # noqa: F811
    made = [ok(client.post("/configs", json=config(f"c{i}")), 201)["id"] for i in range(7)]
    seen = walk(client, "/configs", limit=3)
    assert [c["id"] for c in seen] == made[::-1]
    assert seen[0]["created_at"] > seen[-1]["created_at"]


def test_newest_first_paging_survives_equal_times(client):  # noqa: F811
    for i in range(5):
        trace = {
            "trace_id": f"t{i}",
            "name": "n",
            "started_at": NOW.isoformat(),
            "duration_ms": 1,
            "status": "ok",
        }
        ok(client.post("/traces", json=trace), 201)
    ids = [t["trace_id"] for t in walk(client, "/traces", limit=2)]
    assert sorted(ids) == [f"t{i}" for i in range(5)]


def test_configs_and_policies_filter_by_name_and_open_by_id(client):  # noqa: F811
    first = ok(client.post("/configs", json=config()), 201)
    second = ok(client.post("/configs", json=config(model="other")), 201)
    ok(client.post("/configs", json=config("different")), 201)
    assert [c["version"] for c in walk(client, "/configs", name="c")] == [2, 1]
    assert ok(client.get(f"/configs/{first['id']}"))["body"]["model"] == "mock"
    assert ok(client.get(f"/configs/{second['id']}"))["body"]["model"] == "other"

    rule = ok(client.post("/gate-policies", json=policy()), 201)
    ok(client.post("/gate-policies", json=policy(errors=0.5)), 201)
    ok(client.post("/gate-policies", json=policy("strict")), 201)
    assert [p["version"] for p in walk(client, "/gate-policies", name="p")] == [2, 1]
    assert ok(client.get(f"/gate-policies/{rule['id']}"))["body"]["max_eval_error_rate"] == 0.02


def test_version_cases_filter_keeps_the_total(client):  # noqa: F811
    cases = make_cases(10)
    cases[3].tags = ["critical"]
    version = draft(client, cases)
    page = ok(client.get(f"/dataset-versions/{version['id']}/cases", params={"tag": "critical"}))
    assert (page["matched"], page["total"]) == (1, 10)
    assert page["items"] == [cases[3].model_dump(mode="json")]
    everything = walk(client, f"/dataset-versions/{version['id']}/cases", limit=4)
    assert sorted(c["case_id"] for c in everything) == sorted(c.case_id for c in cases)


def test_version_page_names_its_dataset(client):  # noqa: F811
    version = draft(client, make_cases(2))
    assert ok(client.get(f"/dataset-versions/{version['id']}")) == version | {"dataset_name": "support"}


def test_evaluator_catalogue_matches_the_registry(client):  # noqa: F811
    catalogue = ok(client.get("/evaluators"))
    kinds = [e["kind"] for e in catalogue]
    assert (kinds.count("rule"), kinds.count("judge")) == (16, 5)
    assert all(e["description"] and e["params_schema"]["type"] == "object" for e in catalogue)
    regex = next(e for e in catalogue if e["name"] == "regex")
    assert regex["params_schema"]["required"] == ["pattern"]
    # Every name offered is one a config accepts.
    judges = [{"name": e["name"]} for e in catalogue if e["kind"] == "judge"]
    ok(client.post("/configs", json=config(evaluators=judges)), 201)


def test_catalogue_says_custom(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "evaluator_allowlist", ["demo.custom_evaluators:NoPromises"])
    (custom,) = [e for e in ok(client.get("/evaluators")) if e["kind"] == "custom"]
    assert custom["name"] == "no_promises" and custom["description"]
    chosen = [{"name": "no_promises", "params": {"phrases": ["for life"]}}]
    ok(client.post("/configs", json=config(evaluators=chosen)), 201)
    # The API has no way to add one: a target in a config is just an unknown name.
    asked = [{"name": "os:system"}]
    assert client.post("/configs", json=config(evaluators=asked)).status_code == 422


def test_trace_list_filters_and_leaves_out_input_and_output(client):  # noqa: F811
    for i, status in enumerate(["ok", "error", "ok"]):
        trace = {
            "trace_id": f"t{i}",
            "name": "answer",
            "started_at": (NOW + timedelta(hours=i)).isoformat(),
            "duration_ms": 5,
            "status": status,
            "input": "private question",
            "output": "private answer",
        }
        ok(client.post("/traces", json=trace), 201)
    r = client.get("/traces")
    assert [t["trace_id"] for t in ok(r)["items"]] == ["t2", "t1", "t0"] and "private" not in r.text
    assert [t["trace_id"] for t in walk(client, "/traces", status="error")] == ["t1"]
    since = (NOW + timedelta(hours=1)).isoformat()
    assert [t["trace_id"] for t in walk(client, "/traces", since=since)] == ["t2", "t1"]
    assert client.get("/traces", params={"since": "2026-12-01T00:00:00"}).status_code == 422  # which zone?


def test_missing_ids_are_404(client):  # noqa: F811
    for path in ("configs", "gate-policies", "dataset-versions"):
        assert client.get(f"/{path}/{uuid.uuid4()}").status_code == 404


def test_cause_filter_matches_the_summary(client):  # noqa: F811
    run_id = ok(start(client, setup_run(client, n=6)), 202)["id"]

    class Mixed(App):
        def invoke(self, case, timeout_s):
            if case.case_id == "c000":  # by name: cases run side by side, so any of them may be asked first
                raise AdapterError("app_error", "broken")
            reply = super().invoke(case, timeout_s)
            return reply.model_copy(update={"output": "wrong"}) if case.case_id in ("c001", "c002") else reply

    execute(run_id, Mixed())
    summary = ok(client.get(f"/runs/{run_id}"))["summary"]
    assert summary["causes"] == {"app_failed": 1, "not_known": 2} and summary["failed_cases"] == 3
    for cause, n in summary["causes"].items():
        page = ok(client.get(f"/runs/{run_id}/cases", params={"cause": cause, "limit": 1}))
        assert (page["matched"], page["total"]) == (n, 6)
        assert all(cause in row["causes"] for row in page["items"])
        detail = ok(client.get(f"/run-cases/{page['items'][0]['run_case_id']}"))
        assert cause in [c["kind"] for c in detail["causes"]] and all(c["reason"] for c in detail["causes"])
    none = ok(client.get(f"/runs/{run_id}/cases", params={"cause": "retrieval_miss"}))
    assert (none["matched"], none["items"]) == (0, [])
    assert client.get(f"/runs/{run_id}/cases", params={"cause": "bad luck"}).status_code == 422
