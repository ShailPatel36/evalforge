from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from google.genai import errors

from evalforge.errors import InfraError
from evalforge.llm.base import LLMError, QuotaExhausted
from evalforge.llm.gemini import GeminiLLM
from evalforge.llm.limiter import RateLimiter
from evalforge.llm.pricing import estimate_cost
from evalforge.settings import Settings


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now, self.slept = now, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def test_daily_limit_raises(redis):
    lim = RateLimiter(redis, "g", rpm=100, rpd=2)
    lim.acquire()
    lim.acquire()
    with pytest.raises(QuotaExhausted):
        lim.acquire()


def test_limit_is_shared_between_instances(redis):
    RateLimiter(redis, "g", rpm=100, rpd=1).acquire()
    with pytest.raises(QuotaExhausted):
        RateLimiter(redis, "g", rpm=100, rpd=1).acquire()
    RateLimiter(redis, "other", rpm=100, rpd=1).acquire()


def test_daily_limit_resets_at_midnight_pacific(redis):
    clock = Clock(1_798_703_940.0)  # 2026-12-30 23:59 in Los Angeles
    lim = RateLimiter(redis, "g", rpm=100, rpd=1, clock=clock, sleep=clock.sleep)
    lim.acquire()
    clock.now += 120
    lim.acquire()


def test_minute_limit_waits(redis):
    clock = Clock()
    lim = RateLimiter(redis, "g", rpm=2, rpd=100, clock=clock, sleep=clock.sleep)
    lim.acquire()
    lim.acquire()
    assert clock.slept == []
    lim.acquire()
    assert 0 < sum(clock.slept) <= 61


def test_cost_uses_the_price_on_that_day():
    before = estimate_cost("gemini-3.8-flash", 1_000_000, 1_000_000, on=date(2026, 12, 31))
    after = estimate_cost("gemini-3.8-flash", 1_000_000, 1_000_000, on=date(2027, 1, 1))
    assert (before.usd, after.usd) == (Decimal("4.50"), Decimal("9.00"))
    assert before.pricing_version


def test_unknown_model_cost_is_none():
    assert estimate_cost("who-knows", 10, 10).usd is None


def test_missing_token_count_makes_cost_unknown():
    assert estimate_cost("gemini-3.5-flash-lite", None, 10).usd is None


def test_gemini_needs_key():
    with pytest.raises(InfraError, match="GOOGLE_API_KEY"):
        GeminiLLM(Settings(), limiter=None)


def gemini(redis, generate):
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    return GeminiLLM(
        Settings(gemini_model="gemini-3.5-flash-lite"), RateLimiter(redis, "g", 100, 100), client
    )


def test_gemini_reply_counts_thinking_as_output(redis):
    usage = SimpleNamespace(prompt_token_count=5, candidates_token_count=2, thoughts_token_count=3)
    out = gemini(redis, lambda **kw: SimpleNamespace(text="hi", usage_metadata=usage)).generate("q")
    assert (out.text, out.input_tokens, out.output_tokens, out.simulated) == ("hi", 5, 5, False)


@pytest.mark.parametrize("code,expected", [(429, QuotaExhausted), (503, LLMError), (400, InfraError)])
def test_gemini_errors_are_sorted(redis, code, expected):
    def fail(**kw):
        raise errors.APIError(code, {"error": {"message": "no", "status": "X"}})

    with pytest.raises(expected):
        gemini(redis, fail).generate("q")
