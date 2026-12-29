import uuid

import pytest

from evalforge.projects import create_project
from tests.integration.test_api import app, client, client_for, execute, ok, setup_run, start  # noqa: F401

POLICY = {"name": "p", "min_pass_rate": {}, "max_eval_error_rate": 1, "min_coverage": 0}

PROPOSAL = {
    "trace_id": "{trace}",
    "dataset_id": "{dataset}",
    "case": {"case_id": "z", "input": "z"},
    "proposed_by": "A",
}


@pytest.fixture
def theirs(client):  # noqa: F811
    """One of everything, owned by the first project."""
    body = setup_run(client)
    run_id = ok(start(client, body), 202)["id"]
    execute(run_id)
    case = ok(client.get(f"/runs/{run_id}/cases"))["items"][0]
    policy = ok(client.post("/gate-policies", json=POLICY), 201)["id"]
    result = ok(client.get(f"/run-cases/{case['run_case_id']}"))["results"][0]["id"]
    review = {"name": "r", "questions": ["correctness"], "reviewers": ["A"], "run_ids": [run_id]}
    review_set = ok(client.post("/review-sets", json=review), 201)["id"]
    dataset = ok(client.get("/datasets"))["items"][0]["id"]
    proposal = fill(PROPOSAL, {"trace": case["trace_id"], "dataset": dataset})
    return {
        "proposal": ok(client.post("/case-proposals", json=proposal), 201)["id"],
        "result": result,
        "set": review_set,
        "item": ok(client.get(f"/review-sets/{review_set}/items?reviewer=A"))[0]["id"],
        "gate": ok(client.post(f"/runs/{run_id}/gate", json={"policy_id": policy}), 201)["id"],
        "dataset": dataset,
        "version": body["dataset_version_id"],
        "config": body["config_id"],
        "run": run_id,
        "case": case["run_case_id"],
        "trace": case["trace_id"],
        "policy": policy,
    }


@pytest.fixture
def intruder(app, db, client):  # noqa: F811
    return client_for(app, db, create_project(db, "Other", "dev", "llm"), "read", "write", "ingest")


REQUESTS = [
    ("GET", "/runs/{run}", None),
    ("GET", "/runs/{run}/cases", None),
    ("GET", "/runs/{run}/export?format=json", None),
    ("GET", "/run-cases/{case}", None),
    ("GET", "/traces/{trace}", None),
    ("GET", "/comparisons?baseline={run}&candidate={run}", None),
    ("GET", "/runs/{run}/gate-results", None),
    ("GET", "/gate-results/{gate}", None),
    ("GET", "/configs/{config}", None),
    ("GET", "/gate-policies/{policy}", None),
    ("GET", "/dataset-versions/{version}", None),
    ("GET", "/dataset-versions/{version}/cases", None),
    ("POST", "/runs/{run}/cancel", None),
    ("POST", "/runs/{run}/gate", {"policy_id": "{policy}"}),
    ("POST", "/datasets/{dataset}/versions", {"split": "train", "cases": []}),
    ("POST", "/dataset-versions/{version}/cases", {"case_id": "z", "input": "z"}),
    ("POST", "/dataset-versions/{version}/publish", None),
    ("POST", "/dataset-versions/{version}/clone", None),
    ("GET", "/review-sets/{set}", None),
    ("GET", "/review-sets/{set}/agreement", None),
    ("POST", "/review-sets/{set}/finish", None),
    ("GET", "/review-sets/{set}/items?reviewer=A", None),
    ("GET", "/review-items/{item}?reviewer=A", None),
    ("POST", "/review-items/{item}/ratings", {"reviewer": "A", "answers": {"correctness": "pass"}}),
    ("POST", "/evaluation-results/{result}/overrides", {"status": "pass", "reason": "r", "author": "A"}),
    (
        "POST",
        "/review-sets",
        {"name": "x", "questions": ["correctness"], "reviewers": ["A"], "run_ids": ["{run}"]},
    ),
    ("GET", "/traces/{trace}/case-draft", None),
    ("POST", "/case-proposals", PROPOSAL),
    ("GET", "/case-proposals/{proposal}", None),
    ("POST", "/case-proposals/{proposal}/approve", {"version_id": "{version}", "decided_by": "A"}),
    ("POST", "/case-proposals/{proposal}/reject", {"decided_by": "A", "decision_note": "n"}),
    ("POST", "/runs", {"dataset_version_id": "{version}", "config_id": "{config}"}),
]


def fill(value, ids):
    if isinstance(value, dict):
        return {k: fill(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, ids) for v in value]
    return value.format(**ids) if isinstance(value, str) else value


def test_other_project_gets_404(intruder, theirs):
    for method, path, body in REQUESTS:
        body = fill(body, theirs)
        r = intruder.request(method, path.format(**theirs), json=body, headers={"Idempotency-Key": "x"})
        assert r.status_code == 404, (method, path, r.status_code)
    files = {"file": ("a.jsonl", b"{}")}
    assert intruder.post(f"/datasets/{theirs['dataset']}/import-preview", files=files).status_code == 404


def test_lists_show_only_the_callers_rows(intruder, theirs):
    for path in (
        "/datasets",
        "/runs",
        "/configs",
        "/gate-policies",
        "/traces",
        "/review-sets",
        "/case-proposals",
    ):
        assert ok(intruder.get(path))["items"] == [], path


def test_project_header_cannot_switch_a_project_key(intruder, project):
    assert intruder.get("/datasets", headers={"X-Project-Id": str(project.id)}).status_code == 404


def test_foreign_policy_and_baseline_are_not_found(app, db, intruder, theirs):  # noqa: F811
    mine = ok(start(intruder, setup_run(intruder)), 202)["id"]
    own_policy = ok(intruder.post("/gate-policies", json=POLICY), 201)["id"]
    for body in (
        {"policy_id": theirs["policy"]},
        {"policy_id": own_policy, "baseline_run_id": theirs["run"]},
        {"policy_id": str(uuid.uuid4())},
    ):
        assert intruder.post(f"/runs/{mine}/gate", json=body).status_code == 404


def test_a_proposal_cannot_mix_two_projects(intruder, theirs):
    dataset = ok(intruder.post("/datasets", json={"name": "mine"}), 201)["id"]
    mixed = fill(PROPOSAL, theirs | {"dataset": dataset})
    assert intruder.post("/case-proposals", json=mixed).status_code == 404
