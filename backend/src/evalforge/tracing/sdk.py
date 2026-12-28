"""Small tracing helper for an app. Use one Tracer per request, from one thread."""

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx

from evalforge.adapters.base import SpanIn, SpanKind
from evalforge.tracing.schema import TraceIn


class ActiveSpan:
    def __init__(self, span_id: str) -> None:
        self.span_id = span_id
        self.attributes: dict[str, Any] = {}

    def set(self, key: str, value: Any) -> None:
        self.attributes[key] = value


class Tracer:
    def __init__(self, name: str, trace_id: str | None = None) -> None:
        self.name = name
        self.trace_id = trace_id or uuid.uuid4().hex
        self.input: Any = None
        self.output: Any = None
        self._started_at = datetime.now(UTC)
        self._clock = time.perf_counter()
        self._open: list[ActiveSpan] = []
        self._spans: list[SpanIn] = []

    @contextmanager
    def span(self, name: str, kind: SpanKind = "other") -> Iterator[ActiveSpan]:
        active = ActiveSpan(uuid.uuid4().hex[:16])
        parent = self._open[-1].span_id if self._open else None
        started_at, clock, failed = datetime.now(UTC), time.perf_counter(), False
        self._open.append(active)
        try:
            yield active
        except BaseException as exc:
            failed = True
            active.set("error", f"{type(exc).__name__}: {exc}")
            raise
        finally:
            self._open.pop()
            self._spans.append(
                SpanIn(
                    span_id=active.span_id,
                    parent_id=parent,
                    name=name,
                    kind=kind,
                    started_at=started_at,
                    duration_ms=(time.perf_counter() - clock) * 1000,
                    status="error" if failed else "ok",
                    attributes=active.attributes,
                )
            )

    def to_trace(self) -> TraceIn:
        return TraceIn(
            trace_id=self.trace_id,
            name=self.name,
            started_at=self._started_at,
            duration_ms=(time.perf_counter() - self._clock) * 1000,
            status="error" if any(s.status == "error" for s in self._spans) else "ok",
            input=self.input,
            output=self.output,
            spans=self._spans,
        )


def send_trace(client: httpx.Client, trace: TraceIn) -> dict[str, Any]:
    """Post a trace using a client that holds the API's base URL and key. Safe to repeat."""
    reply = client.post("/traces", json=trace.model_dump(mode="json"))
    reply.raise_for_status()
    created: dict[str, Any] = reply.json()
    return created
