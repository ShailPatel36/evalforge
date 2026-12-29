import sys

import pytest

from evalforge.adapters.base import AdapterResponse
from evalforge.datasets.importer import CaseIn
from evalforge.errors import InfraError, InvalidInput
from evalforge.evaluators.base import EvalOutcome, EvaluatorSpec
from evalforge.evaluators.custom import load_custom
from evalforge.evaluators.registry import build_evaluators, catalogue
from evalforge.settings import get_settings

GOOD = '''
from evalforge.evaluators.base import Evaluator, scored


class Short(Evaluator):
    """The answer must be short."""

    name = "NAME"

    def evaluate(self, case, response):
        return scored(len(response.output) < 10, "length")


class NotOne:
    name = "other"
'''


@pytest.fixture
def write(tmp_path, monkeypatch):
    """Writes a module of the user's own and returns its name."""
    monkeypatch.syspath_prepend(str(tmp_path))
    names = []

    def make(module, source):
        (tmp_path / f"{module}.py").write_text(source, encoding="utf-8")
        sys.modules.pop(module, None)
        names.append(module)
        load_custom.cache_clear()
        return module

    yield make
    for name in names:
        sys.modules.pop(name, None)
    load_custom.cache_clear()


@pytest.fixture
def allow(monkeypatch):
    def set_list(*targets):
        monkeypatch.setattr(get_settings(), "evaluator_allowlist", list(targets))

    return set_list


def build(name, **params):
    return build_evaluators([EvaluatorSpec(name=name, params=params)], None)[0]


def test_only_listed_evaluators_exist(write, allow):
    module = write("mine_a", GOOD.replace("NAME", "short_answer"))
    with pytest.raises(InvalidInput, match="Unknown evaluator 'short_answer'"):
        build("short_answer")
    allow(f"{module}:Short")
    out = build("short_answer").evaluate(CaseIn(case_id="c", input="q"), AdapterResponse(output="hi"))
    assert out.status == "pass"
    assert ("custom", "short_answer") in [(kind, e.name) for kind, e in catalogue()]


def test_a_changed_file_is_a_new_version(write, allow):
    source = GOOD.replace("NAME", "short_answer")
    allow(f"{write('mine_b', source)}:Short")
    first = build("short_answer").version
    write("mine_b", source)
    assert build("short_answer").version == first
    write("mine_b", source.replace("< 10", "< 20"))
    assert build("short_answer").version != first


def test_built_in_versions_do_not_depend_on_custom_code():
    assert "source_hash" not in build("exact_match").definition


@pytest.mark.parametrize(
    "target,name,reason",
    [
        ("mine_c:Missing", "x", "has no Missing"),
        ("mine_c:NotOne", "x", "not an Evaluator"),
        ("mine_c:Short", "exact_match", "already taken"),
        ("mine_c:Short", "judge_mine", "judge_"),
        ("mine_c:Short", "Bad Name", "small letters"),
        ("mine_c", "x", "package.module:Class"),
        ("no_such_module:Short", "x", "cannot be loaded"),
    ],
)
def test_unusable_evaluators_are_refused_by_name(write, allow, target, name, reason):
    write("mine_c", GOOD.replace("NAME", name))
    allow(target)
    with pytest.raises(InfraError) as problem:
        build("exact_match")
    assert target in problem.value.message and reason in problem.value.message


def test_two_with_the_same_name_are_refused(write, allow):
    write("mine_d", GOOD.replace("NAME", "same"))
    write("mine_e", GOOD.replace("NAME", "same"))
    allow("mine_d:Short", "mine_e:Short")
    with pytest.raises(InfraError, match="mine_e:Short"):
        build("exact_match")


@pytest.mark.parametrize(
    "status,score", [("pass", None), ("pass", 1.5), ("fail", float("nan")), ("error", 0.0)]
)
def test_an_outcome_must_make_sense(status, score):
    with pytest.raises(ValueError):
        EvalOutcome(status=status, score=score, rationale="x")


def test_demo_example(allow):
    allow("demo.custom_evaluators:NoPromises")
    check = build("no_promises", phrases=["guarantee", "for life"])
    case = CaseIn(case_id="c", input="q")
    bad = check.evaluate(case, AdapterResponse(output="We Guarantee it for life"))
    assert (bad.status, bad.evidence) == ("fail", [{"found": ["guarantee", "for life"]}])
    assert check.evaluate(case, AdapterResponse(output="It takes 5 days")).status == "pass"
    with pytest.raises(InvalidInput):
        build("no_promises", phrases=[])
