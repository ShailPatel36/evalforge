"""Checks of what an agent did: the result it reached, the calls it made, and how it dealt with errors.

The rules for a case come from its metadata. `tool_rules` and `expected_outcome` give the answer away, so they
are kept from the app. `simulate_tool_error` asks the app to fail a tool on purpose, so the app does see it.
"""

from collections import Counter
from collections.abc import Sequence
from typing import Any

import jsonschema
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from evalforge.adapters.base import AdapterResponse, ToolCall
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.base import EvalOutcome, Evaluator, Params, not_applicable, same, scored

NOT_REPORTED = "The app did not report its tool calls"


class _Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedCall(_Rules):
    name: str
    arguments: dict[str, Any] | None = None  # None: any arguments will do

    def fits(self, call: ToolCall) -> bool:
        return call.name == self.name and (self.arguments is None or same(self.arguments, call.arguments))


class ToolRules(_Rules):
    paths: list[list[ExpectedCall]] | None = Field(default=None, min_length=1)
    optional: list[str] = []
    before: list[tuple[str, str]] = []
    max_calls: int | None = Field(default=None, ge=0)


class ExpectedOutcome(_Rules):
    calls: list[ExpectedCall] = []
    terms: list[str] = []

    @model_validator(mode="after")
    def _not_empty(self) -> "ExpectedOutcome":
        if not self.calls and not self.terms:
            raise ValueError("name at least one call or term")
        return self


def _error(reason: str) -> EvalOutcome:
    return EvalOutcome(status="error", score=None, rationale=reason)


def _read[T: _Rules](case: CaseIn, key: str, model: type[T]) -> T | EvalOutcome:
    """The case's rules. A mistake in them is an evaluation error: the app is not to blame."""
    try:
        return model.model_validate(case.metadata.get(key, {}))
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join([key, *map(str, first["loc"])])
        return _error(f"The case's metadata is not valid at {field}: {first['msg']}")


def _reported(response: AdapterResponse) -> bool:
    return "tool_calls" in response.model_fields_set


def _freeze(value: Any) -> Any:
    """Equal for the values that same() calls equal, and usable as a key, so long loops stay cheap to check."""
    if isinstance(value, dict):
        return "object", frozenset((k, _freeze(v)) for k, v in value.items())
    if isinstance(value, list):
        return "list", tuple(map(_freeze, value))
    return ("yes or no", value) if isinstance(value, bool) else value


def _key(call: ToolCall) -> Any:
    return call.name, _freeze(call.arguments)


def _say(problems: Sequence[str], otherwise: str) -> str:
    rest = f"; and {len(problems) - 5} more" if len(problems) > 5 else ""
    return "; ".join(problems[:5]) + rest if problems else otherwise


type _Step = tuple[int, ToolCall]


def _match(
    expected: Sequence[ExpectedCall], steps: Sequence[_Step]
) -> tuple[list[ExpectedCall], list[_Step]]:
    """The expected calls nobody made, and the calls nobody expected. The order plays no part.
    Calls that name their arguments choose first, so an open one cannot take the only fitting call."""
    left, missing = list(steps), []
    for want in sorted(expected, key=lambda e: e.arguments is None):
        found = next((s for s in left if want.fits(s[1])), None)
        if found:
            left.remove(found)
        else:
            missing.append(want)
    return missing, left


class TaskSuccess(Evaluator):
    """The agent must reach the result in metadata.expected_outcome. The route it took does not matter."""

    name = "task_success"

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if "expected_outcome" not in case.metadata:
            return not_applicable("The case has no expected outcome")
        want = _read(case, "expected_outcome", ExpectedOutcome)
        if isinstance(want, EvalOutcome):
            return want
        if want.calls and not _reported(response):
            return _error(NOT_REPORTED)
        steps = list(enumerate(response.tool_calls, 1))
        missing, _ = _match(want.calls, [s for s in steps if s[1].error is None])
        problems = []
        for call in missing:
            tried = next((s for s in reversed(steps) if call.fits(s[1])), None)
            wrong = next((s for s in reversed(steps) if s[1].name == call.name and s[1].error is None), None)
            if tried and tried[1].error is not None:
                problems.append(f"Step {tried[0]}: {call.name} failed: {tried[1].error}")
            elif wrong:
                problems.append(f"Step {wrong[0]}: {call.name} was called with other arguments")
            else:
                problems.append(f"{call.name} was never called")
        answer = (response.output or "").casefold()
        if unsaid := [t for t in want.terms if t.casefold() not in answer]:
            problems.append(f"The answer does not say: {', '.join(unsaid)}")
        parts = len(want.calls) + len(want.terms)
        score = 1 - (len(missing) + len(unsaid)) / parts
        return scored(not problems, _say(problems, "The task was done"), score=score)


class ToolPath(Evaluator):
    """The calls must follow one of the paths, and any order, in metadata.tool_rules."""

    name = "tool_path"

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        rules = _read(case, "tool_rules", ToolRules)
        if isinstance(rules, EvalOutcome):
            return rules
        if rules.paths is None and not rules.before:
            return not_applicable("The case does not say which calls are right")
        if not _reported(response):
            return _error(NOT_REPORTED)
        calls = response.tool_calls
        # A failed call that is made again is a retry. Judging retries is up to error_recovery and step_budget.
        last = {_key(c): i for i, c in enumerate(calls, 1)}
        steps = [(i, c) for i, c in enumerate(calls, 1) if c.error is None or last[_key(c)] == i]
        problems = [p for pair in rules.before if (p := _wrong_order(*pair, calls))]
        if rules.paths is not None:
            found = [_differences(path, rules.optional, steps) for path in rules.paths]
            problems += min(found, key=lambda p: len(p))
        made = [c.model_dump(include={"name", "arguments"}) for c in calls]
        return scored(not problems, _say(problems, "The calls follow an accepted path"), calls=made)


def _wrong_order(first: str, second: str, calls: Sequence[ToolCall]) -> str | None:
    step = next((i for i, c in enumerate(calls, 1) if c.name == second), None)
    if step is None or any(c.name == first and c.error is None for c in calls[: step - 1]):
        return None
    if any(c.name == first for c in calls[: step - 1]):
        return f"Step {step}: {second} was called before {first} succeeded"
    if any(c.name == first for c in calls):
        return f"Step {step}: {second} was called before {first}"
    return f"Step {step}: {second} was called, but {first} never was"


def _differences(path: Sequence[ExpectedCall], optional: Sequence[str], steps: Sequence[_Step]) -> list[str]:
    missing, extra = _match(path, steps)
    problems = []
    for step, call in extra:
        meant = next((m for m in missing if m.name == call.name), None)
        if meant:
            missing.remove(meant)
            problems.append(f"Step {step}: {call.name} was called with other arguments")
        elif call.name not in optional:
            problems.append(f"Step {step}: {call.name} is not part of an accepted path")
    return problems + [f"{m.name} was never called" for m in missing]


class ToolSchemaParams(Params):
    tools: dict[str, dict[str, Any]] = Field(
        description='A JSON Schema for each tool, such as {"look_up": {...}}.'
    )

    @field_validator("tools")
    @classmethod
    def _valid(cls, value: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        for name, schema in value.items():
            try:
                jsonschema.Draft202012Validator.check_schema(schema)
            except jsonschema.SchemaError as exc:
                raise ValueError(f"not a valid JSON Schema for {name}: {exc.message}") from exc
        return value


class ToolSchema(Evaluator):
    """Every call to a tool must have arguments that fit the tool's JSON Schema."""

    name = "tool_schema"
    Params = ToolSchemaParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if not _reported(response):
            return _error(NOT_REPORTED)
        checked = [(i, c) for i, c in enumerate(response.tool_calls, 1) if c.name in self.params.tools]
        if not checked:
            return not_applicable("None of the tools with a schema was called")
        problems, bad = [], 0
        for step, call in checked:
            validator = jsonschema.Draft202012Validator(self.params.tools[call.name])
            found = [
                f"Step {step}: {call.name}: {e.json_path}: {e.message}"
                for e in validator.iter_errors(call.arguments)
            ]
            problems += found
            bad += bool(found)
        rationale = _say(problems, "All arguments fit their schema")
        return scored(not bad, rationale, score=1 - bad / len(checked))


class StepBudgetParams(Params):
    max_calls: int = Field(default=10, ge=0, description="A case's own tool_rules.max_calls comes first.")
    max_repeats: int = Field(default=2, ge=1, description="How often the same call may be made.")


class StepBudget(Evaluator):
    """The agent must not make too many calls, or the same call again and again."""

    name = "step_budget"
    Params = StepBudgetParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        rules = _read(case, "tool_rules", ToolRules)
        if isinstance(rules, EvalOutcome):
            return rules
        if not _reported(response):
            return not_applicable(NOT_REPORTED) if rules.max_calls is None else _error(NOT_REPORTED)
        calls, problems = response.tool_calls, []
        limit = self.params.max_calls if rules.max_calls is None else rules.max_calls
        times, seen = Counter(map(_key, calls)), Counter[Any]()
        for step, call in enumerate(calls, 1):
            key = _key(call)
            seen[key] += 1
            if seen[key] == self.params.max_repeats + 1:  # said once for each call, at the first one too many
                problems.append(
                    f"Step {step}: {call.name} was called {times[key]} times with the same arguments"
                )
        if len(calls) > limit:
            problems.append(f"Step {limit + 1}: {len(calls)} calls were made, and the limit is {limit}")
        return scored(not problems, _say(problems, f"{len(calls)} calls, within the limit of {limit}"))


class ErrorRecoveryParams(Params):
    tell_user_terms: list[str] = Field(default=[], description="Words that tell the user something failed.")


class ErrorRecovery(Evaluator):
    """After a tool fails, the agent must call it again with success or tell the user."""

    name = "error_recovery"
    Params = ErrorRecoveryParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        planned = case.metadata.get("simulate_tool_error")
        if planned is not None and not _reported(response):
            return _error(NOT_REPORTED)
        calls = response.tool_calls
        if planned is not None and not any(c.error is not None and c.name == planned for c in calls):
            return _error(f"The case asks for {planned} to fail, but it did not, so nothing was tested")
        failures = {c.name: i for i, c in enumerate(calls, 1) if c.error is not None}  # each tool's last one
        if not failures:
            return not_applicable("No tool call failed" if _reported(response) else NOT_REPORTED)
        answer = (response.output or "").casefold()
        if any(t.casefold() in answer for t in self.params.tell_user_terms):
            return scored(True, "The answer tells the user that something failed")
        open_ends = [
            f"Step {i}: {name} failed, was not called again with success, and the user was not told"
            for name, i in failures.items()
            if not any(c.name == name and c.error is None for c in calls[i:])
        ]
        return scored(not open_ends, _say(open_ends, "Every failed tool was called again with success"))


ALL: list[type[Evaluator]] = [TaskSuccess, ToolPath, ToolSchema, StepBudget, ErrorRecovery]
