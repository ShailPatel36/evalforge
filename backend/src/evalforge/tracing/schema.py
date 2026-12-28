from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, NonNegativeFloat, model_validator

from evalforge.adapters.base import SpanIn
from evalforge.storable import storable


class TraceIn(BaseModel):
    trace_id: str = Field(min_length=1, max_length=200)
    name: str
    started_at: AwareDatetime
    duration_ms: NonNegativeFloat
    status: Literal["ok", "error"] = "ok"
    input: Any = None
    output: Any = None
    model: str | None = None
    usage: dict[str, Any] = {}
    simulated: bool = False
    spans: list[SpanIn] = []

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data: Any) -> Any:
        return storable(data)
