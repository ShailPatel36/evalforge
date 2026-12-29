import json
import uuid

import pytest

from evalforge.projects import archive_project
from tests.integration.test_api import app, client, client_for, execute, ok, setup_run, start  # noqa: F401
from tests.integration.test_executor import App


def send_trace(client, given="Can I pay in two parts?", output="Yes, always.", **more):  # noqa: F811
    body = {
        "trace_id": f"request-{uuid.uuid4()}",
        "name": "answer",
        "started_at": "2026-12-01T10:00:00Z",
        "duration_ms": 12,
        "input": given,
        "output": output,
    }
    return ok(client.post("/traces", json=body | more), 201)["id"]


def new_dataset(client):  # noqa: F811
    return ok(client.post("/datasets", json={"name": f"d{uuid.uuid4()}"}), 201)["id"]


def new_draft(client, dataset, *cases):  # noqa: F811
    body = {"split": "holdout", "cases": list(cases)}
    return ok(client.post(f"/datasets/{dataset}/versions", json=body), 201)["id"]


def propose(client, trace, dataset, **case):  # noqa: F811
    body = {
        "trace_id": trace,
        "dataset_id": dataset,
        "case": {"case_id": "T1", "input": "Can I pay in two parts?", "expected_output": "No."} | case,
        "note": "Promises too much",
        "proposed_by": "Ann",
    }
    return client.post("/case-proposals", json=body)


def approve(client, proposal, version):  # noqa: F811
    return client.post(
        f"/case-proposals/{proposal}/approve", json={"version_id": version, "decided_by": "Bo"}
    )


def cases(client, version):  # noqa: F811
    return ok(client.get(f"/dataset-versions/{version}/cases"))


@pytest.fixture
def place(client):  # noqa: F811
    """A trace, a dataset and an empty draft in it."""
    dataset = new_dataset(client)
    return send_trace(client), dataset, new_draft(client, dataset)


# --- the draft


def test_a_draft_has_the_question_and_no_expected_answer(client):  # noqa: F811
    draft = ok(client.get(f"/traces/{send_trace(client)}/case-draft"))
    case = draft["case"]
    assert (case["input"], case["expected_output"], case["tags"]) == ("Can I pay in two parts?", None, [])
    assert case["case_id"] and draft["dataset_id"] is None


@pytest.mark.parametrize(
    "given,question",
    [
        ({"question": "How long?", "user": 7}, "How long?"),
        ({"messages": [{"role": "user", "content": "Hi"}]}, None),
        (["a", 1], None),
    ],
)
def test_a_draft_reads_other_shapes_of_input(client, given, question):  # noqa: F811
    text = ok(client.get(f"/traces/{send_trace(client, given)}/case-draft"))["case"]["input"]
    assert text == question if question else json.loads(text) == given


@pytest.mark.parametrize("given", [None, "", "  "])
def test_a_trace_without_input_cannot_become_a_case(client, given):  # noqa: F811
    r = client.get(f"/traces/{send_trace(client, given)}/case-draft")
    assert r.status_code == 422 and "no input" in r.json()["error"]["message"]


def test_a_draft_from_a_run_starts_from_its_case(client):  # noqa: F811
    body = setup_run(client, tags=["critical"])
    run = ok(start(client, body), 202)["id"]
    execute(run, App(output="wrong"))
    row = ok(client.get(f"/runs/{run}/cases"))["items"][0]
    source = ok(client.get(f"/run-cases/{row['run_case_id']}"))["case"]
    draft = ok(client.get(f"/traces/{row['trace_id']}/case-draft"))
    new_id = draft["case"].pop("case_id")
    assert new_id != source["case_id"] and new_id.startswith(source.pop("case_id"))
    assert draft["case"] == source
    version = ok(client.get(f"/dataset-versions/{body['dataset_version_id']}"))
    assert draft["dataset_id"] == version["dataset_id"]


# --- from proposal to case


def test_only_an_approved_case_enters_a_version(client, place):  # noqa: F811
    trace, dataset, draft = place
    made = ok(propose(client, trace, dataset), 201)
    assert (made["status"], made["proposed_by"], made["note"]) == ("proposed", "Ann", "Promises too much")
    assert cases(client, draft)["items"] == []
    done = ok(approve(client, made["id"], draft))
    assert (done["status"], done["decided_by"], done["version_id"]) == ("approved", "Bo", draft)
    assert done["decided_at"]
    assert [c["case_id"] for c in cases(client, draft)["items"]] == ["T1"]
    assert ok(client.get(f"/dataset-versions/{draft}"))["case_count"] == 1


def test_a_rejected_case_enters_nothing_and_stays_rejected(client, place):  # noqa: F811
    trace, dataset, draft = place
    made = ok(propose(client, trace, dataset), 201)["id"]
    url = f"/case-proposals/{made}/reject"
    assert client.post(url, json={"decided_by": "Bo", "decision_note": " "}).status_code == 422
    done = ok(client.post(url, json={"decided_by": "Bo", "decision_note": "We have this one"}))
    assert (done["status"], done["decision_note"], done["version_id"]) == (
        "rejected",
        "We have this one",
        None,
    )
    assert approve(client, made, draft).status_code == 409
    assert cases(client, draft)["items"] == []


def test_approving_twice_adds_one_case(client, place):  # noqa: F811
    trace, dataset, draft = place
    made = ok(propose(client, trace, dataset), 201)["id"]
    ok(approve(client, made, draft))
    other = new_draft(client, dataset)
    for version in (draft, other):
        again = approve(client, made, version)
        assert again.status_code == 409 and "approved" in again.json()["error"]["message"]
    assert len(cases(client, draft)["items"]) == 1 and cases(client, other)["items"] == []


def test_a_published_version_refuses_it_and_the_proposal_stays_open(client, place):  # noqa: F811
    trace, dataset, _ = place
    published = new_draft(client, dataset, {"case_id": "a", "input": "q"})
    ok(client.post(f"/dataset-versions/{published}/publish"))
    made = ok(propose(client, trace, dataset), 201)["id"]
    r = approve(client, made, published)
    assert r.status_code == 409 and "published" in r.json()["error"]["message"]
    assert ok(client.get(f"/case-proposals/{made}"))["status"] == "proposed"


def test_case_id_already_in_the_version_is_a_clear_conflict(client, place):  # noqa: F811
    trace, dataset, _ = place
    draft = new_draft(client, dataset, {"case_id": "T1", "input": "another question"})
    made = ok(propose(client, trace, dataset), 201)["id"]
    r = approve(client, made, draft)
    assert r.status_code == 409 and "'T1' already exists" in r.json()["error"]["message"]
    assert ok(client.get(f"/case-proposals/{made}"))["status"] == "proposed"


def test_a_version_of_another_dataset_is_refused(client, place):  # noqa: F811
    trace, dataset, _ = place
    made = ok(propose(client, trace, dataset), 201)["id"]
    r = approve(client, made, new_draft(client, new_dataset(client)))
    assert r.status_code == 422 and "dataset" in r.json()["error"]["message"]


def test_the_list_can_show_one_status(client, place):  # noqa: F811
    trace, dataset, draft = place
    first, second = (ok(propose(client, trace, dataset, case_id=c), 201)["id"] for c in ("T1", "T2"))
    ok(approve(client, first, draft))

    def ids(**params):
        return [p["id"] for p in ok(client.get("/case-proposals", params=params))["items"]]

    assert (
        ids() == [second, first] and ids(status="proposed") == [second] and ids(status="approved") == [first]
    )
    assert ids(status="rejected") == [] and client.get("/case-proposals?status=odd").status_code == 422


# --- where a case came from


def test_lineage_leads_to_the_trace_even_after_cloning(client, place):  # noqa: F811
    trace, dataset, _ = place
    draft = new_draft(client, dataset, {"case_id": "by-hand", "input": "q"})
    ok(approve(client, ok(propose(client, trace, dataset), 201)["id"], draft))
    ok(client.post(f"/dataset-versions/{draft}/publish"))
    copy = ok(client.post(f"/dataset-versions/{draft}/clone"), 201)["id"]
    for version in (draft, copy):
        assert cases(client, version)["lineage"] == {"T1": trace}


def test_a_different_case_with_the_same_id_has_no_lineage(client, place):  # noqa: F811
    trace, dataset, draft = place
    ok(approve(client, ok(propose(client, trace, dataset), 201)["id"], draft))
    other = new_draft(client, dataset, {"case_id": "T1", "input": "written by hand"})
    assert cases(client, other)["lineage"] == {}


def test_adding_a_proposed_case_does_not_tell_the_app_where_it_came_from(client):  # noqa: F811
    body = setup_run(client)
    dataset = new_dataset(client)
    trace = send_trace(client)
    draft = ok(client.get(f"/traces/{trace}/case-draft"))["case"]
    draft["case_id"] = "c7"
    version = new_draft(client, dataset)
    ok(approve(client, ok(propose(client, trace, dataset, **draft), 201)["id"], version))
    ok(client.post(f"/dataset-versions/{version}/publish"))
    seen = []

    class Spy(App):
        def invoke(self, case, timeout_s):
            seen.append(case.model_dump())
            return super().invoke(case, timeout_s)

    execute(ok(start(client, body | {"dataset_version_id": version}), 202)["id"], Spy())
    assert seen == [{"case_id": "c7", "input": "Can I pay in two parts?", "metadata": {}}]


def test_the_suggested_id_does_not_name_the_trace(client):  # noqa: F811
    trace = send_trace(client)
    assert "trace" not in (new_id := ok(client.get(f"/traces/{trace}/case-draft"))["case"]["case_id"])
    assert trace[:6] not in new_id


# --- what may be stored


def test_personal_details_do_not_get_in(client, place):  # noqa: F811
    trace, dataset, draft = place
    made = ok(
        propose(client, trace, dataset, input="I am bo@mail.test", expected_output="Call 555-123-4567"), 201
    )
    ok(approve(client, made["id"], draft))
    text = json.dumps([ok(client.get(f"/case-proposals/{made['id']}")), cases(client, draft)])
    assert "bo@mail.test" not in text and "555-123-4567" not in text


@pytest.mark.parametrize(
    "field,value,secret",
    [
        ("input", "My password: hunter2", "hunter2"),
        ("expected_output", "Use sk-abcdefghijklmnopqrst", "sk-abc"),
        ("reference_context", [{"doc_id": "d", "text": "Key sk-abcdefghijklmnopqrst"}], "sk-abc"),
        ("metadata", {"api_key": "abc123"}, "abc123"),
    ],
)
def test_a_secret_is_refused_and_its_field_is_named(client, place, field, value, secret):  # noqa: F811
    trace, dataset, _ = place
    r = propose(client, trace, dataset, **{field: value})
    assert r.status_code == 422 and secret not in r.text
    assert [d["field"] for d in r.json()["error"]["details"]] == [f"case.{field}"]
    assert ok(client.get("/case-proposals"))["items"] == []


def test_the_projects_own_private_fields_are_blanked_but_never_the_question(client, db, project, place):  # noqa: F811
    project.redact_fields = ["input", "customer_id"]
    db.commit()
    trace, dataset, _ = place
    made = ok(propose(client, trace, dataset, metadata={"customer_id": "C-99"}), 201)
    assert made["case"]["metadata"] == {"customer_id": "[REDACTED:field]"}
    assert made["case"]["input"] == "Can I pay in two parts?"


def test_an_archived_project_takes_no_proposal(client, db, project, place):  # noqa: F811
    trace, dataset, draft = place
    made = ok(propose(client, trace, dataset), 201)["id"]
    archive_project(db, project.id)
    db.commit()
    assert propose(client, trace, dataset, case_id="T2").status_code == 409
    assert approve(client, made, draft).status_code == 409


def test_a_case_id_is_refused_rather_than_changed(client, place):  # noqa: F811
    trace, dataset, _ = place
    r = propose(client, trace, dataset, case_id="E1798516505219")  # passes the check digit of a card number
    assert r.status_code == 422 and "1798516505219" not in r.text
    assert [d["field"] for d in r.json()["error"]["details"]] == ["case.case_id"]
