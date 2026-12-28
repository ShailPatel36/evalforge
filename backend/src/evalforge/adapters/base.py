"""The contract between EvalForge and any app under test."""

import queue
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal, Protocol, cast

from pydantic import AwareDatetime, BaseModel, Field, NonNegativeFloat, model_validator

from evalforge.storable import storable

SpanKind = Literal["llm", "retrieval", "tool", "agent", "other"]
TokenCount = Annotated[int, Field(ge=0, le=1_000_000_000)]
ErrorKind = Literal["timeout", "rate_limited", "unavailable", "bad_response", "app_error"]
_RETRYABLE = {"timeout", "rate_limited", "unavailable"}


class SpanIn(BaseModel):
    span_id: str = Field(min_length=1, max_length=200)
    parent_id: str | None = None
    name: str
    kind: SpanKind = "other"
    started_at: AwareDatetime
    duration_ms: NonNegativeFloat
    status: Literal["ok", "error"] = "ok"
    attributes: dict[str, Any] = {}


class AppInput(BaseModel):
    """What the app sees. It must never carry the expected answer or the evidence."""

    case_id: str
    input: str
    metadata: dict[str, Any] = {}


class RetrievedChunk(BaseModel):
    doc_id: str
    text: str
    score: float | None = None
    rank: int


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = {}
    result: Any = None
    error: str | None = None


class AdapterResponse(BaseModel):
    output: str | None
    retrieved: list[RetrievedChunk] = []
    tool_calls: list[ToolCall] = []
    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    model: str | None = None
    latency_ms: NonNegativeFloat | None = None  # None: the caller's measured time is used
    spans: list[SpanIn] = []
    simulated: bool = False

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data: Any) -> Any:
        return storable(data)


class AdapterError(Exception):
    def __init__(self, kind: ErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.retryable = kind in _RETRYABLE


def call_within[T](call: Callable[[], T], timeout_s: float) -> T:
    """Run `call` and wait at most `timeout_s`. Python cannot kill a thread, so a late call is abandoned."""
    done: queue.Queue[tuple[T | None, Exception | None]] = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            done.put((call(), None))
        except Exception as exc:
            done.put((None, exc))

    # A daemon thread, because a hung call must not keep the worker from shutting down.
    threading.Thread(target=work, daemon=True, name="app-call").start()
    try:
        result, error = done.get(timeout=timeout_s)
    except queue.Empty:
        raise AdapterError("timeout", f"No reply within {timeout_s} s") from None
    if error is not None:
        raise error
    return cast(T, result)


class Adapter(Protocol):
    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse: ...


def invoke_with_retry(
    adapter: Adapter,
    case: AppInput,
    timeout_s: float,
    max_retries: int,
    sleep: Callable[[float], None] = time.sleep,
) -> AdapterResponse:
    attempt = 0
    while True:
        try:
            started = time.perf_counter()
            response = adapter.invoke(case, timeout_s)
            if response.latency_ms is None:
                # Only the attempt that worked: waiting between retries is our choice, not the app's speed.
                response.latency_ms = (time.perf_counter() - started) * 1000
            return response
        except AdapterError as exc:
            if not exc.retryable or attempt >= max_retries:
                raise
        sleep(0.5 * 2**attempt)
        attempt += 1
