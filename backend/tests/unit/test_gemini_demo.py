"""The demo app that writes with Gemini, and the plan of the real sample. A stand-in answers; nothing is sent."""

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from demo.support_assistant import gemini
from google.genai import errors

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput
from evalforge.adapters.python_callable import PythonAdapter
from evalforge.datasets.importer import parse_cases

DEMO = Path(__file__).parents[3] / "demo"
sys.path.insert(0, str(DEMO))
import real_sample  # noqa: E402

KEY = "AQ." + "made-up_Key0" * 4
HELP = {"case_id": "R1", "input": "Do points expire?", "metadata": {}}
ORDER = {"case_id": "R2", "input": "Where is my order ORD-1001?", "metadata": {}}


@pytest.fixture
def google(monkeypatch):
    """Stands in for Google: `reply` is what it answers or raises, `sent` what it was asked."""
    fake = SimpleNamespace(sent=[], waits=[], now=1000.0)
    usage = SimpleNamespace(prompt_token_count=90, candidates_token_count=12, thoughts_token_count=3)
    fake.reply = SimpleNamespace(text="They expire after 12 months. [loyalty-points]", usage_metadata=usage)

    def generate(**request):
        fake.sent.append(request)
        fake.now += 0.5
        if isinstance(fake.reply, Exception):
            raise fake.reply
        return fake.reply

    def sleep(seconds):
        fake.waits.append(seconds)
        fake.now += seconds

    monkeypatch.setenv("GOOGLE_API_KEY", KEY)
    monkeypatch.setattr(
        gemini, "_client", lambda: SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    )
    monkeypatch.setattr(gemini, "_calls", gemini.Calls(clock=lambda: fake.now, sleep=sleep))
    return fake


def test_a_reply_is_real_and_reports_what_happened(google):
    r = AdapterResponse.model_validate(gemini.answer_gemini_good(HELP))
    assert r.simulated is False and r.output == google.reply.text
    assert (r.model, r.input_tokens, r.output_tokens) == ("gemini-3.1-flash-lite", 90, 15)
    assert "loyalty-points" in [d.doc_id for d in r.retrieved]
    [request] = google.sent
    assert all(d.text in request["contents"] for d in r.retrieved) and HELP["input"] in request["contents"]


def test_a_tool_result_reaches_the_model(google):
    r = AdapterResponse.model_validate(gemini.answer_gemini_good(ORDER))
    assert [c.name for c in r.tool_calls] == ["lookup_order"] and "retrieved" not in r.model_fields_set
    assert r.tool_calls[0].result["summary"] in google.sent[0]["contents"]


def test_the_weak_version_searches_titles_and_is_not_told_to_stay_with_the_articles(google):
    question = {"case_id": "R3", "input": "How do I stop tall units from tipping over?", "metadata": {}}
    good, weak = gemini.answer_gemini_good(question), gemini.answer_gemini_weak(question)
    assert [d["doc_id"] for d in good["retrieved"]] != [d["doc_id"] for d in weak["retrieved"]]
    assert "only" in google.sent[0]["contents"] and "only" not in google.sent[1]["contents"]


def test_the_cap_stops_the_call_before_it_is_sent(google, monkeypatch):
    monkeypatch.setenv("DEMO_GEMINI_MAX_CALLS", "25")
    for _ in range(25):
        gemini.answer_gemini_good(HELP)
    with pytest.raises(RuntimeError, match="25 calls"):
        gemini.answer_gemini_good(HELP)
    assert len(google.sent) == 25


def test_it_waits_between_calls_and_the_wait_is_not_latency(google):
    first, second = gemini.answer_gemini_good(HELP), gemini.answer_gemini_good(HELP)
    assert google.waits == [pytest.approx(5.5)]
    assert first["latency_ms"] < 1500 and second["latency_ms"] < 1500


def api_error(code):
    body = {"error": {"code": code, "message": f"bad key {KEY}", "status": "RESOURCE_EXHAUSTED"}}
    return errors.ClientError(code, body)


@pytest.mark.parametrize(
    "reply,reason",
    [
        (api_error(429), "free limit"),
        (api_error(400), "error 400"),
        (httpx.ConnectError(f"no route, key {KEY}"), "could not be reached"),
        (SimpleNamespace(text=None, usage_metadata=None), "no text"),
    ],
)
def test_a_failed_call_is_an_app_failure_with_a_reason_and_without_the_key(google, caplog, reply, reason):
    caplog.set_level(logging.DEBUG)
    google.reply = reply
    app = PythonAdapter("demo.support_assistant.gemini:answer_gemini_good")
    with pytest.raises(AdapterError, match=reason) as caught:
        app.invoke(AppInput(case_id="R1", input=HELP["input"], metadata={}), 5)
    assert caught.value.kind == "app_error" and len(google.sent) == 1  # it does not try again
    shown = "".join(__import__("traceback").format_exception(caught.value))
    assert KEY not in shown and KEY not in caplog.text


def test_the_key_is_not_in_a_reply(google):
    assert KEY not in json.dumps(gemini.answer_gemini_good(HELP)) + json.dumps(google.sent, default=str)


def test_without_a_key_it_says_so(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setattr(gemini, "_calls", gemini.Calls())
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        gemini.answer_gemini_good(HELP)


# --- the plan


def test_the_ten_cases_come_from_the_demo_set():
    rows = [
        line for line in (DEMO / "data" / "real_sample_v1.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert set(rows) <= set((DEMO / "data" / "support_v1.jsonl").read_text(encoding="utf-8").splitlines())
    cases = parse_cases("\n".join(rows).encode(), "jsonl").valid
    assert len(cases) == 10 and sum("critical" in c.tags for c in cases) == 3
    assert sum(c.expected_tool_calls is not None for c in cases) == 3


def test_the_plan_counts_the_calls_and_makes_none(monkeypatch, capsys):
    monkeypatch.setattr(real_sample, "worker", lambda: pytest.fail("asked the worker"))
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: pytest.fail("opened a connection"))
    real_sample.main(["--plan"])
    shown = capsys.readouterr().out
    assert "20 app calls, 40 judge calls" in shown and "0 app calls, 96 judge calls" in shown


GOOD = {"provider": "gemini", "rpd": 100, "used": 0, "app_cap": 25, "key": True}


@pytest.mark.parametrize(
    "changed,part,problem",
    [
        ({"rpd": 39}, "sample", "40 judge calls"),
        ({"used": 61}, "sample", "40 judge calls"),
        ({"rpd": 95}, "calibration", "96 judge calls"),
        ({"app_cap": 19}, "sample", "20 app calls"),
        ({"provider": "mock"}, "try", "gemini"),
        ({"key": False}, "try", "GOOGLE_API_KEY"),
    ],
)
def test_it_does_not_start_what_the_limits_cannot_finish(monkeypatch, changed, part, problem):
    monkeypatch.setattr(real_sample, "worker", lambda: GOOD | changed)
    monkeypatch.setattr(real_sample, "run_part", lambda *a: pytest.fail("started"))
    with pytest.raises(SystemExit, match=problem):
        real_sample.main(["--go", part])
