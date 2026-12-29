import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from evalforge.analysis.diagnosis import Cause, CauseKind
from evalforge.analysis.metrics import RunSummary
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.registry import EvaluatorKind
from evalforge.gates.policy import Check
from evalforge.projects import Scope
from evalforge.reviews.judges import QuestionAgreement
from evalforge.reviews.service import Question, Select, Verdict
from evalforge.runs.service import RunLimits


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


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
    lineage: dict[str, uuid.UUID] = Field(
        description="By case ID: the trace that a case on this page was made from"
    )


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


class OverrideIn(In):
    status: Literal["pass", "fail"]
    reason: Words = Field(max_length=2000)
    author: Name


class OverrideOut(Out):
    status: Literal["pass", "fail"]
    reason: str
    author: str
    created_at: datetime


class ResultOut(Out):
    id: uuid.UUID
    name: str
    status: str
    score: float | None
    rationale: str
    evidence: list[dict[str, Any]]
    judge_cost_usd: Decimal | None
    judge_latency_ms: float | None
    simulated: bool
    evaluator_version: str
    overrides: list[OverrideOut] = Field(description="Newest first. The first one counts")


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


class ReviewSetIn(In):
    name: Name
    questions: list[Question] = Field(min_length=1)
    reviewers: list[Name] = Field(min_length=1, max_length=10)
    run_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    select: Select = Field(
        default="all", description="disputed: an evaluation error, or a judge score close to its pass mark"
    )
    limit: int = Field(default=50, ge=1, le=200)


class ReviewSetOut(BaseModel):
    id: uuid.UUID
    name: str
    questions: list[Question]
    reviewers: list[str]
    created_at: datetime
    items: int
    progress: dict[str, int] = Field(description="Answers each reviewer has rated in full")
    select: Select | None = Field(description="How the answers were chosen. Null if that was not stored")
    finished_at: datetime | None = Field(description="Set once ratings are closed")


class AgreementOut(BaseModel):
    set_id: uuid.UUID
    set_name: str
    items: int
    reviewers: list[str]
    progress: dict[str, int]
    select: Select | None
    finished_at: datetime | None
    questions: list[QuestionAgreement] = Field(description="Empty until the review is finished")


class ReviewItemRow(BaseModel):
    id: uuid.UUID
    position: int
    input: str
    rated: bool
    needs_decision: list[Question] | None = Field(description="Null until this reviewer has rated the answer")


class FoundDocument(BaseModel):
    doc_id: str
    text: str


class ReviewToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = {}
    result: Any = None
    error: str | None = None


class RatingOut(Out):
    reviewer: str
    question: Question
    verdict: Verdict
    note: str
    created_at: datetime


class ReviewItemOut(BaseModel):
    id: uuid.UUID
    set_id: uuid.UUID
    set_name: str
    position: int
    total: int
    questions: list[Question]
    input: str
    expected_output: str | None
    reference_context: list[FoundDocument]
    retrieved: list[FoundDocument]
    tool_calls: list[ReviewToolCall]
    output: str | None
    own: list[RatingOut]
    others: list[RatingOut] | None = Field(description="Null until this reviewer has rated every question")
    final: list[RatingOut] | None
    finished: bool = Field(description="Ratings are closed")
    needs_decision: list[Question] | None


class RatingsIn(In):
    reviewer: Name
    answers: dict[Question, Verdict] = Field(min_length=1)
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    final: bool = Field(default=False, description="Settles a disagreement. Needs a note")


ProposalStatus = Literal["proposed", "approved", "rejected"]


class CaseDraft(BaseModel):
    case: CaseIn
    dataset_id: uuid.UUID | None = Field(description="Where the case comes from, if the trace is from a run")


class ProposalIn(In):
    trace_id: uuid.UUID
    dataset_id: uuid.UUID
    case: CaseIn
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    proposed_by: Name


class ApprovalIn(In):
    version_id: uuid.UUID
    decided_by: Name


class RejectionIn(In):
    decided_by: Name
    decision_note: Words = Field(max_length=2000)


class ProposalOut(BaseModel):
    id: uuid.UUID
    trace_id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    case: CaseIn
    note: str
    proposed_by: str
    created_at: datetime
    status: ProposalStatus
    decided_by: str | None
    decision_note: str
    decided_at: datetime | None
    version_id: uuid.UUID | None = Field(description="The version it was added to")
    version_number: int | None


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
