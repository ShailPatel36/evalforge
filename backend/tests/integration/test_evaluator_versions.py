from sqlalchemy import func, select

from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators, ensure_version
from evalforge.models import EvaluatorVersion


def build(pattern):
    return build_evaluators([EvaluatorSpec(name="regex", params={"pattern": pattern})], None)[0]


def test_same_evaluator_is_stored_once_and_a_change_makes_a_new_version(db, project):
    a = ensure_version(db, project.id, build("a"))
    assert ensure_version(db, project.id, build("a")).id == a.id
    b = ensure_version(db, project.id, build("b"))
    assert b.id != a.id and b.definition["params"] == {"pattern": "b"}
    assert db.scalar(select(func.count()).select_from(EvaluatorVersion)) == 2
