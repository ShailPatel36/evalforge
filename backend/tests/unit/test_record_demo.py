"""Saving a local project as the public demo. A stand-in plays the API, so no stack is needed."""

import json
import sys
from pathlib import Path

import httpx
import pytest

DEMO = Path(__file__).parents[3] / "demo"
sys.path.insert(0, str(DEMO))
import record_demo  # noqa: E402

KEY = "ef_" + "k" * 32
RUN = {"id": "r1", "dataset_version_id": "v1", "config_id": "c1", "status": "completed"}


class FakeApi:
    """One project with one run of three cases. Lists come in pages of two."""

    def __init__(self):
        self.sent = []
        self.output = "Points expire after 12 months."
        self.reviewers = []
        self.overrides = []
        self.runs = [RUN]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, query = request.url.path, request.url.params
        self.sent.append((request.method, path))
        if request.method == "POST":
            if path.endswith("revoke"):
                return httpx.Response(200, json={"id": "k1"})
            self.key_name = json.loads(request.content)["name"]
            return httpx.Response(201, json={"key": KEY})  # the API gives no ID here
        if path in ("/projects/proj", "/projects/proj/api-keys") and KEY in request.headers["Authorization"]:
            return httpx.Response(403)  # only the admin key may ask
        rows = {
            "/runs": self.runs,
            "/projects/proj/api-keys": [
                {"id": "k0", "name": "someone's"},
                {"id": "k2", "name": "other"},
                {"id": "k1", "name": getattr(self, "key_name", "")},
            ],
            "/runs/r2/cases": [],
            "/runs/r2/gate-results": [],
            "/runs/r1/cases": [
                {"run_case_id": f"rc{n}", "case_id": f"S{n}", "trace_id": f"t{n}", "tags": []}
                for n in range(3)
            ],
            "/runs/r1/gate-results": [],
            "/traces": [{"id": f"t{n}", "status": "ok"} for n in range(5)],
            "/datasets": [
                {"id": "d1", "name": "support", "versions": [{"id": "v1"}]},
                {"id": "d2", "name": "private", "versions": [{"id": "v9"}]},
            ],
            "/dataset-versions/v1/cases": [{"case_id": f"S{n}", "tags": []} for n in range(3)],
            "/configs": [{"id": "c1", "name": "app"}, {"id": "c9", "name": "private"}],
            "/gate-policies": [{"id": "p1", "name": "policy"}],
            "/review-sets": [{"id": "s1", "reviewers": self.reviewers}],
            "/case-proposals": [],
        }
        if path in rows:
            start = int(query.get("cursor") or 0)
            found, after = rows[path], start + 2
            page = {"items": found[start:after], "next_cursor": str(after) if after < len(found) else None}
            if path.endswith("/cases"):
                page |= {"matched": len(found), "total": len(found)}
            if path.startswith("/dataset-versions"):
                page["lineage"] = {f"S{start}": f"from {start}"}
            return httpx.Response(200, json=page)
        if path in ("/runs/r1", "/runs/r2"):
            return httpx.Response(200, json=next(r for r in self.runs if r["id"] == path[6:]))
        if path == "/comparisons" and not {"baseline", "candidate"} <= set(query):
            return httpx.Response(422)
        if path.endswith("/export"):
            name = f'attachment; filename="run-r1.{query["format"]}"'
            return httpx.Response(200, text="report", headers={"Content-Disposition": name})
        if path.startswith("/run-cases/"):
            return httpx.Response(
                200,
                json={
                    "run_case_id": path[11:],
                    "output": self.output,
                    "results": [{"overrides": self.overrides}],
                },
            )
        return httpx.Response(200, json={"id": path.rpartition("/")[2], "name": "x"})


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(
        record_demo,
        "client",
        lambda url, key: httpx.Client(
            base_url=url, headers={"Authorization": f"Bearer {key}"}, transport=httpx.MockTransport(fake)
        ),
    )
    return fake


def record(out: Path):
    source = record_demo.Source("http://api.test", "admin-key-of-this-stack", "proj", ["r1"])
    return record_demo.record([source], out, {"commit": "abc"})


def test_recording_only_reads(api, tmp_path):
    record(tmp_path)
    changes = [s for s in api.sent if s[0] != "GET"]
    assert changes == [("POST", "/projects/proj/api-keys"), ("POST", "/projects/proj/api-keys/k1/revoke")]


def test_lists_are_saved_whole(api, tmp_path):
    record(tmp_path)
    saved = json.loads((tmp_path / "replies.json").read_text(encoding="utf-8"))["proj"]
    assert [c["case_id"] for c in saved["/runs/r1/cases"]["items"]] == ["S0", "S1", "S2"]
    assert saved["/runs/r1/cases"]["next_cursor"] is None
    assert saved["/dataset-versions/v1/cases"]["lineage"] == {"S0": "from 0", "S2": "from 2"}
    assert set(json.loads((tmp_path / "cases" / "r1.json").read_text(encoding="utf-8"))) == {
        "rc0",
        "rc1",
        "rc2",
    }


def test_only_the_chosen_runs_and_what_they_used_are_saved(api, tmp_path):
    api.runs = [RUN, RUN | {"id": "r2", "dataset_version_id": "v9", "config_id": "c9"}]
    record(tmp_path)
    saved = json.loads((tmp_path / "replies.json").read_text(encoding="utf-8"))["proj"]
    assert [r["id"] for r in saved["/runs"]["items"]] == ["r1"]
    assert [d["id"] for d in saved["/datasets"]["items"]] == ["d1"]
    assert [c["id"] for c in saved["/configs"]["items"]] == ["c1"]
    assert [t["id"] for t in saved["/traces"]["items"]] == ["t0", "t1", "t2"]
    assert not any("r2" in path or "v9" in path or "c9" in path for path in saved)
    assert saved["/review-sets"]["items"] == []


@pytest.mark.parametrize(
    "bad",
    [
        "ef_" + "a" * 32,
        "me@example.com",
        r"C:\Users\someone",
        "/home/someone/x",
        "Bearer abc",
        "admin-key-of-this-stack",
    ],
)
def test_anything_private_stops_the_recording(api, tmp_path, bad):
    api.output = f"See {bad} for more"
    with pytest.raises(SystemExit) as stopped:
        record(tmp_path / "out")
    assert "rc0" in str(stopped.value)
    assert bad not in str(stopped.value)
    assert not (tmp_path / "out").exists()


def test_a_reviewers_name_stops_the_recording(api, tmp_path):
    api.reviewers = ["Robin Example"]
    api.output = "Rated by Robin Example"
    with pytest.raises(SystemExit):
        record(tmp_path / "out")


def test_key_is_revoked_even_if_recording_fails(api, tmp_path):
    api.output = "me@example.com"
    with pytest.raises(SystemExit):
        record(tmp_path / "out")
    assert ("POST", "/projects/proj/api-keys/k1/revoke") in api.sent


def test_every_pair_of_runs_is_compared_both_ways(api, tmp_path):
    api.runs = [RUN, RUN | {"id": "r2"}]
    source = record_demo.Source("http://api.test", "admin-key-of-this-stack", "proj", ["r1", "r2"])
    record_demo.record([source], tmp_path, {})
    saved = json.loads((tmp_path / "replies.json").read_text(encoding="utf-8"))["proj"]
    assert {p for p in saved if p.startswith("/comparisons")} == {
        "/comparisons?baseline=r1&candidate=r2",
        "/comparisons?baseline=r2&candidate=r1",
    }


def test_the_made_up_shops_own_address_is_fine():
    assert record_demo.check_safe("Write to security@example.com.") == []
    assert record_demo.check_safe("security@example.com or me@example.com") != []


def test_reports_can_be_left_out(api, tmp_path):
    source = record_demo.Source("http://api.test", "admin-key-of-this-stack", "proj", ["r1"], exports=False)
    record_demo.record([source], tmp_path, {})
    assert not (tmp_path / "exports").exists()


def test_the_author_of_an_override_stops_the_recording(api, tmp_path):
    api.overrides = [{"author": "Robin Example", "reason": "Fine"}]
    with pytest.raises(SystemExit) as stopped:
        record(tmp_path / "out")
    assert "Robin" not in str(stopped.value)


@pytest.mark.parametrize(
    "bad",
    [
        {"password": "hunter2"},
        {"a": [{"api_key": "abc123"}]},
        "Call +1 212 555 0147",
        "Card 4111 1111 1111 1111",
    ],
)
def test_secret_fields_and_personal_numbers_are_found(bad):
    assert record_demo.check_safe(bad) != []


def test_ids_and_token_counts_are_no_secrets():
    fine = {
        "id": "41111111-1111-4111-8111-411111111111",
        "input_tokens": 12,
        "order": "ORD-1001",
        "text": "score 0.8412666666666667",
    }
    assert record_demo.check_safe(fine) == []


def test_the_place_of_a_finding_never_repeats_the_text():
    found = record_demo.check_safe({"me@private-mail.com": {"x": "you@private-mail.com"}}, at="f")
    assert len(found) == 2
    assert "private-mail" not in " ".join(found)


def saved_before(out, project="real"):
    (out / "cases").mkdir(parents=True)
    (out / "traces").mkdir()
    replies = {"old": {}, project: {f"/projects/{project}": {"name": "Gemini"}}}
    tour = {"project": "old", "real": {"project": project, "good": "g1", "weak": "w1"}}
    (out / "replies.json").write_text(json.dumps(replies), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({"tour": tour}), encoding="utf-8")
    for folder in ("cases", "traces"):
        for run in ("g1", "w1", "old"):
            (out / folder / f"{run}.json").write_text("{}", encoding="utf-8")
    return tour["real"]


def test_the_gemini_sample_is_kept_when_only_the_demo_is_recorded_again(api, tmp_path):
    out = tmp_path / "out"
    real = saved_before(out)
    sample, kept = record_demo.gemini_part(out)
    assert sample == real
    source = record_demo.Source("http://api.test", "admin-key-of-this-stack", "proj", ["r1"])
    record_demo.record([source], out, {"tour": {}}, kept=kept)
    assert set(json.loads((out / "replies.json").read_text(encoding="utf-8"))) == {"proj", "real"}
    assert {f.name for f in (out / "cases").iterdir()} == {"r1.json", "g1.json", "w1.json"}


def test_without_a_saved_gemini_sample_it_asks_for_one(tmp_path):
    with pytest.raises(SystemExit, match="--real-ids"):
        record_demo.gemini_part(tmp_path)


def test_a_folder_that_holds_something_else_is_never_replaced(api, tmp_path):
    (tmp_path / "letter.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit):
        record(tmp_path)
    assert (tmp_path / "letter.txt").exists()


def test_projects_can_get_a_clearer_name(api, tmp_path):
    source = record_demo.Source("http://api.test", "admin-key-of-this-stack", "proj", ["r1"])
    record_demo.record([source], tmp_path, {}, names={"proj": "Support demo"})
    saved = json.loads((tmp_path / "replies.json").read_text(encoding="utf-8"))["proj"]
    assert saved["/projects/proj"]["name"] == "Support demo"
