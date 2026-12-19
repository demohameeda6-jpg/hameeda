import threading

import redis
from django.conf import settings

_lock = threading.Lock()
_clients = {}


def get_redis(alias: str = "default") -> "redis.Redis":
    with _lock:
        client = _clients.get(alias)
        if client is not None:
            return client
        if getattr(settings, "REDIS_FAKE", False):
            import fakeredis
            client = fakeredis.FakeRedis()
        else:
            url = getattr(settings, "REDIS_URLS", {}).get(alias) or settings.REDIS_URL
            pool = redis.ConnectionPool.from_url(
                url,
                max_connections=getattr(settings, "REDIS_MAX_CONNECTIONS", 100),
                socket_timeout=getattr(settings, "REDIS_SOCKET_TIMEOUT", 3),
                socket_connect_timeout=2,
                health_check_interval=30,
                retry_on_timeout=True,
            )
            client = redis.Redis(connection_pool=pool)
        _clients[alias] = client
        return client


def reset_clients():
    with _lock:
        _clients.clear()
