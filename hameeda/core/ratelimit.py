import functools
import logging
import time
import uuid
from dataclasses import dataclass

from django.http import JsonResponse

from .redis_client import get_redis

logger = logging.getLogger(__name__)

SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then retry = (tonumber(oldest[2]) + window) - now end
  return {0, count, retry}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, count + 1, 0}
"""

TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local rate = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local state = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then tokens = capacity; ts = now end
local delta = math.max(0, now - ts) / 1000.0
tokens = math.min(capacity, tokens + delta * rate)
local allowed = 0
local wait = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  wait = math.ceil(((cost - tokens) / rate) * 1000)
end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('PEXPIRE', key, math.ceil((capacity / rate) * 1000) + 1000)
return {allowed, wait}
"""


@dataclass
class Decision:
    allowed: bool
    remaining: int
    retry_after_ms: int


class _Scripts:
    sliding = None
    bucket = None
    client_id = None


def _scripts():
    r = get_redis()
    if _Scripts.client_id != id(r):
        _Scripts.sliding = r.register_script(SLIDING_WINDOW_LUA)
        _Scripts.bucket = r.register_script(TOKEN_BUCKET_LUA)
        _Scripts.client_id = id(r)
    return _Scripts


def _now_ms() -> int:
    return int(time.time() * 1000)


def hit(key: str, limit: int, window_seconds: int) -> Decision:
    try:
        s = _scripts()
        allowed, count, retry = s.sliding(
            keys=[f"rl:sw:{key}"],
            args=[_now_ms(), window_seconds * 1000, limit, f"{_now_ms()}-{uuid.uuid4().hex[:8]}"],
        )
        return Decision(bool(int(allowed)), max(0, limit - int(count)), int(retry))
    except Exception:
        logger.warning("rate limiter unavailable, failing open for %s", key, exc_info=True)
        return Decision(True, limit, 0)


def take(key: str, rate_per_sec: float, capacity: int, cost: int = 1) -> Decision:
    try:
        s = _scripts()
        allowed, wait = s.bucket(keys=[f"rl:tb:{key}"], args=[rate_per_sec, capacity, _now_ms(), cost])
        return Decision(bool(int(allowed)), 0, int(wait))
    except Exception:
        logger.warning("token bucket unavailable, failing open for %s", key, exc_info=True)
        return Decision(True, capacity, 0)


def wait_for_token(key: str, rate_per_sec: float, capacity: int, max_wait_s: float = 10.0) -> bool:
    deadline = time.monotonic() + max_wait_s
    while True:
        d = take(key, rate_per_sec, capacity)
        if d.allowed:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(remaining, max(0.01, d.retry_after_ms / 1000)))


def client_ip(request) -> str:
    from django.conf import settings
    trusted = getattr(settings, "TRUSTED_PROXY_COUNT", 1)
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff and trusted:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if len(parts) >= trusted:
            return parts[-trusted]
    return request.META.get("REMOTE_ADDR", "unknown")


def ratelimit(scope: str, limit: int, window: int, key: str = "ip", methods=("POST",)):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method in methods:
                if key == "user" and request.user.is_authenticated:
                    ident = f"u{request.user.pk}"
                elif key == "ip+field":
                    ident = f"{client_ip(request)}:{(request.POST.get('email') or request.POST.get('username') or '').lower()[:120]}"
                else:
                    ident = client_ip(request)
                d = hit(f"{scope}:{ident}", limit, window)
                if not d.allowed:
                    resp = JsonResponse({"error": "rate_limited", "retry_after_ms": d.retry_after_ms}, status=429)
                    resp["Retry-After"] = str(max(1, d.retry_after_ms // 1000))
                    return resp
            return view(request, *args, **kwargs)
        return wrapped
    return decorator
