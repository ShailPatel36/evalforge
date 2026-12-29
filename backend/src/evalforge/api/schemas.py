import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from evalforge.analysis.diagnosis import Cause, CauseKind
from evalforge.analysis.metrics import RunSummary
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.registry import EvaluatorKind
from evalforge.gates.policy import Check
from evalforge.projects import Scope
from evalforge.runs.service import RunLimits


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectIn(In):
    name: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    app_type: Literal["llm", "rag", "agent"]
    redact_fields: list[str] = []


class ProjectOut(Out):
    id: uuid.UUID
    name: str
    environment: str
    app_type: str
    redact_fields: list[str]
    archived_at: datetime | None
    created_at: datetime


class ApiKeyIn(In):
    scopes: set[Scope] = Field(min_length=1)
    name: str = Field(default="", max_length=100)


class ApiKeyOut(BaseModel):
    key: str = Field(description="Shown once. Only its hash is stored.")


class ApiKeyInfo(Out):
    id: uuid.UUID
    name: str
    last4: str
    scopes: list[Scope]
    created_at: datetime
    revoked_at: datetime | None


class SessionIn(In):
    key: SecretStr


class SessionOut(BaseModel):
    admin: bool
    scopes: list[str]
    project: ProjectOut | None = Field(description="Null for the admin key, which can open every project")


class DatasetIn(In):
    name: str = Field(min_length=1, max_length=200)


class VersionIn(In):
    split: Literal["train", "calibration", "holdout"]
    cases: list[CaseIn]


class VersionOut(Out):
    id: uuid.UUID
    dataset_id: uuid.UUID
    number: int
    status: str
    split: str
    case_count: int
    content_hash: str


class VersionDetail(VersionOut):
    dataset_name: str


class CasePage(BaseModel):
    items: list[CaseIn]
    next_cursor: str | None
    matched: int
    total: int = Field(description="All cases in the version, whatever the filter")


class DatasetOut(Out):
    id: uuid.UUID
    name: str
    created_at: datetime
    versions: list[VersionOut] = []


class VersionedOut(Out):
    id: uuid.UUID
    name: str
    version: int
    content_hash: str
    body: dict[str, Any]
    created_at: datetime


class EvaluatorInfo(BaseModel):
    name: str
    kind: EvaluatorKind
    description: str
    params_schema: dict[str, Any]


class RunIn(In):
    dataset_version_id: uuid.UUID
    config_id: uuid.UUID
    limits: RunLimits = RunLimits()


class RunOut(Out):
    id: uuid.UUID
    dataset_version_id: uuid.UUID
    config_id: uuid.UUID
    status: str
    stop_reason: str | None
    error: str | None
    cancel_requested: bool
    limits: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RunDetail(RunOut):
    progress: dict[str, int]
    summary: RunSummary
    provenance: dict[str, Any]


class RunCaseRow(BaseModel):
    run_case_id: uuid.UUID
    case_id: str
    status: str
    tags: list[str]
    latency_ms: float | None
    error_kind: str | None
    trace_id: uuid.UUID | None
    simulated: bool
    results: dict[str, str]
    causes: list[CauseKind]


class RunCasePage(BaseModel):
    items: list[RunCaseRow]
    next_cursor: str | None
    matched: int
    total: int = Field(description="All cases in the run, whatever the filters")


class ResultOut(Out):
    name: str
    status: str
    score: float | None
    rationale: str
    evidence: list[dict[str, Any]]
    judge_cost_usd: Decimal | None
    judge_latency_ms: float | None
    simulated: bool
    evaluator_version: str


class RunCaseDetail(BaseModel):
    run_case_id: uuid.UUID
    run_id: uuid.UUID
    status: str
    case: CaseIn
    output: str | None
    response: dict[str, Any] | None
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    app_cost_usd: Decimal | None
    error_kind: str | None
    error_message: str | None
    trace_id: uuid.UUID | None
    simulated: bool
    results: list[ResultOut]
    causes: list[Cause]


class GateIn(In):
    policy_id: uuid.UUID
    baseline_run_id: uuid.UUID | None = None


class GateOut(Out):
    id: uuid.UUID
    passed: bool
    checks: list[Check]
    policy_id: uuid.UUID
    dataset_version_id: uuid.UUID
    candidate_run_id: uuid.UUID
    baseline_run_id: uuid.UUID | None
    candidate_config_id: uuid.UUID
    baseline_config_id: uuid.UUID | None
    simulated: bool
    created_at: datetime


class TraceCreated(BaseModel):
    id: uuid.UUID
    created: bool


class SpanOut(BaseModel):
    span_id: str
    name: str
    kind: str
    status: str
    started_at: datetime
    duration_ms: float
    attributes: dict[str, Any]
    orphan: bool
    children: list["SpanOut"]


class TraceRow(Out):
    id: uuid.UUID
    trace_id: str
    name: str
    status: str
    started_at: datetime
    duration_ms: float
    model: str | None
    usage: dict[str, Any]
    simulated: bool


class TraceOut(TraceRow):
    input: Any
    output: Any
