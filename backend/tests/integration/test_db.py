import pytest
from sqlalchemy import text

from evalforge.db import session_scope


def test_database_is_migrated(db):
    assert db.execute(text("select version_num from alembic_version")).scalar_one()


def test_session_scope_rolls_back_on_error(db):
    with session_scope() as s:
        s.execute(text("create table if not exists scratch_t (n int)"))
    with pytest.raises(RuntimeError), session_scope() as s:
        s.execute(text("insert into scratch_t values (1)"))
        raise RuntimeError
    assert db.execute(text("select count(*) from scratch_t")).scalar_one() == 0
    db.rollback()
    with session_scope() as s:
        s.execute(text("drop table scratch_t"))
