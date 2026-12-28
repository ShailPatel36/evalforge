from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text

from evalforge.adapters.base import SpanIn
from evalforge.models import Span, Trace
from evalforge.tracing.schema import TraceIn
from evalforge.tracing.service import ingest_trace, span_tree

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def span(span_id, parent=None, at=0, **attrs):
    return SpanIn(
        span_id=span_id,
        parent_id=parent,
        name=span_id,
        kind="other",
        started_at=T0 + timedelta(milliseconds=at),
        duration_ms=1,
        attributes=attrs,
    )


def trace(*spans, **kw):
    base = {"trace_id": "t1", "name": "chat", "started_at": T0, "duration_ms": 5, "spans": spans}
    return TraceIn(**base | kw)


def test_ingesting_twice_stores_once(db, project):
    t = trace(span("a"), span("b", "a"))
    first, created = ingest_trace(db, project.id, t)
    again, created_again = ingest_trace(db, project.id, t)
    assert (created, created_again, first.id) == (True, False, again.id)
    assert db.scalar(select(func.count()).select_from(Trace)) == 1
    assert db.scalar(select(func.count()).select_from(Span)) == 2


def test_same_span_listed_twice_in_one_trace_is_stored_once(db, project):
    ingest_trace(db, project.id, trace(span("a"), span("a")))
    assert db.scalar(select(func.count()).select_from(Span)) == 1


def test_stored_row_has_no_secret(db, project):
    project.redact_fields = ["customer_name"]
    t = trace(
        span("a", q="ana@example.com", customer_name="Ana Doe"),
        input={"text": "ana@example.com"},
        output="password=hunter2",
    )
    ingest_trace(db, project.id, t)
    stored = str(db.execute(text("select t::text, s::text from traces t join spans s on true")).all())
    for secret in ("ana@example.com", "Ana Doe", "hunter2"):
        assert secret not in stored


def test_children_nest_in_order(db, project):
    spans = [span("late", "root", 9), span("root"), span("early", "root", 2), span("leaf", "early", 3)]
    t, _ = ingest_trace(db, project.id, trace(*spans))
    (root,) = span_tree(db, t)
    assert [c.span.span_id for c in root.children] == ["early", "late"]
    assert root.children[0].children[0].span.span_id == "leaf"


def test_orphan_span_still_shows(db, project):
    t, _ = ingest_trace(db, project.id, trace(span("a", "missing")))
    (node,) = span_tree(db, t)
    assert node.orphan


def test_spans_that_point_at_each_other_still_show(db, project):
    t, _ = ingest_trace(db, project.id, trace(span("a", "b"), span("b", "a")))

    def count(nodes):
        return sum(1 + count(n.children) for n in nodes)

    assert count(span_tree(db, t)) == 2


def test_same_trace_id_in_two_projects_is_two_traces(db, project):
    from evalforge.projects import create_project

    other = create_project(db, "Other", "dev", "llm")
    assert ingest_trace(db, project.id, trace())[1] and ingest_trace(db, other.id, trace())[1]
