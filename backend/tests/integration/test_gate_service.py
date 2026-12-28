import pytest
from sqlalchemy import select

from evalforge.analysis.metrics import load_run_view, summarize
from evalforge.db import session_factory
from evalforge.errors import NotFound
from evalforge.evaluators.registry import default_llm
from evalforge.gates.policy import PolicyIn
from evalforge.gates.service import run_gate, save_policy
from evalforge.models import GateResult
from evalforge.projects import create_project
from evalforge.runs.executor import ExecutorDeps, execute_run
from evalforge.settings import get_settings
from tests.integration.helpers import make_cases, make_config, make_dataset, make_run
from tests.integration.test_executor import App

POLICY = PolicyIn(
    name="p",
    min_pass_rate={"judge_correctness": 0.9},
    max_regression_points=3,
    max_eval_error_rate=0,
    min_coverage=1,
)


@pytest.fixture
def runs(db, project):
    version, config = make_dataset(db, project, make_cases(12)), make_config(db, project)
    good = make_run(db, project, version=version, config=config, key="good", concurrency=4)
    bad = make_run(db, project, version=version, config=config, key="bad", concurrency=4)
    for run, app in ((good, App()), (bad, App(output="wrong"))):
        settings = get_settings()
        deps = ExecutorDeps(
            session_factory(), settings, default_llm(settings, None), lambda spec, s, app=app: app
        )
        execute_run(run.id, deps)
    db.expire_all()
    return good, bad


def test_gate_result_records_versions(db, project, runs):
    good, bad = runs
    policy = save_policy(db, project.id, POLICY)
    result = run_gate(db, bad.id, good.id, policy.id)
    assert result.passed is False
    assert (result.policy_id, result.dataset_version_id) == (policy.id, good.dataset_version_id)
    assert (result.candidate_config_id, result.baseline_config_id) == (bad.config_id, good.config_id)
    assert run_gate(db, good.id, good.id, policy.id).passed is True
    assert len(db.scalars(select(GateResult)).all()) == 2


def test_view_carries_provenance_and_trace_links(db, runs):
    view = load_run_view(db, runs[0].id)
    assert summarize(view).evaluators["judge_correctness"].passed == 12
    assert view.provenance["dataset"]["version"] == 1 and view.provenance["pricing_version"]
    assert set(view.evaluator_versions) == {"normalized_match", "judge_correctness"}
    assert all(c.trace_id for c in view.cases)


def test_same_policy_is_stored_once_and_a_change_makes_a_version(db, project):
    a = save_policy(db, project.id, POLICY)
    assert save_policy(db, project.id, POLICY).id == a.id
    assert save_policy(db, project.id, POLICY.model_copy(update={"min_coverage": 0.5})).version == 2


def test_baseline_from_another_project_is_not_found(db, project, runs):
    other = create_project(db, "Other", "dev", "llm")
    foreign = make_run(db, other)
    policy = save_policy(db, project.id, POLICY)
    with pytest.raises(NotFound):
        run_gate(db, runs[0].id, foreign.id, policy.id)


def test_critical_cases_left_out_by_a_case_limit_fail_the_gate(db, project):
    cases = make_cases(12)
    cases[-1].tags = ["critical"]
    run = make_run(db, project, cases=cases, case_limit=11)
    settings = get_settings()
    execute_run(
        run.id, ExecutorDeps(session_factory(), settings, default_llm(settings, None), lambda s, t: App())
    )
    db.expire_all()
    rules = POLICY.model_copy(update={"min_coverage": 0.9, "max_regression_points": None})
    result = run_gate(db, run.id, None, save_policy(db, project.id, rules).id)
    failed = [c for c in result.checks if c["status"] != "pass"]
    assert [c["name"] for c in failed] == ["critical_cases"] and "c011" in failed[0]["reason"]
