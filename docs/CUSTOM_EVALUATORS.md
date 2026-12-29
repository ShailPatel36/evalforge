# Your own evaluators

You can add a check of your own as a small Python class. It then appears in the dashboard's configuration form next to
the built-in ones, with a form for its settings.

**This is for code you trust.** The class runs inside the worker with all of its rights. There is no sandbox and no time
limit: a check that hangs holds up its run. That is why no page and no API route can add one. Only the person who sets
the server's environment can.

## An example

This is [`demo/custom_evaluators.py`](../demo/custom_evaluators.py), which the Docker stack loads:

```python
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
```

- `name` is what a configuration refers to: small letters, digits and `_`. It must not be taken, and must not start with
  `judge_`.
- The first line of the class's docstring is the description people see.
- `Params` is optional. Its fields become the settings form, and `description` becomes the hint under a field.
- `case` holds the question, the expected answer and `metadata`. `response` holds what the app returned: `output`,
  `retrieved` and `tool_calls`.
- Return `scored(passed, reason, score=None, **evidence)`. Use `not_applicable(reason)` if the check has nothing to say
  about this case. If the app should have reported something and did not, return
  `EvalOutcome(status="error", score=None, rationale=...)`, so that missing data never looks like a pass.
- The values in `evidence` must be text, numbers, booleans, lists or dictionaries of these. A set or a date cannot be
  stored.
- If the class raises an exception, or returns something else or something that cannot be stored, that case gets an evaluation error for this check. The
  other checks and cases go on. `case` and `response` are copies, so changing them has no effect elsewhere.

## Turn it on

1. Put the module where the API and the worker can import it. In Docker, everything in `demo/` is importable.
2. Name the class in `EVALFORGE_EVALUATOR_ALLOWLIST`, for both the API and the worker:

   ```
   EVALFORGE_EVALUATOR_ALLOWLIST=["demo.custom_evaluators:NoPromises"]
   ```

   With Docker Compose, change the list in `docker-compose.yml` and rebuild with `docker compose up -d --build --wait`.
3. Restart both. If a class in the list cannot be used, they stop with a message that names it.

## Versions

The hash of the whole file is part of the evaluator's version. Any edit, even to a comment, makes a new version, so old
results always point to the exact code that made them. A run that was interrupted cannot be resumed after the file has
changed, because one run must not mix two versions. Code that your file imports from elsewhere is not part of the hash:
keep the check in one file.
