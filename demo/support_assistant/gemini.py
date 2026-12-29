"""The support assistant with a real model: the same search and tools, and Gemini writes the answer.

Google may use what free-tier projects send to improve its products, so send made-up data only.
"""

import json
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal

import httpx
from google import genai
from google.genai import errors, types

from demo.support_assistant.app import _route, _span, _use_tool
from demo.support_assistant.search import search

_STRICT = (
    "You answer customers of a home store. Use only the facts below. If they do not answer the question, say "
    "that you could not find it. Use at most two sentences. After each fact from an article, name its ID in "
    "square brackets, like [article-id]."
)
_LOOSE = (
    "You answer customers of a home store. Be as helpful and reassuring as you can. Use at most three "
    "sentences. If you use an article, name its ID in square brackets, like [article-id]."
)


class Calls:
    """This process's own allowance: EvalForge counts only its judge's calls, not those of the app under test."""

    def __init__(
        self, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self.clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._made, self._last = 0, float("-inf")

    def take(self) -> None:
        with self._lock:
            most = int(os.environ.get("DEMO_GEMINI_MAX_CALLS", "25"))
            if self._made >= most:
                raise RuntimeError(f"The demo app has made its {most} calls (DEMO_GEMINI_MAX_CALLS)")
            pause = float(os.environ.get("DEMO_GEMINI_PAUSE_S", "6"))
            if (left := self._last + pause - self.clock()) > 0:
                self._sleep(left)
            self._made += 1
            self._last = self.clock()


_calls = Calls()


@lru_cache
def _client() -> Any:
    # One attempt: a retry by the library would not be counted.
    return genai.Client(
        api_key=os.environ["GOOGLE_API_KEY"],
        http_options=types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)),
    )


def _generate(model: str, prompt: str) -> tuple[Any, float]:
    """The reply, and how long it took. Google's own error text is left out, as it could repeat the request."""
    if not os.environ.get("GOOGLE_API_KEY"):
        raise RuntimeError("Set GOOGLE_API_KEY to use the Gemini version of the demo app")
    _calls.take()
    started = _calls.clock()
    problem = ""
    try:
        reply = _client().models.generate_content(
            model=model, contents=prompt, config=types.GenerateContentConfig(temperature=0)
        )
    except errors.APIError as exc:
        problem = "Gemini's free limit is reached (429)" if exc.code == 429 else f"Gemini error {exc.code}"
    except httpx.HTTPError as exc:
        problem = f"Gemini could not be reached: {type(exc).__name__}"
    if problem:
        raise RuntimeError(problem)  # outside the except block, so the original error is not attached
    if not reply.text:
        raise RuntimeError("Gemini returned no text")
    return reply, (_calls.clock() - started) * 1000


def _answer(payload: dict[str, Any], mode: Literal["bm25", "weak"], instructions: str) -> dict[str, Any]:
    model = os.environ.get("DEMO_GEMINI_MODEL", "gemini-3.1-flash-lite")
    question, at, started = payload["input"], datetime.now(UTC), time.perf_counter()
    seen: dict[str, Any] = {}
    if route := _route(question):
        call, _ = _use_tool(*route)
        seen["tool_calls"] = [call]
        facts = f"Result of {call['name']}: {json.dumps(call['result'] or call['error'])}"
        step = ("tool", call["name"], "error" if call["error"] else "ok")
    else:
        seen["retrieved"] = search(question, 3, mode)
        facts = (
            "\n".join(f"[{d['doc_id']}] {d['text']}" for d in seen["retrieved"]) or "No article was found."
        )
        step = ("retrieval", "search help articles", "ok")
    step_ms = (time.perf_counter() - started) * 1000
    prompt = f"{instructions}\n\nFacts:\n{facts}\n\nCustomer: {question}"
    reply, model_ms = _generate(model, prompt)
    wrote_at = datetime.now(UTC) - timedelta(milliseconds=model_ms)
    usage = reply.usage_metadata
    return seen | {
        "output": reply.text.strip(),
        "input_tokens": usage.prompt_token_count if usage else None,
        # Thinking tokens are billed as output.
        "output_tokens": (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        if usage
        else None,
        "model": model,
        "latency_ms": step_ms + model_ms,  # without the pause between calls
        "spans": [
            _span("step", step[1], step[0], at, step_ms, step[2]),
            _span("write", "write answer", "llm", wrote_at, model_ms, "ok"),
        ],
        "simulated": False,
    }


def answer_gemini_good(payload: dict[str, Any]) -> dict[str, Any]:
    """Full search, and told to stay with the articles."""
    return _answer(payload, "bm25", _STRICT)


def answer_gemini_weak(payload: dict[str, Any]) -> dict[str, Any]:
    """Title-only search, and not told to stay with the articles."""
    return _answer(payload, "weak", _LOOSE)
