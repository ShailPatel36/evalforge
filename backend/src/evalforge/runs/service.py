import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalforge.errors import Conflict
from evalforge.hashing import content_hash
from evalforge.models import Case, DatasetVersion, ExperimentConfig, Run, RunCase
from evalforge.projects import get_owned, require_writable

CASE_STATUSES = ("pending", "running", "succeeded", "app_failed", "skipped")
FINISHED = ("completed", "failed", "cancelled")


class RunLimits(BaseModel):
    """Ceilings are checked before each case, so a run can pass one by up to `concurrency` cases."""

    model_config = ConfigDict(extra="forbid")

    concurrency: int = Field(default=4, ge=1, le=32)
    timeout_s: float = Field(default=30, gt=0, le=600)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_cost_usd: Decimal | None = Field(default=None, gt=0, description="App plus judge, estimated")
    max_tokens: int | None = Field(default=None, gt=0, description="App tokens only")
    case_limit: int | None = Field(default=None, gt=0)


def create_run(
    db: Session,
    project_id: uuid.UUID,
    dataset_version_id: uuid.UUID,
    config_id: uuid.UUID,
    limits: RunLimits,
    idempotency_key: str,
) -> Run:
    require_writable(db, project_id)
    version = get_owned(db, DatasetVersion, dataset_version_id, project_id)
    get_owned(db, ExperimentConfig, config_id, project_id)
    if version.status != "published":
        raise Conflict("Publish the dataset version before running it")
    body = limits.model_dump(mode="json")
    digest = content_hash([str(dataset_version_id), str(config_id), body])

    new_id = db.scalar(
        insert(Run)
        .values(
            id=uuid.uuid4(),
            project_id=project_id,
            dataset_version_id=dataset_version_id,
            config_id=config_id,
            limits=body,
            idempotency_key=idempotency_key,
            request_hash=digest,
            status="queued",
            cancel_requested=False,
        )
        .on_conflict_do_nothing(index_elements=["project_id", "idempotency_key"])
        .returning(Run.id)
    )
    if new_id is None:
        existing = db.scalars(
            select(Run).where(Run.project_id == project_id, Run.idempotency_key == idempotency_key)
        ).one()
        if existing.request_hash != digest:
            raise Conflict("This Idempotency-Key was already used for a different run")
        return existing

    cases = db.execute(
        select(Case.id, Case.case_id)
        .where(Case.version_id == dataset_version_id)
        .order_by(Case.case_id)
        .limit(limits.case_limit)
    )
    db.add_all(RunCase(project_id=project_id, run_id=new_id, case_pk=c.id, case_id=c.case_id) for c in cases)
    db.flush()
    return db.get_one(Run, new_id)


def skip_unfinished(db: Session, run_id: uuid.UUID) -> None:
    db.execute(
        update(RunCase)
        .where(RunCase.run_id == run_id, RunCase.status.in_(["pending", "running"]))
        .values(status="skipped")
    )


def request_cancel(db: Session, run_id: uuid.UUID) -> Run:
    """A queued run is cancelled at once. A running one stops before its next case."""
    run = get_owned(db, Run, run_id)
    was_queued = db.scalar(
        update(Run)
        .where(Run.id == run_id, Run.status == "queued")
        .values(status="cancelled", stop_reason="cancelled", cancel_requested=True, finished_at=func.now())
        .returning(Run.id)
    )
    if was_queued:
        skip_unfinished(db, run_id)
    else:
        db.execute(update(Run).where(Run.id == run_id, Run.status == "running").values(cancel_requested=True))
    db.refresh(run)
    return run


def run_progress(db: Session, run_id: uuid.UUID) -> dict[str, int]:
    counted = db.execute(
        select(RunCase.status, func.count()).where(RunCase.run_id == run_id).group_by(RunCase.status)
    )
    counts = {status: n for status, n in counted}
    return {"total": sum(counts.values())} | {s: counts.get(s, 0) for s in CASE_STATUSES}
