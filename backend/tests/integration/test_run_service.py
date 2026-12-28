import uuid

import pytest
from sqlalchemy import select

from evalforge.datasets.service import create_dataset, create_version
from evalforge.errors import Conflict, NotFound
from evalforge.models import RunCase
from evalforge.projects import create_project
from evalforge.runs.service import RunLimits, create_run, request_cancel, run_progress
from tests.integration.helpers import make_cases, make_config, make_dataset, make_run


def case_ids(db, run):
    return db.scalars(select(RunCase.case_id).where(RunCase.run_id == run.id).order_by(RunCase.case_id)).all()


def test_run_needs_published_dataset(db, project):
    draft = create_version(db, create_dataset(db, project.id, "d").id, "train", make_cases(1))
    with pytest.raises(Conflict):
        create_run(db, project.id, draft.id, make_config(db, project).id, RunLimits(), "k")


def test_same_idempotency_key_returns_same_run(db, project):
    run = make_run(db, project)
    again = create_run(db, project.id, run.dataset_version_id, run.config_id, RunLimits(concurrency=1), "k")
    assert again.id == run.id and len(case_ids(db, run)) == 10


def test_same_key_with_different_request_conflicts(db, project):
    run = make_run(db, project)
    with pytest.raises(Conflict):
        create_run(db, project.id, run.dataset_version_id, run.config_id, RunLimits(concurrency=2), "k")


def test_run_creates_one_pending_row_per_case(db, project):
    run = make_run(db, project)
    assert run.status == "queued" and run_progress(db, run.id) == {
        "total": 10,
        "pending": 10,
        "running": 0,
        "succeeded": 0,
        "app_failed": 0,
        "skipped": 0,
    }


def test_case_limit_takes_first_cases_in_id_order(db, project):
    run = make_run(db, project, cases=list(reversed(make_cases(10))), case_limit=3)
    assert case_ids(db, run) == ["c000", "c001", "c002"]


def test_dataset_from_other_project_is_not_found(db, project):
    other = create_project(db, "Other", "dev", "llm")
    version = make_dataset(db, other, make_cases(1))
    with pytest.raises(NotFound):
        create_run(db, project.id, version.id, make_config(db, project).id, RunLimits(), "k")


def test_config_from_other_project_is_not_found(db, project):
    other = create_project(db, "Other", "dev", "llm")
    version = make_dataset(db, project, make_cases(1))
    with pytest.raises(NotFound):
        create_run(db, project.id, version.id, make_config(db, other).id, RunLimits(), "k")


def test_cancelling_a_queued_run_is_immediate(db, project):
    run = make_run(db, project)
    request_cancel(db, run.id)
    db.refresh(run)
    assert run.status == "cancelled" and run_progress(db, run.id)["skipped"] == 10


def test_cancelling_an_unknown_run_is_not_found(db):
    with pytest.raises(NotFound):
        request_cancel(db, uuid.uuid4())


@pytest.mark.parametrize(
    "bad", [{"concurrency": 0}, {"timeout_s": 0}, {"max_retries": -1}, {"case_limit": 0}]
)
def test_limits_are_checked(bad):
    with pytest.raises(ValueError):
        RunLimits(**bad)
