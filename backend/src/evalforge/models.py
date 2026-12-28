"""Database tables. PostgreSQL is the source of truth for every state change."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Text

from evalforge.db import Base

Json = JSONB(none_as_null=True)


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
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
    __table_args__ = (UniqueConstraint("project_id", "trace_id"), _one_of("status", "ok", "error"))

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
