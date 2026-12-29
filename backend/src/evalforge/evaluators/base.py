from decimal import Decimal
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import CaseIn
from evalforge.errors import InvalidInput
from evalforge.hashing import content_hash

EvalStatus = Literal["pass", "fail", "error", "not_applicable"]


class EvaluatorSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    params: dict[str, Any] = {}


class EvalOutcome(BaseModel):
    status: EvalStatus
    # None for error and not_applicable
    score: float | None = Field(ge=0, le=1, allow_inf_nan=False)
    rationale: str
    evidence: list[dict[str, Any]] = []
    judge_cost_usd: Decimal | None = None
    judge_latency_ms: float | None = None
    simulated: bool = False

    @model_validator(mode="after")
    def _score_fits_status(self) -> "EvalOutcome":
        if (self.score is None) == (self.status in ("pass", "fail")):
            raise ValueError("a pass or a fail needs a score, and nothing else may have one")
        return self


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evaluator:
    """One way to score an answer. Raise CODE_VERSION when a change could alter any score."""

    name: ClassVar[str]
    CODE_VERSION: ClassVar[int] = 1
    Params: ClassVar[type[Params]] = Params
    source_hash: ClassVar[str | None] = None  # set for custom evaluators, so any edit is a new version

    def __init__(self, params: dict[str, Any]) -> None:
        try:
            self.params: Any = self.Params.model_validate(params)
        except ValidationError as exc:
            details = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
            raise InvalidInput(f"Invalid settings for evaluator '{self.name}'", details) from exc
        self._given = params

    @property
    def definition(self) -> dict[str, Any]:
        """Everything that decides a score. Its hash is the evaluator's version."""
        source = {"source_hash": self.source_hash} if self.source_hash else {}
        return {"name": self.name, "params": self._given, "code_version": self.CODE_VERSION} | source

    @property
    def version(self) -> str:
        return content_hash(self.definition)

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        raise NotImplementedError


# Metadata that evaluators read. It gives the answer away, so it is never sent to the app.
GRADING_KEYS = frozenset(
    {"required_terms", "forbidden_terms", "forbidden_tools", "tool_rules", "expected_outcome"}
)


def case_list(case: CaseIn, key: str) -> list[str]:
    """A list from the case's metadata. A single text value counts as a list of one."""
    value = case.metadata.get(key, [])
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def not_applicable(reason: str) -> EvalOutcome:
    return EvalOutcome(status="not_applicable", score=None, rationale=reason)


def scored(passed: bool, rationale: str, *, score: float | None = None, **evidence: Any) -> EvalOutcome:
    return EvalOutcome(
        status="pass" if passed else "fail",
        score=float(passed) if score is None else score,
        rationale=rationale,
        evidence=[evidence] if evidence else [],
    )


def same(a: Any, b: Any) -> bool:
    """Equality where 7 equals 7.0, but true does not equal 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    return bool(a == b)
