import uuid
from datetime import UTC, datetime, timedelta

from evalforge.runs.queue import RunQueue
from evalforge.runs.worker import recover_stalled
from tests.integration.helpers import make_run


def test_push_pop_ack(redis):
    q, run_id = RunQueue(redis), uuid.uuid4()
    q.push(run_id)
    assert q.pop(1) == run_id
    assert not q.is_waiting(run_id) and q.is_processing(run_id)
    q.ack(run_id)
    assert not q.is_processing(run_id)


def test_pop_on_an_empty_queue_returns_none(redis):
    assert RunQueue(redis).pop(1) is None


def test_pushing_twice_queues_once(redis):
    q, run_id = RunQueue(redis), uuid.uuid4()
    q.push(run_id)
    q.push(run_id)
    assert q.pop(1) == run_id and q.pop(1) is None


def test_queued_run_missing_from_redis_is_requeued(db, project, redis):
    run, q = make_run(db, project), RunQueue(redis)
    assert recover_stalled(db, q) == [run.id]
    assert recover_stalled(db, q) == []


def test_stalled_run_is_requeued(db, project, redis):
    run, q = make_run(db, project), RunQueue(redis)
    q.push(run.id)
    q.pop(1)
    run.status, run.heartbeat_at = "running", datetime.now(UTC) - timedelta(seconds=120)
    db.commit()
    assert recover_stalled(db, q) == [run.id]
    assert q.is_waiting(run.id) and not q.is_processing(run.id)


def test_healthy_run_is_left_alone(db, project, redis):
    run, q = make_run(db, project), RunQueue(redis)
    q.push(run.id)
    q.pop(1)
    run.status, run.heartbeat_at = "running", datetime.now(UTC)
    db.commit()
    assert recover_stalled(db, q) == []


def test_worker_that_died_before_starting_a_run_does_not_strand_it(db, project, redis):
    run, q = make_run(db, project), RunQueue(redis)
    q.push(run.id)
    q.pop(1)
    assert recover_stalled(db, q, older_than_s=60) == []
    run.created_at = datetime.now(UTC) - timedelta(seconds=120)
    db.commit()
    assert recover_stalled(db, q, older_than_s=60) == [run.id]
