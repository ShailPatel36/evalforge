import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select

from evalforge.api.deps import Db, require_admin
from evalforge.api.paging import Cursor, Limit, Page, paginate
from evalforge.api.schemas import ApiKeyIn, ApiKeyOut, ProjectIn, ProjectOut
from evalforge.models import Project
from evalforge.projects import archive_project, create_api_key, create_project

router = APIRouter(prefix="/projects", tags=["projects"], dependencies=[Depends(require_admin)])


@router.post("", status_code=201)
def create(body: ProjectIn, db: Db) -> ProjectOut:
    project = create_project(db, body.name, body.environment, body.app_type, body.redact_fields)
    return ProjectOut.model_validate(project)


@router.get("")
def list_all(
    db: Db, include_archived: bool = False, limit: Limit = 50, cursor: Cursor = None
) -> Page[ProjectOut]:
    query = select(Project)
    if not include_archived:
        query = query.where(Project.archived_at.is_(None))
    rows, after = paginate(db, query, [(Project.name, str), (Project.id, uuid.UUID)], limit, cursor)
    return Page(items=[ProjectOut.model_validate(r) for r in rows], next_cursor=after)


@router.post("/{project_id}/archive")
def archive(project_id: uuid.UUID, db: Db) -> ProjectOut:
    return ProjectOut.model_validate(archive_project(db, project_id))


@router.post("/{project_id}/api-keys", status_code=201)
def create_key(project_id: uuid.UUID, body: ApiKeyIn, db: Db) -> ApiKeyOut:
    return ApiKeyOut(key=create_api_key(db, project_id, body.scopes))
