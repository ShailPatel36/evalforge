import dataclasses
import threading
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from evalforge.adapters.base import AdapterError, AdapterResponse
from evalforge.db import get_engine, session_factory
from evalforge.evaluators.base import EvalOutcome
from evalforge.evaluators.judge import mock_judge_reply
from evalforge.evaluators.registry import default_llm
from evalforge.llm.base import QuotaExhausted
from evalforge.llm.mock import MockLLM
from evalforge.models import EvaluationResult, Run, RunCase, Span, Trace
from evalforge.runs.executor import ExecutorDeps, execute_run, lock_key, store_outcome
from evalforge.runs.service import request_cancel, run_progress
from evalforge.settings import get_settings
from tests.integration.helpers import EVALUATORS, make_cases, make_config, make_run


class App:
    """Answers correctly, counts calls, and runs `hook(call_number)` first."""

    def __init__(self, hook=lambda n: None, **response):
        self.calls, self.hook, self.response = 0, hook, response
        self._lock = threading.Lock()

    def invoke(self, case, timeout_s):
        with self._lock:
            self.calls += 1
            n = self.calls
        self.hook(n)
        i = int(case.case_id[1:])
        base = {"output": f"alpha{i} beta{i}", "input_tokens": 10, "output_tokens": 10, "model": "mock"}
        return AdapterResponse(**base | self.response)


@pytest.fixture
def deps(db):
    settings = get_settings()

    def make(app, llm=None):
        return ExecutorDeps(
            session_factory=session_factory(),
            settings=settings,
            llm=llm or default_llm(settings, None),
            build_adapter=lambda spec, s: app,
            sleep=lambda s: None,
        )

    return make


def fresh(db, run):
    db.expire_all()
    db.rollback()
    return db.get(Run, run.id)


def results(db, run, **where):
    db.rollback()
    q = select(EvaluationResult).where(EvaluationResult.run_id == run.id).filter_by(**where)
    return db.scalars(q).all()


def test_run_completes_and_scores_every_case(db, project, deps):
    run, app = make_run(db, project, concurrency=4), App()
    execute_run(run.id, deps(app))
    assert fresh(db, run).status == "completed" and app.calls == 10
    assert len(results(db, run, status="pass")) == 10 * len(EVALUATORS)
    assert fresh(db, run).finished_at is not None


def test_resume_after_crash_does_not_repeat_work(db, project, deps):
    run = make_run(db, project)

    def crash(n):
        if n == 5:
            raise SystemExit

    with pytest.raises(SystemExit):
        execute_run(run.id, deps(App(crash)))
    assert fresh(db, run).status == "running"
    before = run_progress(db, run.id)["succeeded"]
    assert before == 4
    good = App()
    execute_run(run.id, deps(good))
    assert fresh(db, run).status == "completed"
    assert good.calls == 10 - before
    assert len(results(db, run)) == 10 * len(EVALUATORS)
    assert db.scalar(select(func.count()).select_from(Trace)) == 10


def quota_after(n):
    seen = []

    def reply(prompt):
        if len(seen) == n:
            raise QuotaExhausted("20 calls used")
        seen.append(1)
        return mock_judge_reply(prompt)

    return MockLLM(reply)


def test_quota_exhausted_keeps_partial_results(db, project, deps):
    run = make_run(db, project)
    execute_run(run.id, deps(App(), quota_after(4)))
    done = fresh(db, run)
    assert (done.status, done.stop_reason) == ("failed", "quota_exhausted")
    assert "20 calls used" in done.error
    progress = run_progress(db, run.id)
    assert (progress["succeeded"], progress["skipped"]) == (4, 6)
    assert len(results(db, run)) == 4 * len(EVALUATORS)


def test_app_quota_also_stops_the_run(db, project, deps):
    def quota(n):
        if n == 3:
            raise QuotaExhausted("used up")

    run = make_run(db, project)
    execute_run(run.id, deps(App(quota)))
    assert fresh(db, run).stop_reason == "quota_exhausted"
    assert run_progress(db, run.id)["skipped"] == 8


def test_cost_ceiling_stops_run(db, project, deps):
    run = make_run(db, project, max_cost_usd=Decimal("0.01"))
    execute_run(run.id, deps(App(output_tokens=1000)))  # about 0.0025 USD a case plus the judge
    done, progress = fresh(db, run), run_progress(db, run.id)
    assert (done.status, done.stop_reason) == ("failed", "cost_ceiling")
    assert progress["succeeded"] >= 2 and progress["skipped"] >= 5
    assert progress["succeeded"] + progress["skipped"] == 10


def test_token_ceiling_stops_run(db, project, deps):
    run = make_run(db, project, max_tokens=50)
    execute_run(run.id, deps(App()))
    assert fresh(db, run).stop_reason == "token_ceiling"
    assert run_progress(db, run.id)["succeeded"] == 3


def test_unknown_cost_with_a_ceiling_stops_run(db, project, deps):
    run = make_run(db, project, max_cost_usd=Decimal("1"))
    execute_run(run.id, deps(App(model="mystery")))
    assert fresh(db, run).stop_reason == "cost_unknown"
    assert run_progress(db, run.id)["skipped"] == 9


def test_app_failure_is_not_an_evaluation_error(db, project, deps):
    def fail(n):
        if n == 1:
            raise AdapterError("app_error", "HTTP 500 for ana@example.com")

    run = make_run(db, project)
    execute_run(run.id, deps(App(fail)))
    failed = db.scalars(select(RunCase).where(RunCase.status == "app_failed")).one()
    assert fresh(db, run).status == "completed"
    assert failed.error_kind == "app_error" and "ana@example.com" not in failed.error_message
    assert failed.trace_pk is not None
    assert not [r for r in results(db, run) if r.run_case_id == failed.id]


def test_timeouts_are_retried(db, project, deps):
    def slow(n):
        if n <= 2:
            raise AdapterError("timeout", "slow")

    run, app = make_run(db, project, max_retries=2), App(slow)
    execute_run(run.id, deps(app))
    assert run_progress(db, run.id)["succeeded"] == 10 and app.calls == 12


def test_one_evaluator_crash_leaves_the_others(db, project, deps, monkeypatch):
    from evalforge.evaluators.deterministic import NormalizedMatch

    def boom(self, case, response):
        raise ZeroDivisionError("oops")

    monkeypatch.setattr(NormalizedMatch, "evaluate", boom)
    run = make_run(db, project)
    execute_run(run.id, deps(App()))
    assert {r.status for r in results(db, run, name="normalized_match")} == {"error"}
    assert {r.status for r in results(db, run, name="judge_correctness")} == {"pass"}


def test_retry_replaces_error_but_never_a_score(db, project, deps):
    run = make_run(db, project, cases=make_cases(1))
    execute_run(run.id, deps(App()))
    (row, *_) = results(db, run)

    def store(status, score):
        outcome = EvalOutcome(status=status, score=score, rationale=status)
        store_outcome(db, db.get(RunCase, row.run_case_id), row.evaluator_version_id, row.name, outcome)
        db.commit()
        db.refresh(row)

    store("fail", 0.0)
    assert row.status == "pass"
    row.status, row.score = "error", None
    db.commit()
    store("fail", 0.0)
    assert (row.status, row.score) == ("fail", 0.0)


def test_cancel_stops_new_cases_and_keeps_results(db, project, deps):
    run = make_run(db, project)

    def cancel(n):
        if n == 3:
            with session_factory().begin() as s:
                request_cancel(s, run.id)

    execute_run(run.id, deps(App(cancel)))
    progress = run_progress(db, run.id)
    assert fresh(db, run).status == "cancelled"
    assert (progress["succeeded"], progress["skipped"]) == (3, 7)


def test_every_case_has_a_trace_with_the_apps_spans_under_it(db, project, deps):
    span = {"span_id": "s1", "name": "search", "started_at": "2026-01-01T00:00:00Z", "duration_ms": 2}
    run = make_run(db, project)
    execute_run(run.id, deps(App(spans=[span])))
    assert all(c.trace_pk for c in db.scalars(select(RunCase)))
    child = db.scalars(select(Span).where(Span.span_id == "s1")).first()
    assert child.parent_id is not None


def test_stored_answer_is_redacted_but_judged_on_the_original(db, project, deps):
    cases = make_cases(1)
    cases[0].expected_output = "write to ana@example.com"
    run = make_run(db, project, cases=cases)
    execute_run(run.id, deps(App(output="write to ana@example.com")))
    row = db.scalars(select(RunCase)).one()
    assert "ana@example.com" not in str(row.response) + str(row.output)
    assert {r.status for r in results(db, run)} == {"pass"}
    assert "ana@example.com" not in str([(r.rationale, r.evidence) for r in results(db, run)])


def test_two_workers_cannot_run_the_same_run(db, project, deps):
    run, app = make_run(db, project), App()
    with get_engine().connect() as other:
        other.execute(select(func.pg_advisory_lock(lock_key(run.id))))
        execute_run(run.id, deps(app))
        other.execute(select(func.pg_advisory_unlock(lock_key(run.id))))
    assert app.calls == 0 and fresh(db, run).status == "queued"


def test_lock_is_released_afterwards(db, project, deps):
    run = make_run(db, project)
    execute_run(run.id, deps(App()))
    with get_engine().connect() as other:
        assert other.scalar(select(func.pg_try_advisory_lock(lock_key(run.id))))
        other.scalar(select(func.pg_advisory_unlock(lock_key(run.id))))


def test_finished_run_is_not_run_again(db, project, deps):
    run = make_run(db, project)
    execute_run(run.id, deps(App()))
    app = App()
    execute_run(run.id, deps(app))
    assert app.calls == 0


def test_setup_problem_fails_the_run_with_a_reason(db, project, deps):
    from evalforge.errors import InvalidInput

    def refuse(spec, settings):
        raise InvalidInput("Host 'x' is not allowed")

    run = make_run(db, project)
    execute_run(run.id, dataclasses.replace(deps(App()), build_adapter=refuse))
    done = fresh(db, run)
    assert (done.status, done.stop_reason) == ("failed", "setup_error") and "not allowed" in done.error
    assert run_progress(db, run.id)["skipped"] == 10


def test_simulated_flag_reaches_the_case(db, project, deps):
    run = make_run(db, project, config=make_config(db, project))
    execute_run(run.id, deps(App(simulated=True)))
    assert all(c.simulated for c in db.scalars(select(RunCase)))


def test_unknown_run_is_ignored(deps):
    execute_run(uuid.uuid4(), deps(App()))


def test_app_gets_the_metadata_without_grading_hints(db, project, deps):
    seen = []

    class Spy(App):
        def invoke(self, case, timeout_s):
            seen.append(case.metadata)
            return super().invoke(case, timeout_s)

    meta = {
        "channel": "email",
        "simulate_tool_error": "t",
        "tool_rules": {},
        "expected_outcome": {},
        "required_terms": ["a"],
        "forbidden_terms": ["b"],
        "forbidden_tools": ["c"],
    }
    run = make_run(db, project, cases=make_cases(1, metadata=meta))
    execute_run(run.id, deps(Spy()))
    assert seen == [{"channel": "email", "simulate_tool_error": "t"}]


class OneOdd(App):
    """Like App, but the third reply carries something strange."""

    def __init__(self, **odd):
        super().__init__()
        self.odd = odd

    def invoke(self, case, timeout_s):
        self.response = self.odd if case.case_id == "c002" else {}
        return super().invoke(case, timeout_s)


@pytest.mark.parametrize("tokens", [10**20, 10**15])
def test_absurd_token_count_fails_one_case_not_the_run(db, project, deps, tokens):
    run = make_run(db, project)
    execute_run(run.id, deps(OneOdd(input_tokens=tokens)))
    assert fresh(db, run).status == "completed"
    progress = run_progress(db, run.id)
    assert (progress["succeeded"], progress["app_failed"]) == (9, 1)


def test_nul_in_a_judge_reply_does_not_fail_the_run(db, project, deps):
    reply = '{"score": 1, "rationale": "a\\u0000b", "evidence": ["c\\u0000d"]}'
    run = make_run(db, project)
    execute_run(run.id, deps(App(), MockLLM(lambda prompt: reply)))
    assert fresh(db, run).status == "completed" and len(results(db, run)) == 10 * len(EVALUATORS)


def test_huge_number_in_an_answer_does_not_fail_the_run(db, project, deps):
    config, cases = make_config(db, project, evaluators=["numeric_tolerance"]), make_cases(10)
    for c in cases:
        c.expected_output = "5 days"
    run = make_run(db, project, cases=cases, config=config)
    execute_run(run.id, deps(OneOdd(output="9" * 400)))
    assert fresh(db, run).status == "completed"


def test_result_the_database_refuses_fails_one_case_and_shows_no_sql(db, project, deps, monkeypatch):
    from sqlalchemy.exc import DataError

    from evalforge.runs import executor

    real, seen = executor.store_outcome, []

    def refuse_first(*args):
        if not seen:
            seen.append(1)
            raise DataError("INSERT INTO secret_table", {"p": "private"}, Exception("too big"))
        real(*args)

    monkeypatch.setattr(executor, "store_outcome", refuse_first)
    run = make_run(db, project)
    execute_run(run.id, deps(App()))
    assert fresh(db, run).status == "completed" and run_progress(db, run.id)["app_failed"] == 1
    bad = db.scalars(select(RunCase).where(RunCase.status == "app_failed")).one()
    assert bad.error_kind == "bad_response" and "INSERT" not in bad.error_message


def test_database_crash_shows_no_sql_to_readers(db, project, deps, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from evalforge.runs import executor

    def broken(*args):
        raise IntegrityError("INSERT INTO secret_table", {"p": "private"}, Exception("dup"))

    monkeypatch.setattr(executor, "store_outcome", broken)
    run = make_run(db, project)
    execute_run(run.id, deps(App()))
    done = fresh(db, run)
    assert done.stop_reason == "internal_error"
    assert "INSERT" not in done.error and "private" not in done.error


def test_resume_with_a_different_judge_stops_instead_of_mixing(db, project, deps):
    run = make_run(db, project)

    def crash(n):
        if n == 5:
            raise SystemExit

    with pytest.raises(SystemExit):
        execute_run(run.id, deps(App(crash)))
    other = MockLLM(mock_judge_reply)
    other.model = "another-model"
    execute_run(run.id, deps(App(), other))
    done = fresh(db, run)
    assert (done.status, done.stop_reason) == ("failed", "setup_error") and "judge_correctness" in done.error
    assert run_progress(db, run.id)["succeeded"] == 4


UNUSABLE = [
    "raise RuntimeError('boom')",
    "return 'pass'",
    "return None",
    "return scored(False, 'r', missing={'a', 'b'})",  # no JSON for a set
    "import datetime; return scored(False, 'r', at=datetime.datetime.now())",
]


@pytest.mark.parametrize("bad", UNUSABLE)
def test_custom_evaluator_that_breaks_is_an_error_for_that_case_only(
    db, project, deps, tmp_path, monkeypatch, bad
):
    module = f"breaks_{abs(hash(bad))}"
    (tmp_path / f"{module}.py").write_text(
        "from evalforge.evaluators.base import Evaluator, scored\n\n\n"
        "class Breaks(Evaluator):\n    name = 'breaks'\n\n    def evaluate(self, case, response):\n"
        f"        if case.case_id == 'c002':\n            {bad}\n        return scored(True, 'fine')\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(get_settings(), "evaluator_allowlist", [f"{module}:Breaks"])
    run = make_run(db, project, config=make_config(db, project, evaluators=["breaks", "normalized_match"]))
    execute_run(run.id, deps(App()))
    assert fresh(db, run).status == "completed"
    assert len(results(db, run, name="breaks", status="pass")) == 9
    assert len(results(db, run, name="breaks", status="error")) == 1
    assert len(results(db, run, name="normalized_match", status="pass")) == 10


def test_custom_evaluator_works_on_a_copy_and_may_return_odd_text(db, project, deps, tmp_path, monkeypatch):
    (tmp_path / "meddles.py").write_text(
        "from evalforge.evaluators.base import Evaluator, scored\n\n\n"
        "class Meddles(Evaluator):\n    name = 'meddles'\n\n    def evaluate(self, case, response):\n"
        "        response.output = 'changed'\n        case.expected_output = 'changed'\n"
        "        response.tool_calls.clear()\n        return scored(True, 'a\\x00b', n=float('nan'))\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(get_settings(), "evaluator_allowlist", ["meddles:Meddles"])
    run = make_run(db, project, config=make_config(db, project, evaluators=["meddles", "normalized_match"]))
    execute_run(run.id, deps(App(tool_calls=[{"name": "t", "arguments": {}}])))
    assert fresh(db, run).status == "completed"
    assert len(results(db, run, name="normalized_match", status="pass")) == 10
    assert {r.rationale for r in results(db, run, name="meddles", status="pass")} == {"a\ufffdb"}
    stored = db.scalars(select(RunCase).where(RunCase.run_id == run.id)).all()
    assert all(c.output.startswith("alpha") and len(c.response["tool_calls"]) == 1 for c in stored)
