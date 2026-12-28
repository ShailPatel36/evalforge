from dataclasses import dataclass
from typing import Any, Protocol


class LLMError(Exception):
    """A model call that failed but may work if tried again."""


class QuotaExhausted(Exception):
    """The daily allowance is used up. Retrying is pointless, so the run must stop."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    model: str
    simulated: bool


class LLMProvider(Protocol):
    @property
    def model(self) -> str: ...

    def generate(
        self,
        prompt: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        seed: int | None = None,
    ) -> LLMResult: ...
