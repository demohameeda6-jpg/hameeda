import logging
from contextlib import contextmanager
from datetime import timedelta

import redis
from django.db import IntegrityError
from django.utils import timezone

from .models import IdempotencyRecord
from .redis_client import get_redis

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


def claim_fast(key: str, ttl_seconds: int = 86400) -> bool:
    try:
        return bool(get_redis().set(f"idem:{key}", "1", nx=True, ex=ttl_seconds))
    except Exception:
        logger.warning("redis idempotency unavailable, falling back to db for %s", key)
        return claim_durable(key, "fast", ttl_seconds)


def release_fast(key: str):
    try:
        get_redis().delete(f"idem:{key}")
    except redis.RedisError:
        _log.debug("suppressed %s", "error", exc_info=True)
        IdempotencyRecord.objects.filter(key=key).delete()


def claim_durable(key: str, scope: str, ttl_seconds: int = 7 * 86400) -> bool:
    try:
        IdempotencyRecord.objects.create(key=key, scope=scope, expires_at=timezone.now() + timedelta(seconds=ttl_seconds))
        return True
    except IntegrityError:
        rec = IdempotencyRecord.objects.filter(key=key).first()
        if rec and rec.expires_at <= timezone.now():
            IdempotencyRecord.objects.filter(pk=rec.pk).delete()
            return claim_durable(key, scope, ttl_seconds)
        return False


def stored_response(key: str):
    rec = IdempotencyRecord.objects.filter(key=key, status="done").first()
    return rec.response if rec else None


def finish(key: str, response=None):
    IdempotencyRecord.objects.filter(key=key).update(status="done", response=response)


@contextmanager
def once(key: str, scope: str = "op", ttl_seconds: int = 86400):
    got = claim_durable(key, scope, ttl_seconds)
    try:
        yield got
    except Exception:
        if got:
            IdempotencyRecord.objects.filter(key=key).delete()
        raise
    else:
        if got:
            finish(key)


def purge_expired() -> int:
    n, _ = IdempotencyRecord.objects.filter(expires_at__lte=timezone.now()).delete()
    return n
