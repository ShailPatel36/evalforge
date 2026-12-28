import json
import socket
import threading
import time

import httpx
import pytest

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput, invoke_with_retry
from evalforge.adapters.registry import MockSpec, PythonSpec, RestSpec, build_adapter
from evalforge.errors import InvalidInput
from evalforge.settings import Settings

CASE = AppInput(case_id="c1", input="hi", metadata={})
SETTINGS = Settings(
    rest_allowed_hosts=["app.test"],
    callable_allowlist=[f"{__name__}:{n}" for n in ("echo", "slow", "broken", "wrong_shape", "nul")],
)


def echo(payload):
    return {"output": payload["input"].upper(), "input_tokens": 3}


def slow(payload):
    time.sleep(5)


def broken(payload):
    raise ValueError("boom")


def wrong_shape(payload):
    return ["not", "a", "dict"]


def nul(payload):
    return {"output": "a\x00b", "retrieved": [{"doc_id": "d", "text": "t", "score": float("nan"), "rank": 1}]}


def rest(handler, **spec):
    return build_adapter(
        RestSpec(type="rest", url="http://app.test/chat", **spec), SETTINGS, httpx.MockTransport(handler)
    )


def replies(*responses):
    calls = []

    def handler(request):
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return handler, calls


def test_app_input_has_no_answers():
    assert set(AppInput.model_fields) == {"case_id", "input", "metadata"}


def test_rest_sends_the_case_and_reads_the_answer():
    handler, calls = replies(httpx.Response(200, json={"output": "hello", "output_tokens": 2}))
    out = rest(handler).invoke(CASE, 5)
    assert (out.output, out.output_tokens) == ("hello", 2)
    assert json.loads(calls[0].content) == {"case_id": "c1", "input": "hi", "metadata": {}}


def test_rest_timeout_is_retryable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AdapterError) as e:
        rest(handler).invoke(CASE, 1)
    assert (e.value.kind, e.value.retryable) == ("timeout", True)


def test_rest_400_is_not_retried():
    handler, calls = replies(httpx.Response(400, text="bad"))
    with pytest.raises(AdapterError) as e:
        invoke_with_retry(rest(handler), CASE, 1, max_retries=3, sleep=lambda s: None)
    assert e.value.kind == "app_error" and len(calls) == 1


def test_rest_429_then_200_succeeds():
    handler, calls = replies(httpx.Response(429), httpx.Response(200, json={"output": "ok"}))
    out = invoke_with_retry(rest(handler), CASE, 1, max_retries=1, sleep=lambda s: None)
    assert out.output == "ok" and len(calls) == 2


def test_retries_wait_longer_each_time_then_give_up():
    waits = []
    handler, calls = replies(httpx.Response(503))
    with pytest.raises(AdapterError) as e:
        invoke_with_retry(rest(handler), CASE, 1, max_retries=3, sleep=waits.append)
    assert e.value.kind == "unavailable" and waits == [0.5, 1, 2] and len(calls) == 4


@pytest.mark.parametrize("body", [b"<html>", b'"text"', b'{"output": 5}'])
def test_rest_wrong_body_is_bad_response(body):
    handler, _ = replies(httpx.Response(200, content=body))
    with pytest.raises(AdapterError) as e:
        rest(handler).invoke(CASE, 1)
    assert (e.value.kind, e.value.retryable) == ("bad_response", False)


@pytest.mark.parametrize(
    "url",
    ["http://evil.test/", "http://app.test@evil.test/", "file:///etc/passwd", "http://app.test.evil.test/"],
)
def test_rest_host_not_allowed(url):
    with pytest.raises(InvalidInput):
        build_adapter(RestSpec(type="rest", url=url), SETTINGS)


def test_rest_does_not_follow_redirects():
    handler, calls = replies(httpx.Response(302, headers={"location": "http://evil.test/"}))
    with pytest.raises(AdapterError):
        rest(handler).invoke(CASE, 1)
    assert len(calls) == 1


def test_rest_reads_credential_from_env(monkeypatch):
    monkeypatch.setenv("SHOP_TOKEN", "s3cret")
    handler, calls = replies(httpx.Response(200, json={"output": "ok"}))
    rest(handler, auth_env="SHOP_TOKEN").invoke(CASE, 1)
    assert calls[0].headers["authorization"] == "Bearer s3cret"
    spec = RestSpec(type="rest", url="http://app.test", auth_env="SHOP_TOKEN")
    assert "s3cret" not in spec.model_dump_json()


def test_missing_credential_is_reported_by_name(monkeypatch):
    monkeypatch.delenv("SHOP_TOKEN", raising=False)
    with pytest.raises(InvalidInput, match="SHOP_TOKEN"):
        rest(lambda r: None, auth_env="SHOP_TOKEN")


@pytest.mark.parametrize("name", ["EVALFORGE_ADMIN_KEY", "GOOGLE_API_KEY", "EVALFORGE_DATABASE_URL"])
def test_own_secrets_cannot_be_sent_to_an_app(name):
    with pytest.raises(InvalidInput):
        rest(lambda r: None, auth_env=name)


def python(name):
    return build_adapter(PythonSpec(type="python", target=f"{__name__}:{name}"), SETTINGS)


def test_python_target_runs():
    out = python("echo").invoke(CASE, 5)
    assert (out.output, out.input_tokens) == ("HI", 3)


def test_python_target_outside_allowlist():
    with pytest.raises(InvalidInput):
        build_adapter(PythonSpec(type="python", target="os:system"), SETTINGS)


def test_python_timeout():
    started = time.monotonic()
    with pytest.raises(AdapterError) as e:
        python("slow").invoke(CASE, 0.1)
    assert e.value.kind == "timeout" and time.monotonic() - started < 2


def test_python_exception_is_an_app_error():
    with pytest.raises(AdapterError, match="ValueError: boom") as e:
        python("broken").invoke(CASE, 1)
    assert e.value.kind == "app_error"


def test_python_wrong_shape_is_bad_response():
    with pytest.raises(AdapterError) as e:
        python("wrong_shape").invoke(CASE, 1)
    assert e.value.kind == "bad_response"


def test_values_postgres_cannot_store_are_replaced():
    out = python("nul").invoke(CASE, 1)
    assert out.output == "a\ufffdb" and out.retrieved[0].score is None


def test_mock_is_deterministic_and_simulated():
    mock = build_adapter(MockSpec(type="mock"), SETTINGS)
    a, b = mock.invoke(CASE, 1), mock.invoke(CASE, 1)
    assert a == b and a.simulated and a.output
    assert isinstance(a, AdapterResponse)


@pytest.mark.parametrize("part", ["headers", "body"])
def test_rest_timeout_covers_the_whole_reply(part):
    """A server that sends a byte now and then never trips a per-read timeout."""
    stop = threading.Event()

    def drip(server):
        conn, _ = server.accept()
        with conn:
            conn.recv(65536)
            if part == "body":
                conn.sendall(b"HTTP/1.1 200 OK\r\ncontent-length: 1000\r\n\r\n")
            else:
                conn.sendall(b"HTTP/1.1 200 OK\r\nx: ")
            for _ in range(40):  # at most 4 seconds, so a broken timeout fails instead of hanging
                if stop.wait(0.1):
                    return
                try:
                    conn.sendall(b"a")
                except OSError:
                    return

    with socket.create_server(("127.0.0.1", 0)) as server:
        threading.Thread(target=drip, args=(server,), daemon=True).start()
        url = f"http://127.0.0.1:{server.getsockname()[1]}/"
        adapter = build_adapter(RestSpec(type="rest", url=url), Settings(rest_allowed_hosts=["127.0.0.1"]))
        started = time.perf_counter()
        try:
            with pytest.raises(AdapterError) as e:
                adapter.invoke(CASE, 0.5)
        finally:
            stop.set()
    assert e.value.kind == "timeout" and time.perf_counter() - started < 1.5


def test_rest_reply_that_is_too_large_is_refused():
    handler, _ = replies(httpx.Response(200, json={"output": "a" * 10_500_000}))
    with pytest.raises(AdapterError) as e:
        rest(handler).invoke(CASE, 5)
    assert e.value.kind == "bad_response" and "10 MB" in e.value.message
