from collections.abc import Callable
from typing import Any

from evalforge.llm.base import LLMResult


class MockLLM:
    """Offline provider. Its results are always marked simulated."""

    model = "mock"

    def __init__(self, responder: Callable[[str], str]) -> None:
        self._responder = responder

    def generate(
        self,
        prompt: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        seed: int | None = None,
    ) -> LLMResult:
        text = self._responder(prompt)
        return LLMResult(
            text=text,
            input_tokens=len(prompt) // 4,
            output_tokens=len(text) // 4,
            latency_ms=0.0,
            model=self.model,
            simulated=True,
        )
