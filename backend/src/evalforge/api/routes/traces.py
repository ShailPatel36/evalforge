import uuid

from fastapi import APIRouter, Response

from evalforge.api.deps import Db, Ingester, Reader
from evalforge.api.schemas import SpanOut, TraceCreated, TraceOut
from evalforge.models import Trace
from evalforge.projects import get_owned
from evalforge.tracing.schema import TraceIn
from evalforge.tracing.service import SpanNode, ingest_trace, span_tree

router = APIRouter(prefix="/traces", tags=["traces"])


class TraceDetail(TraceOut):
    spans: list[SpanOut]


@router.post("", status_code=201)
def ingest(body: TraceIn, db: Db, project_id: Ingester, response: Response) -> TraceCreated:
    """Store a trace. Its trace_id makes this safe to repeat: a repeat replies 200, never changes what is
    stored, and adds any spans that were not sent before."""
    trace, created = ingest_trace(db, project_id, body)
    if not created:
        response.status_code = 200
    return TraceCreated(id=trace.id, created=created)


def _node(node: SpanNode) -> SpanOut:
    span = node.span
    return SpanOut(
        span_id=span.span_id,
        name=span.name,
        kind=span.kind,
        status=span.status,
        started_at=span.started_at,
        duration_ms=span.duration_ms,
        attributes=span.attributes,
        orphan=node.orphan,
        children=[_node(c) for c in node.children],
    )


@router.get("/{trace_id}")
def detail(trace_id: uuid.UUID, db: Db, project_id: Reader) -> TraceDetail:
    trace = get_owned(db, Trace, trace_id, project_id)
    base = TraceOut.model_validate(trace)
    return TraceDetail(**base.model_dump(), spans=[_node(n) for n in span_tree(db, trace)])
