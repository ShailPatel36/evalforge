import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalforge.models import Span, Trace
from evalforge.projects import require_writable
from evalforge.tracing.redact import redact
from evalforge.tracing.schema import TraceIn


@dataclass
class SpanNode:
    span: Span
    orphan: bool = False
    children: list["SpanNode"] = field(default_factory=list)


def ingest_trace(db: Session, project_id: uuid.UUID, trace: TraceIn) -> tuple[Trace, bool]:
    """Store a redacted trace once. Sending it again adds only spans that were not seen before."""
    project = require_writable(db, project_id)
    fields = {f.lower() for f in project.redact_fields}
    clean = redact(trace.model_dump(mode="python", exclude={"spans"}), fields)
    clean["trace_id"] = trace.trace_id
    clean["started_at"] = trace.started_at
    new_id = db.scalar(
        insert(Trace)
        .values(id=uuid.uuid4(), project_id=project_id, **clean)
        .on_conflict_do_nothing(index_elements=["project_id", "trace_id"])
        .returning(Trace.id)
    )
    stored = db.scalars(
        select(Trace).where(Trace.project_id == project_id, Trace.trace_id == trace.trace_id)
    ).one()
    if trace.spans:
        rows = [
            {
                **s.model_dump(),
                "name": redact(s.name),
                "attributes": redact(s.attributes, fields),
                "id": uuid.uuid4(),
                "project_id": project_id,
                "trace_pk": stored.id,
            }
            for s in trace.spans
        ]
        db.execute(insert(Span).on_conflict_do_nothing(index_elements=["trace_pk", "span_id"]), rows)
    return stored, new_id is not None


def span_tree(db: Session, trace: Trace) -> list[SpanNode]:
    spans = db.scalars(
        select(Span).where(Span.trace_pk == trace.id).order_by(Span.started_at, Span.span_id)
    ).all()
    nodes = {s.span_id: SpanNode(s) for s in spans}
    roots: list[SpanNode] = []
    for node in nodes.values():
        parent = nodes.get(node.span.parent_id) if node.span.parent_id else None
        if parent is None or _reaches(nodes, parent.span, node.span.span_id):
            node.orphan = node.span.parent_id is not None
            roots.append(node)
        else:
            parent.children.append(node)
    return roots


def _reaches(nodes: dict[str, SpanNode], start: Span, target: str) -> bool:
    """True if walking up from `start` meets `target`: the spans form a loop and must not vanish."""
    seen: set[str] = set()
    current: Span | None = start
    while current is not None and current.span_id not in seen:
        if current.span_id == target:
            return True
        seen.add(current.span_id)
        parent = nodes.get(current.parent_id) if current.parent_id else None
        current = parent.span if parent else None
    return False
