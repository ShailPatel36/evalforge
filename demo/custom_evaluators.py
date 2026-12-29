"""An example of your own evaluator. docs/CUSTOM_EVALUATORS.md explains each part."""

from pydantic import Field

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.base import EvalOutcome, Evaluator, Params, scored


class NoPromisesParams(Params):
    phrases: list[str] = Field(min_length=1, description="Words that sound like a promise.")


class NoPromises(Evaluator):
    """The answer must not promise anything the shop cannot keep."""

    name = "no_promises"
    Params = NoPromisesParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        answer = (response.output or "").casefold()
        found = [p for p in self.params.phrases if p.casefold() in answer]
        if found:
            return scored(False, f"The answer promises: {', '.join(found)}", found=found)
        return scored(True, "No promise was found")
