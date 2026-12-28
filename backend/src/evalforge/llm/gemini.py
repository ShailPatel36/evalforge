import time
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from evalforge.errors import InfraError
from evalforge.llm.base import LLMError, LLMResult, QuotaExhausted
from evalforge.llm.limiter import RateLimiter
from evalforge.settings import Settings


class GeminiLLM:
    """Real provider. Google may use free-tier content to improve its products: send synthetic data only."""

    def __init__(self, settings: Settings, limiter: RateLimiter | None, client: Any = None) -> None:
        self.model = settings.gemini_model
        self._limiter = limiter
        if client is None:
            key = settings.google_api_key.get_secret_value()
            if not key:
                raise InfraError("Set GOOGLE_API_KEY to use the gemini provider")
            # The library must not retry by itself: every request has to pass the limiter.
            client = genai.Client(
                api_key=key,
                http_options=types.HttpOptions(
                    timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            )
        self._client = client

    def generate(
        self,
        prompt: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        seed: int | None = None,
    ) -> LLMResult:
        if self._limiter:
            self._limiter.acquire()
        config = types.GenerateContentConfig(temperature=temperature, seed=seed)
        if json_schema is not None:
            config.response_mime_type = "application/json"
            config.response_json_schema = json_schema
        started = time.perf_counter()
        try:
            reply = self._client.models.generate_content(model=self.model, contents=prompt, config=config)
        except errors.APIError as exc:
            if exc.code == 429:
                raise QuotaExhausted(f"Gemini refused the call: {exc.message}") from exc
            if exc.code >= 500 or exc.code == 408:
                raise LLMError(f"Gemini error {exc.code}: {exc.message}") from exc
            raise InfraError(f"Gemini rejected the request ({exc.code}): {exc.message}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Gemini could not be reached: {type(exc).__name__}") from exc
        usage = reply.usage_metadata
        return LLMResult(
            text=reply.text or "",
            input_tokens=usage.prompt_token_count if usage else None,
            # Thinking tokens are billed as output.
            output_tokens=(usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
            if usage
            else None,
            latency_ms=(time.perf_counter() - started) * 1000,
            model=self.model,
            simulated=False,
        )
