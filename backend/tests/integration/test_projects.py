import pytest
from sqlalchemy import func, select

from evalforge.errors import Conflict, NotFound, Unauthorized
from evalforge.models import ApiKey
from evalforge.projects import (
    archive_project,
    authenticate,
    create_api_key,
    create_project,
    list_projects,
    require_writable,
)


def test_archived_project_is_read_only(db):
    p = create_project(db, "Shop", "dev", "rag")
    archive_project(db, p.id)
    with pytest.raises(Conflict):
        require_writable(db, p.id)


def test_archived_project_is_hidden_unless_asked_for(db):
    p = create_project(db, "Shop", "dev", "rag")
    archive_project(db, p.id)
    assert list_projects(db) == []
    assert [x.id for x in list_projects(db, include_archived=True)] == [p.id]


def test_missing_project_is_not_found(db, project):
    with pytest.raises(NotFound):
        require_writable(db, type(project.id)(int=0))


def test_plain_key_is_never_stored(db, project):
    plain = create_api_key(db, project.id, {"read"})
    row = db.scalars(select(ApiKey)).one()
    assert plain not in (row.key_hash, str(row.id))
    principal = authenticate(db, plain)
    assert principal.project_id == project.id
    assert principal.scopes == {"read"}


def test_revoked_key_is_rejected(db, project):
    plain = create_api_key(db, project.id, {"read"})
    db.scalars(select(ApiKey)).one().revoked_at = func.now()
    db.flush()
    with pytest.raises(Unauthorized):
        authenticate(db, plain)


def test_unknown_key_is_rejected(db):
    with pytest.raises(Unauthorized):
        authenticate(db, "ef_nope")


def test_admin_key_has_no_project(db):
    assert authenticate(db, "test-admin-key").project_id is None


def test_blank_admin_key_never_matches(db, monkeypatch):
    from pydantic import SecretStr

    from evalforge.settings import get_settings

    monkeypatch.setattr(get_settings(), "admin_key", SecretStr(""))
    with pytest.raises(Unauthorized):
        authenticate(db, "")
