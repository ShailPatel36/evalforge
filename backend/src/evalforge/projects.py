import hashlib
import hmac
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.errors import Conflict, NotFound, Unauthorized
from evalforge.models import ApiKey, Owned, Project
from evalforge.settings import get_settings

Scope = Literal["read", "write", "ingest"]
ALL_SCOPES: frozenset[str] = frozenset({"read", "write", "ingest"})


@dataclass(frozen=True)
class Principal:
    project_id: uuid.UUID | None  # None means admin
    scopes: frozenset[str]


def create_project(
    db: Session, name: str, environment: str, app_type: str, redact_fields: Sequence[str] = ()
) -> Project:
    project = Project(
        name=name, environment=environment, app_type=app_type, redact_fields=list(redact_fields)
    )
    db.add(project)
    db.flush()
    return project


def list_projects(db: Session, include_archived: bool = False) -> Sequence[Project]:
    query = select(Project).order_by(Project.created_at, Project.id)
    if not include_archived:
        query = query.where(Project.archived_at.is_(None))
    return db.scalars(query).all()


def get_project(db: Session, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise NotFound("Project not found")
    return project


def require_writable(db: Session, project_id: uuid.UUID) -> Project:
    project = get_project(db, project_id)
    if project.archived_at is not None:
        raise Conflict("This project is archived and read-only")
    return project


def archive_project(db: Session, project_id: uuid.UUID) -> Project:
    project = get_project(db, project_id)
    if project.archived_at is None:
        project.archived_at = func.now()
        db.flush()
        db.refresh(project)
    return project


def get_owned[T: Owned](
    db: Session, model: type[T], row_id: uuid.UUID, project_id: uuid.UUID | None = None
) -> T:
    """Load a project-owned row. A row in another project looks exactly like a missing one."""
    row = db.get(model, row_id)
    if row is None or (project_id is not None and row.project_id != project_id):
        raise NotFound(f"{model.__name__} not found")
    return row


def digest(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def create_api_key(db: Session, project_id: uuid.UUID, scopes: set[Scope], name: str = "") -> str:
    require_writable(db, project_id)
    plain = f"ef_{secrets.token_urlsafe(32)}"
    db.add(
        ApiKey(
            project_id=project_id, key_hash=digest(plain), name=name, last4=plain[-4:], scopes=sorted(scopes)
        )
    )
    db.flush()
    return plain


def revoke_api_key(db: Session, project_id: uuid.UUID, key_id: uuid.UUID) -> ApiKey:
    """Allowed in an archived project too: a leaked key must always be stoppable."""
    key = get_owned(db, ApiKey, key_id, project_id)
    if key.revoked_at is None:
        key.revoked_at = func.now()
        db.flush()
        db.refresh(key)
    return key


def is_admin_key(plain_key: str) -> bool:
    admin = get_settings().admin_key.get_secret_value()
    return bool(admin) and hmac.compare_digest(plain_key.encode("utf-8"), admin.encode("utf-8"))


def find_key(db: Session, plain_key: str) -> ApiKey:
    key = db.scalars(
        select(ApiKey).where(ApiKey.key_hash == digest(plain_key), ApiKey.revoked_at.is_(None))
    ).one_or_none()
    if key is None:
        raise Unauthorized("Missing or unknown API key")
    return key


def authenticate(db: Session, plain_key: str) -> Principal:
    if is_admin_key(plain_key):
        return Principal(None, ALL_SCOPES)
    key = find_key(db, plain_key)
    return Principal(key.project_id, frozenset(key.scopes))
