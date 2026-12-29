"""Turns a trace into a test case. A person proposes the case, and only an approved one enters a dataset."""

import json
import uuid
from collections.abc import Sequence
from hashlib import sha256
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.datasets.importer import CaseIn
from evalforge.datasets.service import add_case, to_case_in
from evalforge.errors import Conflict, InvalidInput
from evalforge.models import Case, CaseProposal, Dataset, DatasetVersion, Run, RunCase, Trace
from evalforge.projects import get_owned, require_writable
from evalforge.tracing.redact import has_secret, redact

_QUESTION_KEYS = ("input", "question", "query", "message", "prompt")


def _question(given: Any) -> str:
    """The text a user sent. Apps record it in many shapes; one that is not known is kept as JSON."""
    if isinstance(given, dict):
        given = next((given[k] for k in _QUESTION_KEYS if isinstance(given.get(k), str)), given)
    text = given if isinstance(given, str) else json.dumps(given, ensure_ascii=False) if given else ""
    if not text.strip():
        raise InvalidInput("This trace recorded no input, so there is no question to test")
    return text


def draft_case(db: Session, trace: Trace) -> tuple[CaseIn, uuid.UUID | None]:
    """A first version of the case, and the dataset it came from if the trace belongs to a run. The app's own
    answer is never offered as the expected one: it may be exactly what went wrong."""
    mark = sha256(str(trace.id).encode()).hexdigest()[:6]  # says nothing about where the case comes from
    source = db.execute(
        select(Case, DatasetVersion.dataset_id)
        .join(RunCase, RunCase.case_pk == Case.id)
        .join(Run, Run.id == RunCase.run_id)
        .join(DatasetVersion, DatasetVersion.id == Run.dataset_version_id)
        .where(RunCase.trace_pk == trace.id, RunCase.project_id == trace.project_id)
        .limit(1)
    ).first()
    if source is None:
        return CaseIn(case_id=f"case-{mark}", input=_question(trace.input)), None
    case = to_case_in(source[0])
    return case.model_copy(update={"case_id": f"{case.case_id[:190]}-{mark}"}), source[1]


def _clean(case: CaseIn, private: set[str]) -> CaseIn:
    given = case.model_dump(mode="json")
    # As it was typed: a secret that is quietly cut out would leave another test case than the person meant.
    if found := [name for name, value in given.items() if has_secret(value)]:
        message = "This looks like a password or a key. Remove it"
        raise InvalidInput(
            f"{message} from {', '.join(found)}", [{"field": f"case.{n}", "message": message} for n in found]
        )
    # Field by field, so that a project's private field called "input" cannot blank the question itself.
    body = {name: redact(value, private) for name, value in given.items()}
    if body["case_id"] != case.case_id:  # a changed ID would surprise people, and two IDs could become one
        message = "This looks like a personal detail or a key. Choose another ID"
        raise InvalidInput(message, [{"field": "case.case_id", "message": message}])
    return CaseIn.model_validate(body)


def propose_case(
    db: Session,
    project_id: uuid.UUID,
    trace_id: uuid.UUID,
    dataset_id: uuid.UUID,
    case: CaseIn,
    note: str,
    proposed_by: str,
) -> CaseProposal:
    trace = get_owned(db, Trace, trace_id, project_id)
    get_owned(db, Dataset, dataset_id, project_id)
    project = require_writable(db, project_id)
    made = CaseProposal(
        project_id=project_id,
        trace_pk=trace.id,
        dataset_id=dataset_id,
        body=_clean(case, {f.lower() for f in project.redact_fields}).model_dump(mode="json"),
        note=redact(note),
        proposed_by=proposed_by,
        status="proposed",
        decision_note="",
    )
    db.add(made)
    db.flush()
    db.refresh(made)
    return made


def _open(db: Session, project_id: uuid.UUID, proposal_id: uuid.UUID) -> CaseProposal:
    """Locked, so that two people cannot decide at the same time."""
    proposal = get_owned(db, CaseProposal, proposal_id, project_id)
    require_writable(db, project_id)
    db.refresh(proposal, with_for_update=True)
    if proposal.status != "proposed":
        raise Conflict(f"{proposal.decided_by} has already {proposal.status} this proposal")
    return proposal


def _decide(db: Session, proposal: CaseProposal, status: str, decided_by: str) -> CaseProposal:
    proposal.status = status
    proposal.decided_by = decided_by
    proposal.decided_at = func.now()
    db.flush()
    db.refresh(proposal)
    return proposal


def approve(
    db: Session, project_id: uuid.UUID, proposal_id: uuid.UUID, version_id: uuid.UUID, decided_by: str
) -> CaseProposal:
    """Adds the case to a draft. If that is refused, the proposal stays open."""
    proposal = _open(db, project_id, proposal_id)
    version = get_owned(db, DatasetVersion, version_id, project_id)
    if version.dataset_id != proposal.dataset_id:
        raise InvalidInput("Choose a version of the dataset that the case was proposed for")
    add_case(db, version_id, CaseIn.model_validate(proposal.body))
    proposal.version_id = version_id
    return _decide(db, proposal, "approved", decided_by)


def reject(
    db: Session, project_id: uuid.UUID, proposal_id: uuid.UUID, decided_by: str, note: str
) -> CaseProposal:
    proposal = _open(db, project_id, proposal_id)
    proposal.decision_note = redact(note)
    return _decide(db, proposal, "rejected", decided_by)


def lineage(db: Session, dataset_id: uuid.UUID, cases: Sequence[CaseIn]) -> dict[str, uuid.UUID]:
    """The trace behind each of these cases, by case ID. It is found by content, so a clone keeps it, and
    another case that happens to have the same ID does not get it."""
    bodies = {c.case_id: c.model_dump(mode="json") for c in cases}
    approved = db.scalars(
        select(CaseProposal)
        .where(
            CaseProposal.dataset_id == dataset_id,
            CaseProposal.status == "approved",
            CaseProposal.body["case_id"].astext.in_(bodies),
        )
        .order_by(CaseProposal.created_at, CaseProposal.id)
    )
    return {p.body["case_id"]: p.trace_pk for p in approved if bodies[p.body["case_id"]] == p.body}
