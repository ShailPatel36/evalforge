import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from evalforge.adapters.registry import AdapterSpec, RestSpec
from evalforge.errors import InvalidInput
from evalforge.evaluators.base import EvaluatorSpec
from evalforge.evaluators.registry import build_evaluators
from evalforge.llm.mock import MockLLM
from evalforge.models import ExperimentConfig
from evalforge.projects import require_writable
from evalforge.tracing.redact import has_secret, url_has_secret
from evalforge.versioned import save_versioned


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
    if isinstance(cfg.adapter, RestSpec) and url_has_secret(cfg.adapter.url):
        raise InvalidInput("The adapter URL contains a credential. Use auth_env to send one instead.")
    build_evaluators(cfg.evaluators, MockLLM(str))  # checks names and settings; nothing is called
    return save_versioned(db, ExperimentConfig, project_id, cfg.name, body)
