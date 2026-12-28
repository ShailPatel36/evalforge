import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.adapters.registry import AdapterSpec
from evalforge.errors import InvalidInput
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators
from evalforge.hashing import content_hash
from evalforge.llm.mock import MockLLM
from evalforge.models import ExperimentConfig, Project
from evalforge.projects import require_writable
from evalforge.tracing.redact import has_secret


class ConfigIn(BaseModel):
    """What was tested and how it was scored. Model, prompt, retrieval and tools are a record of the
    app's setup: EvalForge does not send them to the app."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    adapter: AdapterSpec
    model: str
    prompt_version: str = ""
    prompt_text: str = ""
    retrieval: dict[str, Any] = {}
    tools: list[Any] = []
    evaluators: list[EvaluatorSpec] = Field(min_length=1)
    seed: int | None = None


def save_config(db: Session, project_id: uuid.UUID, cfg: ConfigIn) -> ExperimentConfig:
    """Store a config. The same content returns the same row; any change makes a new version."""
    require_writable(db, project_id)
    body = cfg.model_dump(mode="json")
    if has_secret(body):
        raise InvalidInput("The config contains a secret. Name an environment variable in auth_env instead.")
    build_evaluators(cfg.evaluators, MockLLM(str))  # checks names and settings; nothing is called
    digest = content_hash(body)

    # Locking the project keeps two simultaneous saves from taking the same version number.
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    same_name = (ExperimentConfig.project_id == project_id, ExperimentConfig.name == cfg.name)
    existing = db.scalars(
        select(ExperimentConfig).where(*same_name, ExperimentConfig.content_hash == digest)
    ).one_or_none()
    if existing:
        return existing
    latest = db.scalar(select(func.max(ExperimentConfig.version)).where(*same_name))
    config = ExperimentConfig(
        project_id=project_id, name=cfg.name, version=(latest or 0) + 1, content_hash=digest, body=body
    )
    db.add(config)
    db.flush()
    return config
