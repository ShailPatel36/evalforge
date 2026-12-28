import uuid

from redis import Redis

_WAITING = "evalforge:runs:waiting"
_PROCESSING = "evalforge:runs:processing"


class RunQueue:
    """Carries run IDs to workers. Losing Redis loses no work: recover_stalled rebuilds it from the database."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def push(self, run_id: uuid.UUID) -> None:
        with self._redis.pipeline() as pipe:
            pipe.lrem(_PROCESSING, 0, str(run_id))
            pipe.lrem(_WAITING, 0, str(run_id))
            pipe.lpush(_WAITING, str(run_id))
            pipe.execute()

    def pop(self, timeout_s: int) -> uuid.UUID | None:
        raw = self._redis.blmove(_WAITING, _PROCESSING, timeout_s, "RIGHT", "LEFT")
        return uuid.UUID(raw.decode() if isinstance(raw, bytes) else raw) if raw else None

    def ack(self, run_id: uuid.UUID) -> None:
        self._redis.lrem(_PROCESSING, 0, str(run_id))

    def is_waiting(self, run_id: uuid.UUID) -> bool:
        return self._redis.lpos(_WAITING, str(run_id)) is not None

    def is_processing(self, run_id: uuid.UUID) -> bool:
        return self._redis.lpos(_PROCESSING, str(run_id)) is not None

    def depth(self) -> int:
        return int(self._redis.llen(_WAITING))
