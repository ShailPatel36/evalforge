"""Says why a case failed, from the results already stored. It never guesses: an open question stays open."""

from collections.abc import Mapping
from typing import Literal, Protocol, get_args

from pydantic import BaseModel

CauseKind = Literal[
    "app_failed",
    "retrieval_miss",
    "unsupported_claim",
    "wrong_tool_use",
    "wrong_answer",
    "not_known",
    "other_check",
]
CAUSE_KINDS: tuple[CauseKind, ...] = get_args(CauseKind)
LABELS: dict[CauseKind, str] = {
    "app_failed": "App failed",
    "retrieval_miss": "Right document not found",
    "unsupported_claim": "Claim without support",
    "wrong_tool_use": "Wrong tool use",
    "wrong_answer": "Wrong result, with no earlier cause",
    "not_known": "Cause not known",
    "other_check": "Another check failed",
}
TOOL_CHECKS = (
    "tool_arguments",
    "forbidden_tools",
    "tool_path",
    "tool_schema",
    "step_budget",
    "error_recovery",
)


class Cause(BaseModel):
    kind: CauseKind
    evaluator: str | None  # the check that found it. None: the app gave no answer
    reason: str


def causes_of(app_status: str, results: Mapping[str, str]) -> list[tuple[CauseKind, str | None]]:
    """Each cause of one case, with the check that shows it. Several can apply: a missed document often
    leads to an invented claim. `results` maps evaluator names to result statuses."""
    if app_status == "app_failed":
        return [("app_failed", None)]
    failed = [name for name, status in results.items() if status == "fail"]
    causes: list[tuple[CauseKind, str | None]] = []
    if "retrieval_recall" in failed:
        causes.append(("retrieval_miss", "retrieval_recall"))
    if "judge_groundedness" in failed:
        causes.append(("unsupported_claim", "judge_groundedness"))
    if tool := next((name for name in TOOL_CHECKS if name in failed), None):
        causes.append(("wrong_tool_use", tool))
    if causes or not failed:
        return causes
    if "judge_correctness" in failed:
        search_is_cleared = results.get("retrieval_recall") in ("pass", "not_applicable")
        return [("wrong_answer" if search_is_cleared else "not_known", "judge_correctness")]
    if "task_success" in failed:
        return [("wrong_answer", "task_success")]
    return [("other_check", sorted(failed)[0])]


class Result(Protocol):
    @property
    def status(self) -> str: ...
    @property
    def rationale(self) -> str: ...


def diagnose(app_status: str, results: Mapping[str, Result], error_message: str | None) -> list[Cause]:
    def reason(kind: CauseKind, evaluator: str | None) -> str:
        if evaluator is None:
            return error_message or "The app gave no answer"
        if kind == "not_known":
            return (
                "The answer is wrong, but retrieval_recall gave no result for it, "
                "so a failed search cannot be ruled out"
            )
        return results[evaluator].rationale

    found = causes_of(app_status, {name: r.status for name, r in results.items()})
    return [Cause(kind=k, evaluator=e, reason=reason(k, e)) for k, e in found]
