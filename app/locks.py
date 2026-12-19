import logging
from contextlib import contextmanager

import redis
from django.conf import settings

logger = logging.getLogger(__name__)


@contextmanager
def task_lock(name, timeout=300):
    client = redis.Redis.from_url(settings.REDIS_URL)
    lock = client.lock(f"lock:{name}", timeout=timeout)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        logger.debug("Lock %s busy, skipping this run", name)
    try:
        yield acquired
    finally:
        if acquired:
            try:
                lock.release()
            except redis.exceptions.LockError:
                pass
