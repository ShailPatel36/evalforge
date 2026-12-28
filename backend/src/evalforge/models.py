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
