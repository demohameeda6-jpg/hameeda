import logging

import redis
from django.conf import settings

from hameeda.core.redis_client import get_redis

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


def window_seconds(platform: str) -> float:
    return float(getattr(settings, "REPLY_DEBOUNCE_SECONDS", {}).get(platform, {"whatsapp": 4, "instagram": 4, "email": 0}.get(platform, 0)))


def schedule(conv_id: int, message_id: int, platform: str):
    from .tasks import reply_turn
    delay = window_seconds(platform)
    key = f"debounce:{conv_id}"
    try:
        r = get_redis()
        r.set(key, message_id, ex=int(delay) + 120)
    except Exception:
        logger.warning("debounce store unavailable, replying without debounce")
    reply_turn.apply_async(args=[conv_id, message_id], countdown=delay)


def is_latest(conv_id: int, message_id: int) -> bool:
    try:
        v = get_redis().get(f"debounce:{conv_id}")
    except redis.RedisError:
        _log.debug("suppressed %s", "error", exc_info=True)
        return True
    if v is None:
        return True
    try:
        return int(v) <= int(message_id)
    except ValueError:
        return True
