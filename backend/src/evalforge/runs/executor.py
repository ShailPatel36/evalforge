"""Runs every case of one run. Progress is committed case by case, so a restarted worker carries on."""

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import structlog
from pydantic import TypeAdapter
from sqlalchemy import Engine, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from evalforge.adapters.base import (
    Adapter,
    AdapterError,
    AdapterResponse,
    AppInput,
    SpanIn,
    invoke_with_retry,
)
from evalforge.adapters.registry import AdapterSpec, MockSpec, PythonSpec, RestSpec
from evalforge.datasets.importer import CaseIn
from evalforge.datasets.service import to_case_in
from evalforge.errors import EvalForgeError, InfraError, InvalidInput
from evalforge.evaluators.base import GRADING_KEYS, EvalOutcome, Evaluator, EvaluatorSpec
from evalforge.evaluators.judge import Judge
from evalforge.evaluators.registry import build_evaluators, ensure_version
from evalforge.llm.base import LLMProvider, QuotaExhausted
from evalforge.llm.pricing import estimate_cost
from evalforge.models import Case, EvaluationResult, ExperimentConfig, Project, Run, RunCase
from evalforge.reviews.answers import answer_hash
from evalforge.runs.service import FINISHED, RunLimits, skip_unfinished
from evalforge.settings import Settings
from evalforge.storable import storable
from evalforge.tracing.redact import redact
from evalforge.tracing.schema import TraceIn
from evalforge.tracing.service import ingest_trace

log = structlog.get_logger()
HEARTBEAT_S = 10
ROOT_SPAN = "evalforge-root"
_ADAPTER_SPEC: TypeAdapter[MockSpec | RestSpec | PythonSpec] = TypeAdapter(AdapterSpec)


@dataclass(frozen=True)
class ExecutorDeps:
    session_factory: sessionmaker[Session]
    settings: Settings
    llm: LLMProvider
    build_adapter: Callable[[MockSpec | RestSpec | PythonSpec, Settings], Adapter]
    sleep: Callable[[float], None] = time.sleep


class _Stop:
    """Why a run must not start any more cases. The first reason wins."""

    def __init__(self) -> None:
        self.reason: str | None = None
        self.detail = ""
        self._lock = threading.Lock()

    def set(self, reason: str, detail: str) -> None:
        with self._lock:
            if self.reason is None:
                self.reason, self.detail = reason, detail


@dataclass
class _Spend:
    usd: Decimal = Decimal(0)
    tokens: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, usd: Decimal, tokens: int) -> None:
        with self.lock:
            self.usd += usd
            self.tokens += tokens


def _describe(exc: BaseException) -> str:
    """Database errors quote the SQL and its values, so readers of the API get only the kind of error."""
    if isinstance(exc, SQLAlchemyError):
        return f"Database problem: {type(exc).__name__}. The worker's log has the details."
    return f"{type(exc).__name__}: {exc}"


def lock_key(run_id: uuid.UUID) -> int:
    return int.from_bytes(run_id.bytes[:8], "big", signed=True)


@contextmanager
def _run_lock(engine: Engine, run_id: uuid.UUID) -> Iterator[bool]:
    """A database lock held for the whole run. PostgreSQL drops it by itself if the worker dies."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        got = bool(conn.scalar(select(func.pg_try_advisory_lock(lock_key(run_id)))))
        try:
            yield got
        finally:
            if got:
                conn.execute(select(func.pg_advisory_unlock(lock_key(run_id))))


@contextmanager
def _heartbeat(factory: sessionmaker[Session], run_id: uuid.UUID) -> Iterator[None]:
    done = threading.Event()

    def beat() -> None:
        while not done.wait(HEARTBEAT_S):
            try:
                with factory.begin() as db:
                    db.execute(update(Run).where(Run.id == run_id).values(heartbeat_at=func.now()))
            except Exception:
                log.warning("heartbeat_failed", run_id=str(run_id), exc_info=True)

    thread = threading.Thread(target=beat, daemon=True, name=f"heartbeat-{run_id}")
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def store_outcome(
    db: Session, run_case: RunCase, evaluator_version_id: uuid.UUID, name: str, outcome: EvalOutcome
) -> None:
    """Save one result. A result that exists is only replaced if it was an evaluation error."""
    values = outcome.model_dump(exclude={"judge_cost_usd"}) | {
        "judge_cost_usd": outcome.judge_cost_usd,
        "name": name,
    }
    db.execute(
        insert(EvaluationResult)
        .values(
            id=uuid.uuid4(),
            project_id=run_case.project_id,
            run_id=run_case.run_id,
            run_case_id=run_case.id,
            evaluator_version_id=evaluator_version_id,
            **values,
        )
        .on_conflict_do_update(
            index_elements=["run_case_id", "evaluator_version_id"],
            set_=values,
            where=EvaluationResult.status == "error",
        )
    )


def execute_run(run_id: uuid.UUID, deps: ExecutorDeps) -> None:
    engine = deps.session_factory.kw["bind"]
    with _run_lock(engine, run_id) as got:
        if not got:
            log.info("run_already_claimed", run_id=str(run_id))
            return
        with deps.session_factory.begin() as db:
            claimed = db.scalar(
                update(Run)
                .where(Run.id == run_id, Run.status.not_in(FINISHED))
                .values(
                    status="running",
                    heartbeat_at=func.now(),
                    started_at=func.coalesce(Run.started_at, func.now()),
                )
                .returning(Run.id)
            )
            db.execute(
                update(RunCase)
                .where(RunCase.run_id == run_id, RunCase.status == "running")
                .values(status="pending")
            )
        if claimed is None:
            return
        stop = _Stop()
        try:
            with _heartbeat(deps.session_factory, run_id):
                _RunJob(run_id, deps, stop).execute()
        except EvalForgeError as exc:
            stop.set("setup_error", exc.message)
        except Exception as exc:
            log.exception("run_crashed", run_id=str(run_id))
            stop.set("internal_error", _describe(exc))
        _finish(run_id, deps, stop)


def _finish(run_id: uuid.UUID, deps: ExecutorDeps, stop: _Stop) -> None:
    status = {None: "completed", "cancelled": "cancelled"}.get(stop.reason, "failed")
    with deps.session_factory.begin() as db:
        skip_unfinished(db, run_id)
        db.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(
                status=status,
                stop_reason=stop.reason,
                error=redact(stop.detail) or None,
                finished_at=func.now(),
            )
        )
    log.info("run_finished", run_id=str(run_id), status=status, stop_reason=stop.reason)


class _RunJob:
    def __init__(self, run_id: uuid.UUID, deps: ExecutorDeps, stop: _Stop) -> None:
        self.run_id, self.deps, self.stop = run_id, deps, stop
        with deps.session_factory.begin() as db:
            run = db.get_one(Run, run_id)
            body = db.get_one(ExperimentConfig, run.config_id).body
            self.limits = RunLimits.model_validate(run.limits)
            self.redact_fields = {f.lower() for f in db.get_one(Project, run.project_id).redact_fields}
            self.adapter = deps.build_adapter(_ADAPTER_SPEC.validate_python(body["adapter"]), deps.settings)
            specs = [EvaluatorSpec.model_validate(e) for e in body["evaluators"]]
            self.suite: list[tuple[uuid.UUID, Evaluator]] = [
                (ensure_version(db, run.project_id, e).id, e) for e in build_evaluators(specs, deps.llm)
            ]
            self._refuse_mixed_evaluators(db)
            run.pricing_version = estimate_cost(None, None, None).pricing_version
            app = db.execute(
                select(
                    func.coalesce(func.sum(RunCase.app_cost_usd), 0),
                    func.coalesce(func.sum(RunCase.input_tokens), 0)
                    + func.coalesce(func.sum(RunCase.output_tokens), 0),
                ).where(RunCase.run_id == run_id)
            ).one()
            judged = db.scalar(
                select(func.coalesce(func.sum(EvaluationResult.judge_cost_usd), 0)).where(
                    EvaluationResult.run_id == run_id
                )
            )
            self.spend = _Spend(Decimal(app[0]) + Decimal(judged or 0), int(app[1]))

    def _refuse_mixed_evaluators(self, db: Session) -> None:
        """A resumed run must score the rest as it scored the start, or its numbers mean nothing."""
        used = db.execute(
            select(EvaluationResult.evaluator_version_id, EvaluationResult.name)
            .where(EvaluationResult.run_id == self.run_id)
            .distinct()
        )
        current = {version_id for version_id, _ in self.suite}
        if changed := sorted({name for version_id, name in used if version_id not in current}):
            raise InvalidInput(
                f"The run started with a different version of {', '.join(changed)}, for example another "
                "judge model. Start a new run instead."
            )

    def execute(self) -> None:
        with self.deps.session_factory() as db:
            pending = db.scalars(
                select(RunCase.id)
                .where(RunCase.run_id == self.run_id, RunCase.status == "pending")
                .order_by(RunCase.case_id)
            ).all()
        with ThreadPoolExecutor(self.limits.concurrency, thread_name_prefix="case") as pool:
            futures = [pool.submit(self._guarded, case_id) for case_id in pending]
        for future in futures:
            future.result()

    def _guarded(self, run_case_id: uuid.UUID) -> None:
        try:
            if not self._should_stop():
                self._case(run_case_id)
        except BaseException as exc:
            self.stop.set("internal_error", _describe(exc))
            raise

    def _should_stop(self) -> bool:
        if self.stop.reason:
            return True
        with self.deps.session_factory() as db:
            if db.scalar(select(Run.cancel_requested).where(Run.id == self.run_id)):
                self.stop.set("cancelled", "Cancelled on request")
        limits, spend = self.limits, self.spend
        if limits.max_cost_usd is not None and spend.usd >= limits.max_cost_usd:
            self.stop.set("cost_ceiling", f"Estimated cost reached {limits.max_cost_usd} USD")
        if limits.max_tokens is not None and spend.tokens >= limits.max_tokens:
            self.stop.set("token_ceiling", f"App tokens reached {limits.max_tokens}")
        return self.stop.reason is not None

    def _case(self, run_case_id: uuid.UUID) -> None:
        with self.deps.session_factory.begin() as db:
            run_case = db.get_one(RunCase, run_case_id)
            run_case.status = "running"
            case = to_case_in(db.get_one(Case, run_case.case_pk))

        started_at, clock = datetime.now(UTC), time.perf_counter()
        response: AdapterResponse | None = None
        failure: AdapterError | None = None
        try:
            response = invoke_with_retry(
                self.adapter,
                AppInput(
                    case_id=case.case_id,
                    input=case.input,
                    metadata={k: v for k, v in case.metadata.items() if k not in GRADING_KEYS},
                ),
                self.limits.timeout_s,
                self.limits.max_retries,
                self.deps.sleep,
            )
        except AdapterError as exc:
            failure = exc
        except QuotaExhausted as exc:
            self.stop.set("quota_exhausted", str(exc))
            return
        except Exception as exc:
            failure = AdapterError("app_error", f"{type(exc).__name__}: {exc}")
        elapsed_ms = (time.perf_counter() - clock) * 1000

        outcomes: list[tuple[uuid.UUID, Evaluator, EvalOutcome]] = []
        app_cost: Decimal | None = None
        if response is not None:
            app_cost = estimate_cost(response.model, response.input_tokens, response.output_tokens).usd
            self.spend.add(
                app_cost or Decimal(0), (response.input_tokens or 0) + (response.output_tokens or 0)
            )
            for version_id, evaluator in self.suite:
                try:
                    outcome = _evaluate(evaluator, case, response)
                except QuotaExhausted as exc:
                    self.stop.set("quota_exhausted", str(exc))
                    return
                except InfraError as exc:
                    self.stop.set("judge_unavailable", exc.message)
                    return
                except Exception as exc:
                    outcome = EvalOutcome(
                        status="error", score=None, rationale=f"{type(exc).__name__}: {exc}"
                    )
                self.spend.add(outcome.judge_cost_usd or Decimal(0), 0)
                outcomes.append((version_id, evaluator, outcome))
            if self.limits.max_cost_usd is not None and (
                app_cost is None or any(_cost_is_unknown(e, o) for _, e, o in outcomes)
            ):
                self.stop.set(
                    "cost_unknown", "A cost ceiling is set but this case's cost cannot be estimated"
                )

        try:
            self._save(run_case_id, case.input, started_at, elapsed_ms, response, failure, app_cost, outcomes)
        except DataError:
            log.warning("reply_not_storable", run_case_id=str(run_case_id), exc_info=True)
            failure = AdapterError("bad_response", "The app's reply has a value that cannot be stored")
            self._save(run_case_id, case.input, started_at, elapsed_ms, None, failure, None, [])

    def _save(
        self,
        run_case_id: uuid.UUID,
        question: str,
        started_at: datetime,
        elapsed_ms: float,
        response: AdapterResponse | None,
        failure: AdapterError | None,
        app_cost: Decimal | None,
        outcomes: Sequence[tuple[uuid.UUID, Evaluator, EvalOutcome]],
    ) -> None:
        """Everything about one case in one transaction: either all of it is stored or none."""
        with self.deps.session_factory.begin() as db:
            run_case = db.get_one(RunCase, run_case_id)
            trace = _trace(run_case_id, question, started_at, elapsed_ms, response, failure)
            stored, _ = ingest_trace(db, run_case.project_id, trace)
            run_case.trace_pk = stored.id
            run_case.finished_at = func.now()
            if response is None:
                assert failure is not None
                run_case.status = "app_failed"
                run_case.error_kind = failure.kind
                run_case.error_message = redact(failure.message.replace("\x00", "\ufffd"))
                return
            run_case.status = "succeeded"
            run_case.output = redact(response.output)
            run_case.response = redact(
                response.model_dump(mode="json", include={"retrieved", "tool_calls", "model"}),
                self.redact_fields,
            )
            run_case.answer_hash = answer_hash(
                run_case.case_pk,
                run_case.output,
                run_case.response["retrieved"],
                run_case.response["tool_calls"],
            )
            run_case.latency_ms = response.latency_ms
            run_case.input_tokens = response.input_tokens
            run_case.output_tokens = response.output_tokens
            run_case.app_cost_usd = app_cost
            run_case.simulated = response.simulated
            for version_id, evaluator, outcome in outcomes:
                clean = outcome.model_copy(
                    update={
                        "rationale": redact(storable(outcome.rationale)),
                        "evidence": redact(storable(outcome.evidence), self.redact_fields),
                    }
                )
                store_outcome(db, run_case, version_id, evaluator.name, clean)


def _cost_is_unknown(evaluator: Evaluator, outcome: EvalOutcome) -> bool:
    return (
        isinstance(evaluator, Judge) and outcome.status != "not_applicable" and outcome.judge_cost_usd is None
    )


def _evaluate(evaluator: Evaluator, case: CaseIn, response: AdapterResponse) -> EvalOutcome:
    """The result of one check, in a form that can be stored. Custom code gets copies, because it could change
    what later checks see, and it can return anything."""
    if evaluator.source_hash:
        case, response = case.model_copy(deep=True), response.model_copy(deep=True)
    outcome = evaluator.evaluate(case, response)
    if not isinstance(outcome, EvalOutcome):
        raise TypeError(f"{evaluator.name} returned {outcome!r:.100}, not an EvalOutcome")
    evidence = storable(outcome.evidence)
    json.dumps(evidence)  # raises here, for this check alone, and not later for the whole run
    return outcome.model_copy(update={"evidence": evidence, "rationale": storable(outcome.rationale)})


def _trace(
    run_case_id: uuid.UUID,
    question: str,
    started_at: datetime,
    elapsed_ms: float,
    response: AdapterResponse | None,
    failure: AdapterError | None,
) -> TraceIn:
    duration = response.latency_ms if response and response.latency_ms is not None else elapsed_ms
    attributes: dict[str, Any] = {}
    if response:
        attributes = {
            "gen_ai.request.model": response.model,
            "gen_ai.usage.input_tokens": response.input_tokens,
            "gen_ai.usage.output_tokens": response.output_tokens,
        }
    if failure:
        attributes = {"error.type": failure.kind, "error.message": failure.message}
    root = SpanIn(
        span_id=ROOT_SPAN,
        name="app call",
        kind="agent",
        started_at=started_at,
        duration_ms=duration,
        status="error" if failure else "ok",
        attributes=attributes,
    )
    children = (
        [s.model_copy(update={"parent_id": s.parent_id or ROOT_SPAN}) for s in response.spans]
        if response
        else []
    )
    return TraceIn(
        trace_id=f"run-case-{run_case_id}",
        name="evaluation case",
        started_at=started_at,
        duration_ms=duration,
        status="error" if failure else "ok",
        input=question,
        output=response.model_dump(mode="json", include={"output", "retrieved", "tool_calls"})
        if response
        else None,
        model=response.model if response else None,
        usage={"input_tokens": response.input_tokens, "output_tokens": response.output_tokens}
        if response
        else {},
        simulated=bool(response and response.simulated),
        spans=[root, *children],
    )
