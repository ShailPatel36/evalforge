import pytest

from evalforge.tracing.sdk import Tracer


def test_spans_nest():
    t = Tracer("answer")
    with t.span("agent", "agent"), t.span("search", "retrieval") as s:
        s.set("k", 3)
    outer, inner = sorted(t.to_trace().spans, key=lambda s: s.name)
    assert (outer.name, outer.parent_id) == ("agent", None)
    assert (inner.parent_id, inner.attributes) == (outer.span_id, {"k": 3})


def test_sdk_marks_failed_span_and_reraises():
    t = Tracer("answer")
    with pytest.raises(ValueError), t.span("tool", "tool"):
        raise ValueError("boom")
    trace = t.to_trace()
    assert trace.status == "error"
    assert trace.spans[0].status == "error"
    assert trace.spans[0].attributes["error"] == "ValueError: boom"


def test_sibling_after_a_failure_is_not_nested_under_it():
    t = Tracer("answer")
    with pytest.raises(ValueError), t.span("first", "tool"):
        raise ValueError
    with t.span("second", "tool"):
        pass
    assert [s.parent_id for s in t.to_trace().spans] == [None, None]
