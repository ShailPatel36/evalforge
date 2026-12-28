import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from evalforge.datasets.importer import CaseIn
from evalforge.datasets.service import (
    add_case,
    clone_version,
    create_dataset,
    create_version,
    publish_version,
)
from evalforge.errors import Conflict, InvalidInput
from evalforge.models import Case
from evalforge.projects import archive_project

CASES = [CaseIn(case_id="a", input="one"), CaseIn(case_id="b", input="two", tags=["vip"])]


@pytest.fixture
def version(db, project):
    ds = create_dataset(db, project.id, "support")
    return create_version(db, ds.id, "holdout", CASES)


def case_ids(db, version):
    return db.scalars(select(Case.case_id).where(Case.version_id == version.id).order_by(Case.case_id)).all()


def test_draft_accepts_a_new_case_and_its_hash_changes(db, version):
    before = version.content_hash
    add_case(db, version.id, CaseIn(case_id="c", input="three"))
    assert case_ids(db, version) == ["a", "b", "c"]
    assert version.content_hash != before


def test_adding_a_duplicate_case_conflicts(db, version):
    with pytest.raises(Conflict):
        add_case(db, version.id, CASES[0])


def test_published_version_rejects_add_case(db, version):
    publish_version(db, version.id)
    with pytest.raises(Conflict):
        add_case(db, version.id, CaseIn(case_id="c", input="three"))


@pytest.mark.parametrize(
    "sql",
    [
        "update cases set input = 'changed'",
        "delete from cases",
        "update dataset_versions set status = 'draft'",
        "delete from dataset_versions",
    ],
)
def test_published_rows_are_locked_in_the_database(db, version, sql):
    publish_version(db, version.id)
    db.commit()
    with pytest.raises(DBAPIError, match="published"):
        db.execute(text(sql))


def test_clone_is_an_editable_draft_with_same_cases(db, version):
    publish_version(db, version.id)
    copy = clone_version(db, version.id)
    assert (copy.number, copy.status, copy.split) == (2, "draft", "holdout")
    assert copy.content_hash == version.content_hash
    assert case_ids(db, copy) == ["a", "b"]
    add_case(db, copy.id, CaseIn(case_id="c", input="three"))
    assert case_ids(db, version) == ["a", "b"]


def test_empty_version_cannot_be_published(db, project):
    ds = create_dataset(db, project.id, "empty")
    v = create_version(db, ds.id, "train", [])
    with pytest.raises(InvalidInput):
        publish_version(db, v.id)


def test_archived_project_rejects_dataset_writes(db, project, version):
    archive_project(db, project.id)
    with pytest.raises(Conflict):
        publish_version(db, version.id)


def test_same_dataset_name_twice_conflicts(db, project):
    create_dataset(db, project.id, "support")
    with pytest.raises(Conflict):
        create_dataset(db, project.id, "support")
