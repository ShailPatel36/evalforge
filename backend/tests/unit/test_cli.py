import json

import httpx
import pytest

from evalforge import cli

A, B, P = "a" * 8, "b" * 8, "p" * 8
GATE = {"id": "g1", "passed": False, "checks": [{"name": "x", "status": "fail", "reason": "too low"}]}


@pytest.fixture
def policy(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"name": "p"}), encoding="utf-8")
    return str(path)


def run(monkeypatch, handler, *args):
    client = httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(cli, "make_client", lambda: client)
    with pytest.raises(SystemExit) as e:
        cli.main(list(args))
    return e.value.code


def gate_api(passed):
    def handler(request):
        if request.url.path == "/gate-policies":
            return httpx.Response(201, json={"id": P})
        if request.url.path.endswith("/gate"):
            return httpx.Response(201, json=GATE | {"passed": passed})
        assert request.url.params["gate_result_id"] == "g1"
        return httpx.Response(200, text='{"gate": "report"}')

    return handler


@pytest.mark.parametrize("passed,code", [(True, 0), (False, 1)])
def test_gate_exit_code_and_report(monkeypatch, policy, tmp_path, passed, code):
    report = tmp_path / "out" / "report.json"
    args = ("gate", "--candidate", A, "--baseline", B, "--policy", policy, "--report", str(report))
    assert run(monkeypatch, gate_api(passed), *args) == code
    assert report.read_text(encoding="utf-8") == '{"gate": "report"}'


def test_api_down_exits_2(monkeypatch, policy):
    def handler(request):
        raise httpx.ConnectError("refused")

    assert run(monkeypatch, handler, "gate", "--candidate", A, "--policy", policy) == 2


@pytest.mark.parametrize("status", [401, 404, 422, 500])
def test_api_errors_exit_2(monkeypatch, policy, status, capsys):
    error = {"error": {"code": "x", "message": "Run not found", "details": []}}
    code = run(
        monkeypatch,
        lambda r: httpx.Response(status, json=error),
        "gate",
        "--candidate",
        A,
        "--policy",
        policy,
    )
    assert code == 2 and "Run not found" in capsys.readouterr().err


def test_bad_arguments_exit_2(monkeypatch, tmp_path):
    def handler(request):
        raise AssertionError("must not call the API")

    assert run(monkeypatch, handler, "gate") == 2
    assert run(monkeypatch, handler, "nope") == 2
    assert (
        run(monkeypatch, handler, "gate", "--candidate", A, "--policy", str(tmp_path / "missing.json")) == 2
    )


def test_policy_that_is_not_json_exits_2(monkeypatch, tmp_path):
    bad = tmp_path / "p.json"
    bad.write_text("{", encoding="utf-8")
    assert run(monkeypatch, gate_api(True), "gate", "--candidate", A, "--policy", str(bad)) == 2


def test_unexpected_reply_exits_2_not_1(monkeypatch, policy):
    code = run(
        monkeypatch,
        lambda r: httpx.Response(200, text="<html>"),
        "gate",
        "--candidate",
        A,
        "--policy",
        policy,
    )
    assert code == 2


def waiting_api(*statuses):
    left = list(statuses)

    def handler(request):
        if request.url.path == "/configs":
            return httpx.Response(201, json={"id": "c1"})
        if request.method == "POST":
            assert request.headers["idempotency-key"]
            return httpx.Response(202, json={"id": "r1", "status": "queued"})
        status = left.pop(0) if len(left) > 1 else left[0]
        progress = {"total": 2, "succeeded": 2, "app_failed": 0, "skipped": 0}
        return httpx.Response(200, json={"id": "r1", "status": status, "error": None, "progress": progress})

    return handler


@pytest.mark.parametrize("last,code", [("completed", 0), ("failed", 1), ("cancelled", 1)])
def test_run_waits_and_prints_only_the_id(monkeypatch, policy, capsys, last, code):
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    args = ("run", "--config", policy, "--dataset-version", "v1", "--wait")
    assert run(monkeypatch, waiting_api("running", last), *args) == code
    assert capsys.readouterr().out.strip() == "r1"


def test_wait_timeout_exits_2(monkeypatch, policy):
    args = ("run", "--config", policy, "--dataset-version", "v1", "--wait", "--timeout", "0")
    assert run(monkeypatch, waiting_api("running"), *args) == 2


def import_api(errors):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.method == "GET":
            return httpx.Response(200, json={"items": [], "next_cursor": None})
        if request.url.path == "/datasets":
            return httpx.Response(201, json={"id": "d1"})
        if request.url.path.endswith("import-preview"):
            body = {"valid": [{"case_id": "a", "input": "x"}], "errors": errors, "duplicates": []}
            return httpx.Response(200, json=body)
        return httpx.Response(201, json={"id": "v1", "number": 1, "case_count": 1})

    return handler, calls


def test_import_publishes_and_prints_the_version(monkeypatch, policy, capsys):
    handler, calls = import_api([])
    assert run(monkeypatch, handler, "import", policy, "--dataset", "d") == 0
    assert capsys.readouterr().out.strip() == "v1" and calls[-1] == "/dataset-versions/v1/publish"


def test_import_with_bad_rows_saves_nothing(monkeypatch, policy, capsys):
    handler, calls = import_api([{"row": 2, "field": "input", "message": "Field required"}])
    assert run(monkeypatch, handler, "import", policy, "--dataset", "d") == 2
    assert "row 2" in capsys.readouterr().err and calls[-1].endswith("import-preview")


@pytest.mark.parametrize("simulated", [True, False])
def test_compare_says_when_results_are_simulated(monkeypatch, capsys, simulated):
    body = {"paired_cases": 1, "excluded": [], "metrics": [], "regressions": [], "simulated": simulated}
    assert run(monkeypatch, lambda r: httpx.Response(200, json=body), "compare", A, B) == 0
    assert ("simulated" in capsys.readouterr().out) is simulated


def test_usage_mistakes_are_explained(monkeypatch, capsys):
    run(monkeypatch, lambda r: None, "gate")
    err = capsys.readouterr().err
    assert "Missing option" in err and "unexpected problem" not in err
    run(monkeypatch, lambda r: None, "nope")
    err = capsys.readouterr().err
    assert "nope" in err and "unexpected problem" not in err
