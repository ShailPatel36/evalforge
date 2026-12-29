"""Checks of what the app's search found, and of the sources its answer names."""

import re

from pydantic import Field, field_validator

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.base import EvalOutcome, Evaluator, Params, not_applicable, scored

NOT_REPORTED = "The app did not report what its search found"


def reported_search(response: AdapterResponse) -> bool:
    """An empty list is a search that found nothing. A missing one says nothing about the search."""
    return "retrieved" in response.model_fields_set


def _found(response: AdapterResponse) -> list[str]:
    """Each document once, best first."""
    return list(dict.fromkeys(c.doc_id for c in sorted(response.retrieved, key=lambda c: c.rank)))


def _cannot_check(case: CaseIn, response: AdapterResponse) -> EvalOutcome | None:
    if not case.reference_context:
        return not_applicable("The case does not name the right documents")
    if not reported_search(response):
        return EvalOutcome(status="error", score=None, rationale=NOT_REPORTED)
    return None


class RecallParams(Params):
    k: int | None = Field(
        default=None, ge=1, title="Top K", description="How many documents count. All of them if left empty."
    )
    pass_mark: float = Field(default=1.0, ge=0, le=1)


class RetrievalRecall(Evaluator):
    """The app's search must find the right documents. The score is the share it found."""

    name = "retrieval_recall"
    Params = RecallParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if problem := _cannot_check(case, response):
            return problem
        wanted = list(dict.fromkeys(d.doc_id for d in case.reference_context))
        found = _found(response)[: self.params.k]
        missing = [d for d in wanted if d not in found]
        score = (len(wanted) - len(missing)) / len(wanted)  # exact, so a score at the pass mark passes
        rationale = f"Not found: {', '.join(missing)}" if missing else "Every right document was found"
        return scored(score >= self.params.pass_mark, rationale, score=score, missing=missing, found=found)


class RankParams(Params):
    within: int = Field(default=3, ge=1, description="The lowest place that still passes.")


class RetrievalRank(Evaluator):
    """The first right document must be near the top. The score is 1 / its place, so the mean is the MRR."""

    name = "retrieval_rank"
    Params = RankParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if problem := _cannot_check(case, response):
            return problem
        wanted, found = {d.doc_id for d in case.reference_context}, _found(response)
        place = next((i for i, d in enumerate(found, 1) if d in wanted), None)
        if place is None:
            return scored(False, "No right document was found", found=found)
        rationale = f"The first right document is at place {place}"
        return scored(place <= self.params.within, rationale, score=1 / place, found=found)


class CitationParams(Params):
    pattern: str = Field(
        default=r"\[([\w-]+)\]", description="A regular expression. Its one group is the document ID."
    )
    required: bool = Field(default=False, description="Yes: an answer that names no source fails.")

    @field_validator("pattern")
    @classmethod
    def _one_group(cls, value: str) -> str:
        try:
            groups = re.compile(value).groups
        except re.error as exc:
            raise ValueError(f"not a valid pattern: {exc}") from exc
        if groups != 1:
            raise ValueError("the pattern needs exactly one group, around the document ID")
        return value


class CitationValidity(Evaluator):
    """Every source the answer names must be a document the app found."""

    name = "citation_validity"
    Params = CitationParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        cited = list(dict.fromkeys(re.findall(self.params.pattern, response.output or "")))
        if not cited:
            reason = "The answer names no source"
            return scored(False, reason) if self.params.required else not_applicable(reason)
        if not reported_search(response):
            return EvalOutcome(status="error", score=None, rationale=NOT_REPORTED)
        found = _found(response)
        unknown = [d for d in cited if d not in found]
        rationale = (
            f"Named but not found: {', '.join(unknown)}" if unknown else "Every named source was found"
        )
        return scored(
            not unknown, rationale, score=1 - len(unknown) / len(cited), not_found_by_the_app=unknown
        )


ALL: list[type[Evaluator]] = [RetrievalRecall, RetrievalRank, CitationValidity]
