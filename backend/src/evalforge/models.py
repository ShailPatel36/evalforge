"""Database tables. PostgreSQL is the source of truth for every state change."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Text

from evalforge.db import Base

Json = JSONB(none_as_null=True)
Money = Numeric(18, 9)


def _one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} in ({allowed})", name=column)


class Row:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Owned(Row):
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)


class Project(Row, Base):
    __tablename__ = "projects"
    __table_args__ = (_one_of("app_type", "llm", "rag", "agent"),)

    name: Mapped[str] = mapped_column(Text)
    environment: Mapped[str] = mapped_column(Text)
    app_type: Mapped[str] = mapped_column(Text)
    redact_fields: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiKey(Owned, Base):
    __tablename__ = "api_keys"

    key_hash: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text, default="", server_default="")
    last4: Mapped[str] = mapped_column(Text, default="", server_default="")
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BrowserSession(Row, Base):
    """Belongs to one API key, or to the admin key when `admin_digest` is set."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("api_keys.id"))
    admin_digest: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Dataset(Owned, Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    name: Mapped[str] = mapped_column(Text)


class DatasetVersion(Owned, Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "number"),
        _one_of("status", "draft", "published"),
        _one_of("split", "train", "calibration", "holdout"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id"))
    number: Mapped[int]
    status: Mapped[str] = mapped_column(Text, default="draft")
    split: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    case_count: Mapped[int]


class Case(Owned, Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("version_id", "case_id"),
        _one_of("difficulty", "easy", "medium", "hard"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    case_id: Mapped[str] = mapped_column(Text)
    input: Mapped[str] = mapped_column(Text)
    expected_output: Mapped[str | None] = mapped_column(Text)
    reference_context: Mapped[list[dict[str, Any]]] = mapped_column(Json)
    expected_tool_calls: Mapped[list[dict[str, Any]] | None] = mapped_column(Json)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    difficulty: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", Json)


class Trace(Owned, Base):
    __tablename__ = "traces"
    __table_args__ = (
        UniqueConstraint("project_id", "trace_id"),
        Index(None, "project_id", "started_at"),
        _one_of("status", "ok", "error"),
    )

    trace_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_ms: Mapped[float]
    status: Mapped[str] = mapped_column(Text)
    input: Mapped[Any] = mapped_column(Json, nullable=True)
    output: Mapped[Any] = mapped_column(Json, nullable=True)
    model: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[dict[str, Any]] = mapped_column(Json)
    simulated: Mapped[bool]


class Span(Owned, Base):
    __tablename__ = "spans"
    __table_args__ = (UniqueConstraint("trace_pk", "span_id"), _one_of("status", "ok", "error"))

    trace_pk: Mapped[uuid.UUID] = mapped_column(ForeignKey("traces.id"))
    span_id: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[float]
    status: Mapped[str] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(Json)


class EvaluatorVersion(Owned, Base):
    __tablename__ = "evaluator_versions"
    __table_args__ = (UniqueConstraint("project_id", "name", "version"),)

    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    definition: Mapped[dict[str, Any]] = mapped_column(Json)


class ExperimentConfig(Owned, Base):
    __tablename__ = "experiment_configs"
    __table_args__ = (UniqueConstraint("project_id", "name", "version"),)

    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int]
    content_hash: Mapped[str] = mapped_column(Text)
    body: Mapped[dict[str, Any]] = mapped_column(Json)


class Run(Owned, Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key"),
        Index(None, "project_id", "created_at"),
        _one_of("status", "queued", "running", "completed", "failed", "cancelled"),
    )

    dataset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiment_configs.id"))
    limits: Mapped[dict[str, Any]] = mapped_column(Json)
    idempotency_key: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="queued", index=True)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    pricing_version: Mapped[str | None] = mapped_column(Text)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunCase(Owned, Base):
    __tablename__ = "run_cases"
    __table_args__ = (
        UniqueConstraint("run_id", "case_id"),
        _one_of("status", "pending", "running", "succeeded", "app_failed", "skipped"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id"))
    case_pk: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"))
    case_id: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending")
    output: Mapped[str | None] = mapped_column(Text)
    response: Mapped[dict[str, Any] | None] = mapped_column(Json)
    latency_ms: Mapped[float | None]
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    app_cost_usd: Mapped[Decimal | None] = mapped_column(Money)
    error_kind: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    trace_pk: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("traces.id"))
    simulated: Mapped[bool] = mapped_column(default=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationResult(Owned, Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("run_case_id", "evaluator_version_id"),
        _one_of("status", "pass", "fail", "error", "not_applicable"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id"), index=True)
    run_case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("run_cases.id"))
    evaluator_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluator_versions.id"))
    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    score: Mapped[float | None]
    rationale: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(Json)
    judge_cost_usd: Mapped[Decimal | None] = mapped_column(Money)
    judge_latency_ms: Mapped[float | None]
    simulated: Mapped[bool]


class GatePolicy(Owned, Base):
    __tablename__ = "gate_policies"
    __table_args__ = (UniqueConstraint("project_id", "name", "version"),)

    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int]
    content_hash: Mapped[str] = mapped_column(Text)
    body: Mapped[dict[str, Any]] = mapped_column(Json)


class GateResult(Owned, Base):
    __tablename__ = "gate_results"

    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gate_policies.id"))
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    candidate_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id"), index=True)
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"))
    candidate_config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiment_configs.id"))
    baseline_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("experiment_configs.id"))
    passed: Mapped[bool]
    checks: Mapped[list[dict[str, Any]]] = mapped_column(Json)
    simulated: Mapped[bool]
