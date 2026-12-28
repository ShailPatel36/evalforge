import uuid

from fastapi import APIRouter
from sqlalchemy import select

from evalforge.api.deps import Db, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, newest_first, paginate
from evalforge.api.schemas import VersionedOut
from evalforge.gates.policy import PolicyIn
from evalforge.gates.service import save_policy
from evalforge.models import GatePolicy
from evalforge.projects import get_owned

router = APIRouter(tags=["gates"])


@router.post("/gate-policies", status_code=201)
def new_policy(body: PolicyIn, db: Db, project_id: Writer) -> VersionedOut:
    return VersionedOut.model_validate(save_policy(db, project_id, body))


@router.get("/gate-policies")
def list_all(
    db: Db, project_id: Reader, name: str | None = None, limit: Limit = 50, cursor: Cursor = None
) -> Page[VersionedOut]:
    """Newest first."""
    query = select(GatePolicy).where(GatePolicy.project_id == project_id)
    if name is not None:
        query = query.where(GatePolicy.name == name)
    rows, after = paginate(db, query, newest_first(GatePolicy), limit, cursor, descending=True)
    return Page(items=[VersionedOut.model_validate(r) for r in rows], next_cursor=after)


@router.get("/gate-policies/{policy_id}")
def detail(policy_id: uuid.UUID, db: Db, project_id: Reader) -> VersionedOut:
    return VersionedOut.model_validate(get_owned(db, GatePolicy, policy_id, project_id))
