import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.hashing import content_hash
from evalforge.models import ExperimentConfig, GatePolicy, Project


def save_versioned[T: (ExperimentConfig, GatePolicy)](
    db: Session, model: type[T], project_id: uuid.UUID, name: str, body: dict[str, Any]
) -> T:
    """Store an immutable document. The same content returns the same row; any change is a new version."""
    digest = content_hash(body)
    # Locking the project keeps two simultaneous saves from taking the same version number.
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    same_name = (model.project_id == project_id, model.name == name)
    existing = db.scalars(select(model).where(*same_name, model.content_hash == digest)).one_or_none()
    if existing:
        return existing
    latest = db.scalar(select(func.max(model.version)).where(*same_name))
    row = model(project_id=project_id, name=name, version=(latest or 0) + 1, content_hash=digest, body=body)
    db.add(row)
    db.flush()
    return row
