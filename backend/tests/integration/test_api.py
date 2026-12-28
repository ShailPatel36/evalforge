import json
import uuid

import pytest
from fastapi.testclient import TestClient
from redis import ConnectionError as RedisDown
from sqlalchemy import select

from evalforge.api.app import create_app
from evalforge.api.deps import get_queue
from evalforge.db import session_factory
from evalforge.evaluators.registry import default_llm
from evalforge.models import Run
from evalforge.projects import archive_project, create_api_key
from evalforge.runs.executor import ExecutorDeps, execute_run
from evalforge.runs.queue import RunQueue
from evalforge.runs.worker import recover_stalled
from evalforge.settings import get_settings
from evalforge.tracing.sdk import Tracer, send_trace
from tests.integration.helpers import make_cases
from tests.integration.test_executor import App

ADMIN = {"Authorization": "Bearer test-admin-key"}


@pytest.fixture
def app(db, redis):
    return create_app()


def client_for(app, db, project, *scopes):
    key = create_api_key(db, project.id, set(scopes))
    db.commit()
    return TestClient(app, headers={"Authorization": f"Bearer {key}"}, raise_server_exceptions=False)


@pytest.fixture
def client(app, db, project):
    return client_for(app, db, project, "read", "write", "ingest")


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def setup_run(client, n=3, evaluators=("normalized_match", "judge_correctness"), tags=()):
    dataset = ok(client.post("/datasets", json={"name": f"d{uuid.uuid4()}"}), 201)
    cases = [c.model_dump(mode="json") | {"tags": list(tags)} for c in make_cases(n)]
    version = ok(
        client.post(f"/datasets/{dataset['id']}/versions", json={"split": "holdout", "cases": cases}), 201
    )
    ok(client.post(f"/dataset-versions/{version['id']}/publish"))
    config = {
        "name": "c",
        "adapter": {"type": "mock"},
        "model": "mock",
        "evaluators": [{"name": e} for e in evaluators],
    }
    config = ok(client.post("/configs", json=config), 201)
    return {"dataset_version_id": version["id"], "config_id": config["id"]}


def start(client, body, key="k"):
    return client.post("/runs", json=body, headers={"Idempotency-Key": key})


def execute(run_id, app=None):
    settings = get_settings()
    app = app or App()
    execute_run(
        uuid.UUID(run_id),
        ExecutorDeps(session_factory(), settings, default_llm(settings, None), lambda spec, s: app),
    )


def test_whole_flow_over_http(client):
    body = setup_run(client, n=12, tags=["critical"])
    good, bad = (ok(start(client, body, k), 202)["id"] for k in ("good", "bad"))
    execute(good)
    execute(bad, App(output="wrong"))

    run = ok(client.get(f"/runs/{good}"))
    assert run["status"] == "completed" and run["progress"]["succeeded"] == 12
    assert run["summary"]["evaluators"]["judge_correctness"]["passed"] == 12

    comparison = ok(client.get("/comparisons", params={"baseline": good, "candidate": bad}))
    regression = comparison["regressions"][0]
    trace = ok(client.get(f"/traces/{regression['candidate_trace_id']}"))
    assert trace["spans"][0]["name"] == "app call"
    detail = ok(client.get(f"/run-cases/{regression['candidate_run_case_id']}"))
    assert (detail["output"], detail["case"]["expected_output"]) == ("wrong", "alpha0 beta0")
    assert detail["results"][0]["evaluator_version"] and detail["results"][0]["rationale"]

    policy = {
        "name": "p",
        "min_pass_rate": {"judge_correctness": 0.9},
        "max_eval_error_rate": 0,
        "min_coverage": 1,
    }
    policy_id = ok(client.post("/gate-policies", json=policy), 201)["id"]
    gate = ok(client.post(f"/runs/{bad}/gate", json={"policy_id": policy_id, "baseline_run_id": good}), 201)
    assert gate["passed"] is False
    assert ok(client.post(f"/runs/{good}/gate", json={"policy_id": policy_id}), 201)["passed"] is True

    report = client.get(f"/runs/{bad}/export", params={"format": "json", "gate_result_id": gate["id"]})
    assert ok(report)["gate"]["passed"] is False and report.json()["comparison"]["paired_cases"] == 12
    csv = client.get(f"/runs/{bad}/export", params={"format": "csv"})
    assert (
        csv.headers["content-type"].startswith("text/csv")
        and "attachment" in csv.headers["content-disposition"]
    )


def test_every_route_needs_a_key(app):
    anonymous = TestClient(app)
    open_routes = {("get", "/health"): 200, ("post", "/session"): 422}  # signing in is how a key is given
    seen = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            url = path
            for part in ("{" + p.split("}")[0] + "}" for p in path.split("{")[1:]):
                url = url.replace(part, str(uuid.uuid4()))
            status = anonymous.request(method.upper(), url).status_code
            assert status == open_routes.get((method, path), 401), (method, path, status)
            seen += 1
    assert seen > 15


def test_ingest_key_can_only_ingest(app, db, project):
    c = client_for(app, db, project, "ingest")
    assert c.get("/datasets").status_code == 403
    assert c.post("/datasets", json={"name": "x"}).status_code == 403


def test_read_key_cannot_write_or_ingest(app, db, project):
    c = client_for(app, db, project, "read")
    assert c.post("/datasets", json={"name": "x"}).status_code == 403
    assert c.post("/traces", json={}).status_code == 403
    assert c.get("/datasets").status_code == 200


def test_project_keys_cannot_manage_projects(client, project):
    assert client.get("/projects").status_code == 403
    assert client.post(f"/projects/{project.id}/api-keys", json={"scopes": ["write"]}).status_code == 403


def test_admin_creates_a_project_and_a_working_key(app):
    admin = TestClient(app, headers=ADMIN)
    p = ok(admin.post("/projects", json={"name": "Shop", "environment": "dev", "app_type": "rag"}), 201)
    key = ok(admin.post(f"/projects/{p['id']}/api-keys", json={"scopes": ["read"]}), 201)["key"]
    assert ok(TestClient(app, headers={"Authorization": f"Bearer {key}"}).get("/datasets"))["items"] == []
    assert [x["id"] for x in ok(admin.get("/projects"))["items"]] == [p["id"]]


def test_admin_names_the_project_it_works_in(app, project):
    admin = TestClient(app, headers=ADMIN)
    assert admin.get("/datasets").status_code == 422
    assert admin.get("/datasets", headers={"X-Project-Id": str(project.id)}).status_code == 200
    assert admin.get("/datasets", headers={"X-Project-Id": str(uuid.uuid4())}).status_code == 404


def test_archived_project_rejects_writes(client, db, project):
    body = setup_run(client)
    archive_project(db, project.id)
    db.commit()
    assert client.post("/datasets", json={"name": "x"}).status_code == 409
    assert start(client, body).status_code == 409
    assert client.get("/datasets").status_code == 200


def test_cursor_pages_cover_all_cases_once(client):
    run_id = ok(start(client, setup_run(client, n=120)), 202)["id"]
    seen, cursor, pages = [], None, 0
    while True:
        page = ok(client.get(f"/runs/{run_id}/cases", params={"cursor": cursor} if cursor else {}))
        seen += [c["case_id"] for c in page["items"]]
        pages, cursor = pages + 1, page["next_cursor"]
        if not cursor:
            break
    assert pages == 3 and len(seen) == len(set(seen)) == 120


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"cursor": "garbage!"}, {"cursor": "WzFd"}])
def test_bad_paging_values_are_rejected(client, params):
    assert client.get("/datasets", params=params).status_code == 422


def test_run_cases_filter_by_status_and_tag_keeps_total(client):
    run_id = ok(start(client, setup_run(client, n=5, tags=["vip"])), 202)["id"]
    page = ok(client.get(f"/runs/{run_id}/cases", params={"status": "succeeded"}))
    assert (page["items"], page["matched"], page["total"]) == ([], 0, 5)
    assert ok(client.get(f"/runs/{run_id}/cases", params={"tag": "vip"}))["matched"] == 5
    assert ok(client.get(f"/runs/{run_id}/cases", params={"tag": "x"}))["matched"] == 0


def test_run_needs_an_idempotency_key(client):
    body = setup_run(client)
    assert client.post("/runs", json=body).status_code == 422
    first, second = start(client, body), start(client, body)
    assert first.json()["id"] == second.json()["id"]
    assert start(client, body | {"limits": {"concurrency": 1}}).status_code == 409


def test_run_is_queued_for_a_worker(client, redis):
    run_id = ok(start(client, setup_run(client)), 202)["id"]
    assert RunQueue(redis).pop(1) == uuid.UUID(run_id)


def test_repeating_a_finished_run_does_not_queue_it_again(client, redis):
    body = setup_run(client)
    run_id = ok(start(client, body), 202)["id"]
    RunQueue(redis).pop(1)
    execute(run_id)
    ok(start(client, body), 202)
    assert not RunQueue(redis).is_waiting(uuid.UUID(run_id))


def test_run_is_kept_when_redis_is_down(app, client, db, redis):
    class Down:
        def push(self, run_id):
            raise RedisDown("no redis")

    body = setup_run(client)
    app.dependency_overrides[get_queue] = Down
    run_id = ok(start(client, body), 202)["id"]
    assert db.scalar(select(Run.status)) == "queued"
    assert recover_stalled(db, RunQueue(redis)) == [uuid.UUID(run_id)]


def test_cancel(client):
    run_id = ok(start(client, setup_run(client)), 202)["id"]
    assert ok(client.post(f"/runs/{run_id}/cancel"))["status"] == "cancelled"


def test_import_preview_reports_errors_and_saves_nothing(client):
    dataset = ok(client.post("/datasets", json={"name": "d"}), 201)
    content = b'{"case_id":"a","input":"hi"}\nbad\n'
    preview = ok(
        client.post(f"/datasets/{dataset['id']}/import-preview", files={"file": ("cases.jsonl", content)})
    )
    assert len(preview["valid"]) == 1 and preview["errors"][0]["row"] == 2
    assert ok(client.get("/datasets", params={"name": "d"}))["items"][0]["versions"] == []


def test_import_preview_needs_a_known_file_type(client):
    dataset = ok(client.post("/datasets", json={"name": "d"}), 201)
    r = client.post(f"/datasets/{dataset['id']}/import-preview", files={"file": ("cases.xlsx", b"x")})
    assert r.status_code == 422


def test_draft_case_and_clone_routes(client):
    dataset = ok(client.post("/datasets", json={"name": "d"}), 201)
    v = ok(client.post(f"/datasets/{dataset['id']}/versions", json={"split": "train", "cases": []}), 201)
    v = ok(client.post(f"/dataset-versions/{v['id']}/cases", json={"case_id": "a", "input": "hi"}), 201)
    assert v["case_count"] == 1
    ok(client.post(f"/dataset-versions/{v['id']}/publish"))
    r = client.post(f"/dataset-versions/{v['id']}/cases", json={"case_id": "b", "input": "hi"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    assert ok(client.post(f"/dataset-versions/{v['id']}/clone"), 201)["number"] == 2


def test_upload_over_10_mb_is_rejected(client):
    assert client.post("/datasets", content=b"x" * (10 * 1024 * 1024 + 1)).status_code == 413


def test_body_without_a_length_is_rejected(client):
    assert client.post("/datasets", content=iter([b"{}"])).status_code == 411


def test_unexpected_error_hides_details(app, client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("evalforge.api.routes.datasets.create_dataset", boom)
    r = client.post("/datasets", json={"name": "x"})
    assert r.status_code == 500 and "secret detail" not in r.text
    assert r.json()["error"]["request_id"] == r.headers["x-request-id"]


def test_validation_error_names_the_field_without_repeating_the_value(client):
    r = client.post("/datasets", json={"name": 5, "password": "hunter2"})
    assert r.status_code == 422 and "hunter2" not in r.text
    assert "name" in {d["field"] for d in r.json()["error"]["details"]}


def test_text_postgres_cannot_store_is_a_client_error(client):
    assert client.post("/datasets", content=json.dumps({"name": "a\x00b"})).status_code == 422


def test_unknown_route_uses_the_same_error_shape(client):
    assert client.get("/nope").json()["error"]["code"] == "not_found"


def test_sdk_sends_a_trace_once(client):
    t = Tracer("chat")
    with t.span("search", "retrieval") as s:
        s.set("q", "ana@example.com")
    trace = t.to_trace()
    first, second = send_trace(client, trace), send_trace(client, trace)
    assert first["created"] is True and second == {"id": first["id"], "created": False}
    stored = ok(client.get(f"/traces/{first['id']}"))
    assert "ana@example.com" not in json.dumps(stored)
    assert stored["spans"][0]["name"] == "search"


def test_health_reports_the_queue(client, app):
    assert ok(TestClient(app).get("/health")) == {
        "status": "ok",
        "database": True,
        "redis": True,
        "queue_depth": 0,
    }
