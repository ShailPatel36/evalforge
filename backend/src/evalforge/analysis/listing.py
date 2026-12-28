"""Short summaries for a page of runs, in a fixed number of queries however many runs there are."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from evalforge.models import (
    Dataset,
    DatasetVersion,
    EvaluationResult,
    ExperimentConfig,
    GateResult,
    Run,
    RunCase,
)
from evalforge.runs.service import CASE_STATUSES


class NamedVersion(BaseModel):
    name: str
    version: int


class Scored(BaseModel):
    passed: int
    scored: int


class RunListItem(BaseModel):
    id: uuid.UUID
    status: str
    stop_reason: str | None
    created_at: datetime
    finished_at: datetime | None
    dataset_version_id: uuid.UUID
    dataset: NamedVersion
    config: NamedVersion
    progress: dict[str, int]
    evaluators: dict[str, Scored]
    gate: Literal["pass", "fail"] | None  # the latest decision with this run as the candidate
    simulated: bool


def list_items(db: Session, runs: Sequence[Run]) -> list[RunListItem]:
    ids = [r.id for r in runs]
    datasets = {
        row.id: NamedVersion(name=row.name, version=row.number)
        for row in db.execute(
            select(DatasetVersion.id, Dataset.name, DatasetVersion.number)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(DatasetVersion.id.in_({r.dataset_version_id for r in runs}))
        )
    }
    configs = {
        c.id: c
        for c in db.scalars(
            select(ExperimentConfig).where(ExperimentConfig.id.in_({r.config_id for r in runs}))
        )
    }
    cases: dict[uuid.UUID, dict[str, int]] = {i: {} for i in ids}
    results: dict[uuid.UUID, dict[str, dict[str, int]]] = {i: {} for i in ids}
    simulated: set[uuid.UUID] = set()
    for run_id, status, n, fake in db.execute(
        select(RunCase.run_id, RunCase.status, func.count(), func.bool_or(RunCase.simulated))
        .where(RunCase.run_id.in_(ids))
        .group_by(RunCase.run_id, RunCase.status)
    ):
        cases[run_id][status] = n
        simulated |= {run_id} if fake else set()
    for run_id, name, status, n, fake in db.execute(
        select(
            EvaluationResult.run_id,
            EvaluationResult.name,
            EvaluationResult.status,
            func.count(),
            func.bool_or(EvaluationResult.simulated),
        )
        .where(EvaluationResult.run_id.in_(ids))
        .group_by(EvaluationResult.run_id, EvaluationResult.name, EvaluationResult.status)
    ):
        results[run_id].setdefault(name, {})[status] = n
        simulated |= {run_id} if fake else set()
    gates = {
        row.candidate_run_id: row.passed
        for row in db.execute(
            select(GateResult.candidate_run_id, GateResult.passed)
            .where(GateResult.candidate_run_id.in_(ids))
            .ext(distinct_on(GateResult.candidate_run_id))
            .order_by(GateResult.candidate_run_id, GateResult.created_at.desc(), GateResult.id.desc())
        )
    }

    def scored(run: Run, name: str) -> Scored:
        counts = results[run.id].get(name, {})
        passed = counts.get("pass", 0)
        return Scored(passed=passed, scored=passed + counts.get("fail", 0))

    return [
        RunListItem(
            id=r.id,
            status=r.status,
            stop_reason=r.stop_reason,
            created_at=r.created_at,
            finished_at=r.finished_at,
            dataset_version_id=r.dataset_version_id,
            dataset=datasets[r.dataset_version_id],
            config=NamedVersion(name=configs[r.config_id].name, version=configs[r.config_id].version),
            progress={"total": sum(cases[r.id].values())} | {s: cases[r.id].get(s, 0) for s in CASE_STATUSES},
            evaluators={
                e["name"]: scored(r, e["name"])
                for e in sorted(configs[r.config_id].body["evaluators"], key=lambda e: e["name"])
            },
            gate=None if r.id not in gates else "pass" if gates[r.id] else "fail",
            simulated=r.id in simulated,
        )
        for r in runs
    ]
