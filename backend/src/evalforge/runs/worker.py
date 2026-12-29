"""`python -m evalforge.runs.worker`: takes runs from the queue and executes them, one at a time."""

import signal
import threading
import time
import uuid

import structlog
from redis import Redis, RedisError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from evalforge.adapters.registry import build_adapter
from evalforge.db import session_factory
from evalforge.evaluators.registry import catalogue, default_llm
from evalforge.logs import configure_logging
from evalforge.models import Run
from evalforge.runs.executor import ExecutorDeps, execute_run
from evalforge.runs.queue import RunQueue
from evalforge.settings import get_settings

log = structlog.get_logger()
RECOVER_EVERY_S = 15


def recover_stalled(db: Session, queue: RunQueue, older_than_s: float = 60) -> list[uuid.UUID]:
    """Put back runs that no live worker holds. A false alarm is harmless: the run's lock stops a second copy."""
    db.rollback()  # see the latest committed state
    cutoff = func.now() - text(f"interval '{float(older_than_s)} seconds'")
    requeued = []
    rows = db.execute(
        select(
            Run.id,
            Run.status,
            (Run.heartbeat_at < cutoff).label("silent"),
            (Run.created_at < cutoff).label("old"),
        )
        .where(Run.status.in_(["queued", "running"]))
        .order_by(Run.created_at)
    ).all()
    for run in rows:
        if queue.is_waiting(run.id):
            continue
        lost = (not queue.is_processing(run.id)) or run.old if run.status == "queued" else run.silent
        if lost:
            queue.push(run.id)
            requeued.append(run.id)
    return requeued


def work(stop: threading.Event) -> None:
    settings = get_settings()
    catalogue()  # a custom evaluator that cannot be used must stop the start, not every run
    redis = Redis.from_url(settings.redis_url)
    queue = RunQueue(redis)
    deps = ExecutorDeps(session_factory(), settings, default_llm(settings, redis), build_adapter)
    log.info("worker_started", provider=settings.llm_provider)
    next_recovery = 0.0
    while not stop.is_set():
        try:
            if time.monotonic() >= next_recovery:
                with session_factory()() as db:
                    if requeued := recover_stalled(db, queue):
                        log.warning("runs_requeued", run_ids=[str(r) for r in requeued])
                next_recovery = time.monotonic() + RECOVER_EVERY_S
            run_id = queue.pop(1)
            if run_id is None:
                continue
            log.info("run_started", run_id=str(run_id))
            execute_run(run_id, deps)
            queue.ack(run_id)
        except Exception as exc:
            # Redis or PostgreSQL is away. The run stays recorded, and recovery picks it up later.
            log.error(
                "worker_error", error=type(exc).__name__, redis=isinstance(exc, RedisError), exc_info=True
            )
            stop.wait(2)


def main() -> None:
    configure_logging()
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    work(stop)


if __name__ == "__main__":
    main()
