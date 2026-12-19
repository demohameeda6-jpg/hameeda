import logging
import time
from contextlib import contextmanager

import redis

from .redis_client import get_redis

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"


class CircuitOpen(Exception):
    def __init__(self, name, retry_in):
        super().__init__(f"circuit {name} is open, retry in {retry_in:.1f}s")
        self.name = name
        self.retry_in = retry_in


class CircuitBreaker:
    def __init__(self, name: str, failure_threshold: int = 5, window_s: int = 60, cooldown_s: int = 30,
                 half_open_max: int = 1):
        self.name = name
        self.failure_threshold = failure_threshold
        self.window_s = window_s
        self.cooldown_s = cooldown_s
        self.half_open_max = half_open_max
        self._k = f"cb:{name}"

    def _r(self):
        return get_redis()

    def state(self) -> str:
        try:
            opened = self._r().get(f"{self._k}:opened")
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            return CLOSED
        if not opened:
            return CLOSED
        if time.time() - float(opened) >= self.cooldown_s:
            return HALF_OPEN
        return OPEN

    def retry_in(self) -> float:
        try:
            opened = float(self._r().get(f"{self._k}:opened") or 0)
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            return 0.0
        return max(0.0, self.cooldown_s - (time.time() - opened))

    def allow(self) -> bool:
        st = self.state()
        if st == CLOSED:
            return True
        if st == OPEN:
            return False
        try:
            n = self._r().incr(f"{self._k}:probe")
            self._r().expire(f"{self._k}:probe", self.cooldown_s)
            return n <= self.half_open_max
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            return True

    def record_success(self):
        try:
            p = self._r().pipeline()
            p.delete(f"{self._k}:opened", f"{self._k}:fails", f"{self._k}:probe")
            p.execute()
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass

    def record_failure(self):
        try:
            r = self._r()
            if self.state() == HALF_OPEN:
                r.set(f"{self._k}:opened", time.time())
                r.delete(f"{self._k}:probe")
                logger.warning("circuit %s re-opened after failed probe", self.name)
                return
            n = r.incr(f"{self._k}:fails")
            if n == 1:
                r.expire(f"{self._k}:fails", self.window_s)
            if n >= self.failure_threshold:
                if r.set(f"{self._k}:opened", time.time(), nx=True):
                    logger.error("circuit %s opened after %d failures", self.name, n)
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass

    @contextmanager
    def guard(self):
        if not self.allow():
            raise CircuitOpen(self.name, self.retry_in())
        try:
            yield
        except Exception:
            self.record_failure()
            raise
        else:
            self.record_success()

    def snapshot(self) -> dict:
        try:
            fails = int(self._r().get(f"{self._k}:fails") or 0)
        except redis.RedisError:
            _log.debug("suppressed %s", "error", exc_info=True)
            fails = -1
        return {"name": self.name, "state": self.state(), "recent_failures": fails, "retry_in": round(self.retry_in(), 1)}


_registry = {}


def breaker(name: str, **kw) -> CircuitBreaker:
    b = _registry.get(name)
    if b is None:
        b = CircuitBreaker(name, **kw)
        _registry[name] = b
    return b


def all_breakers():
    return list(_registry.values())
