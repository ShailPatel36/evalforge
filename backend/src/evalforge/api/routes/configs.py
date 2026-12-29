import uuid

from fastapi import APIRouter
from sqlalchemy import select

from evalforge.api.deps import Caller, Db, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, newest_first, paginate
from evalforge.api.schemas import EvaluatorInfo, VersionedOut
from evalforge.evaluators.registry import catalogue
from evalforge.experiments import ConfigIn, save_config
from evalforge.models import ExperimentConfig
from evalforge.projects import get_owned

router = APIRouter(tags=["configs"])


@router.post("/configs", status_code=201)
def new_config(body: ConfigIn, db: Db, project_id: Writer) -> VersionedOut:
    return VersionedOut.model_validate(save_config(db, project_id, body))


@router.get("/configs")
def list_all(
    db: Db, project_id: Reader, name: str | None = None, limit: Limit = 50, cursor: Cursor = None
) -> Page[VersionedOut]:
    """Newest first."""
    query = select(ExperimentConfig).where(ExperimentConfig.project_id == project_id)
    if name is not None:
        query = query.where(ExperimentConfig.name == name)
    rows, after = paginate(db, query, newest_first(ExperimentConfig), limit, cursor, descending=True)
    return Page(items=[VersionedOut.model_validate(r) for r in rows], next_cursor=after)


@router.get("/configs/{config_id}")
def detail(config_id: uuid.UUID, db: Db, project_id: Reader) -> VersionedOut:
    return VersionedOut.model_validate(get_owned(db, ExperimentConfig, config_id, project_id))


@router.get("/evaluators")
def evaluators(_: Caller) -> list[EvaluatorInfo]:
    """Every evaluator a config can name, with the settings it accepts."""
    return [
        EvaluatorInfo(
            name=e.name,
            kind=kind,
            description=((e.__doc__ or "").strip() or "No description.").splitlines()[0],
            params_schema=e.Params.model_json_schema(),
        )
        for kind, e in catalogue()
    ]
