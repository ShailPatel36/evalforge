import uuid

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from evalforge import proposals
from evalforge.api.deps import Db, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, newest_first, paginate
from evalforge.api.schemas import (
    ApprovalIn,
    CaseDraft,
    ProposalIn,
    ProposalOut,
    ProposalStatus,
    RejectionIn,
)
from evalforge.models import CaseProposal, Dataset, DatasetVersion, Trace
from evalforge.projects import get_owned

router = APIRouter(tags=["proposals"])


def _out(db: Session, rows: list[CaseProposal]) -> list[ProposalOut]:
    names = {
        i: n
        for i, n in db.execute(
            select(Dataset.id, Dataset.name).where(Dataset.id.in_({p.dataset_id for p in rows}))
        )
    }
    numbers = {
        i: n
        for i, n in db.execute(
            select(DatasetVersion.id, DatasetVersion.number).where(
                DatasetVersion.id.in_({p.version_id for p in rows if p.version_id})
            )
        )
    }
    return [
        ProposalOut.model_validate(
            {
                "id": p.id,
                "trace_id": p.trace_pk,
                "dataset_id": p.dataset_id,
                "dataset_name": names[p.dataset_id],
                "case": p.body,
                "note": p.note,
                "proposed_by": p.proposed_by,
                "created_at": p.created_at,
                "status": p.status,
                "decided_by": p.decided_by,
                "decision_note": p.decision_note,
                "decided_at": p.decided_at,
                "version_id": p.version_id,
                "version_number": numbers.get(p.version_id) if p.version_id else None,
            }
        )
        for p in rows
    ]


@router.get("/traces/{trace_id}/case-draft")
def draft(trace_id: uuid.UUID, db: Db, project_id: Reader) -> CaseDraft:
    """A test case to start from. A trace from a run gives that run's case, under a new ID."""
    case, dataset_id = proposals.draft_case(db, get_owned(db, Trace, trace_id, project_id))
    return CaseDraft(case=case, dataset_id=dataset_id)


@router.post("/case-proposals", status_code=201)
def new(body: ProposalIn, db: Db, project_id: Writer) -> ProposalOut:
    """Proposes a test case. It enters the dataset only when somebody approves it."""
    made = proposals.propose_case(
        db, project_id, body.trace_id, body.dataset_id, body.case, body.note, body.proposed_by
    )
    return _out(db, [made])[0]


@router.get("/case-proposals")
def list_all(
    db: Db,
    project_id: Reader,
    status: ProposalStatus | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
) -> Page[ProposalOut]:
    """Newest first."""
    query = select(CaseProposal).where(CaseProposal.project_id == project_id)
    if status:
        query = query.where(CaseProposal.status == status)
    rows, after = paginate(db, query, newest_first(CaseProposal), limit, cursor, descending=True)
    return Page(items=_out(db, list(rows)), next_cursor=after)


@router.get("/case-proposals/{proposal_id}")
def detail(proposal_id: uuid.UUID, db: Db, project_id: Reader) -> ProposalOut:
    return _out(db, [get_owned(db, CaseProposal, proposal_id, project_id)])[0]


@router.post("/case-proposals/{proposal_id}/approve")
def approve(proposal_id: uuid.UUID, body: ApprovalIn, db: Db, project_id: Writer) -> ProposalOut:
    """Adds the case to a draft version of its dataset."""
    return _out(db, [proposals.approve(db, project_id, proposal_id, body.version_id, body.decided_by)])[0]


@router.post("/case-proposals/{proposal_id}/reject")
def reject(proposal_id: uuid.UUID, body: RejectionIn, db: Db, project_id: Writer) -> ProposalOut:
    return _out(db, [proposals.reject(db, project_id, proposal_id, body.decided_by, body.decision_note)])[0]
