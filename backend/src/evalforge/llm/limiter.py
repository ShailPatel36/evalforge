import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from redis import Redis

from evalforge.llm.base import QuotaExhausted

# Google's free-tier daily quota resets at midnight Pacific time:
# https://aistudio.google.com/docs/rate-limits (read 2026-12-27)
_RESET_ZONE = ZoneInfo("America/Los_Angeles")


class RateLimiter:
    """Shared by every worker through Redis, so the limits hold for all of them together."""

    def __init__(
        self,
        redis: Redis,
        name: str,
        rpm: int,
        rpd: int,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._redis, self._name = redis, name
        self._rpm, self._rpd = rpm, rpd
        self._clock, self._sleep = clock, sleep

    def _take(self, window: str, limit: int, ttl_s: int) -> bool:
        key = f"evalforge:quota:{self._name}:{window}"
        count = self._redis.incr(key)
        self._redis.expire(key, ttl_s)
        if count > limit:
            self._redis.decr(key)
            return False
        return True

    def acquire(self) -> None:
        """Wait for a free slot this minute; raise QuotaExhausted if today's are gone."""
        if self._rpm < 1 or self._rpd < 1:
            raise QuotaExhausted("Model calls are switched off by a limit of 0")
        while not self._take(f"minute:{int(self._clock() // 60)}", self._rpm, 120):
            self._sleep(60 - self._clock() % 60 + 0.1)
        day = datetime.fromtimestamp(self._clock(), _RESET_ZONE).date().isoformat()
        if not self._take(f"day:{day}", self._rpd, 2 * 86400):
            raise QuotaExhausted(f"Reached {self._rpd} model calls for {day} (Pacific time)")
