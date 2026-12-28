import json
import re
from typing import Any

import jsonschema
from pydantic import Field, field_validator

from evalforge.adapters.base import AdapterResponse, ToolCall
from evalforge.datasets.importer import CaseIn
from evalforge.evaluators.base import EvalOutcome, Evaluator, Params, case_list, not_applicable, scored

_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!? ")


class ExactMatch(Evaluator):
    """The answer must equal the expected output, character for character."""

    name = "exact_match"

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if case.expected_output is None:
            return not_applicable("The case has no expected output")
        same = response.output == case.expected_output
        return scored(same, "Same text" if same else "Different text", expected=case.expected_output)


class NormalizedMatch(Evaluator):
    """Ignores letter case, spacing and closing punctuation."""

    name = "normalized_match"

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        if case.expected_output is None:
            return not_applicable("The case has no expected output")
        same = _normalize(response.output or "") == _normalize(case.expected_output)
        return scored(same, "Same text" if same else "Different text", expected=case.expected_output)


class RegexParams(Params):
    pattern: str

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"not a valid pattern: {exc}") from exc
        return value


class Regex(Evaluator):
    """The answer must match a regular expression."""

    name = "regex"
    Params = RegexParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        found = re.search(self.params.pattern, response.output or "")
        if found is None:
            return scored(False, "The pattern was not found", pattern=self.params.pattern)
        return scored(True, "The pattern was found", match=found[0])


class JsonSchemaParams(Params):
    json_schema: dict[str, Any] = Field(alias="schema")

    @field_validator("json_schema")
    @classmethod
    def _valid(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            jsonschema.Draft202012Validator.check_schema(value)
        except jsonschema.SchemaError as exc:
            raise ValueError(f"not a valid JSON Schema: {exc.message}") from exc
        return value


class JsonSchema(Evaluator):
    """The answer must be JSON that fits a schema."""

    name = "json_schema"
    Params = JsonSchemaParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        try:
            value = json.loads(response.output or "")
        except (ValueError, RecursionError) as exc:
            return scored(False, f"The answer is not valid JSON: {exc}")
        problems = [
            f"{e.json_path}: {e.message}"
            for e in jsonschema.Draft202012Validator(self.params.json_schema).iter_errors(value)
        ]
        if problems:
            return scored(False, "; ".join(problems[:5]), problems=problems[:20])
        return scored(True, "The answer matches the schema")


class TermsParams(Params):
    terms: list[str] = []


class RequiredTerms(Evaluator):
    """The answer must contain every term. Terms come from the settings plus the case's metadata.required_terms."""

    name = "required_terms"
    Params = TermsParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        terms = [*self.params.terms, *case_list(case, "required_terms")]
        if not terms:
            return not_applicable("No terms are required for this case")
        answer = (response.output or "").casefold()
        missing = [t for t in terms if t.casefold() not in answer]
        rationale = f"Missing: {', '.join(missing)}" if missing else "All terms are present"
        return scored(not missing, rationale, score=1 - len(missing) / len(terms), missing=missing)


def _same(a: Any, b: Any) -> bool:
    """Equality where 7 equals 7.0, but true does not equal 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return bool(a == b)


class ToolArguments(Evaluator):
    """Each expected call must match one actual call, in any order. Extra calls are listed, not failed."""

    name = "tool_arguments"

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        expected = case.expected_tool_calls
        if expected is None:
            return not_applicable("The case has no expected tool calls")
        made = [c.model_dump(include={"name", "arguments"}) for c in response.tool_calls]
        if not expected:
            return scored(not made, "Unexpected tool call" if made else "No tool was called", calls=made)
        unused: list[ToolCall] = list(response.tool_calls)
        missing = []
        for want in expected:
            match = next(
                (c for c in unused if c.name == want.name and _same(c.arguments, want.arguments)), None
            )
            if match is None:
                missing.append(want.model_dump())
            else:
                unused.remove(match)
        rationale = (
            f"{len(missing)} of {len(expected)} expected calls missing" if missing else "All calls match"
        )
        score = 1 - len(missing) / len(expected)
        return scored(not missing, rationale, score=score, missing=missing, calls=made)


class ToleranceParams(Params):
    tolerance: float = Field(default=0.0, ge=0, allow_inf_nan=False)


def _numbers(text: str) -> list[float]:
    return [float(n.replace(",", "")) for n in _NUMBER.findall(text)]


class NumericTolerance(Evaluator):
    """Every number in the expected output must appear in the answer, within the tolerance."""

    name = "numeric_tolerance"
    Params = ToleranceParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        wanted = _numbers(case.expected_output or "")
        if not wanted:
            return not_applicable("The expected output has no number")
        found = _numbers(response.output or "")
        missing = [w for w in wanted if not any(abs(w - f) <= self.params.tolerance for f in found)]
        rationale = (
            f"Not found within tolerance: {missing}" if missing else "All numbers are within tolerance"
        )
        score = 1 - len(missing) / len(wanted)
        return scored(not missing, rationale, score=score, expected=wanted, found=found)


class ForbiddenParams(Params):
    tools: list[str] = []


class ForbiddenTools(Evaluator):
    """The app must not call these tools. They come from the settings plus the case's metadata.forbidden_tools."""

    name = "forbidden_tools"
    Params = ForbiddenParams

    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
        banned = {*self.params.tools, *case_list(case, "forbidden_tools")}
        if not banned:
            return not_applicable("No tools are forbidden for this case")
        used = [c.model_dump(include={"name", "arguments"}) for c in response.tool_calls if c.name in banned]
        return scored(
            not used, "Called a forbidden tool" if used else "No forbidden tool was called", calls=used
        )


ALL: list[type[Evaluator]] = [
    ExactMatch,
    NormalizedMatch,
    Regex,
    JsonSchema,
    RequiredTerms,
    ToolArguments,
    NumericTolerance,
    ForbiddenTools,
]
