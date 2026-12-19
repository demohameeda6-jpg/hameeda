import logging
import time

from django.conf import settings
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .circuit import all_breakers
from .crypto import constant_time_equals
from .redis_client import get_redis

_log = logging.getLogger(__name__)


@never_cache
@require_GET
def healthz(request):
    return JsonResponse({"status": "ok"})


def _check_db():
    started = time.perf_counter()
    with connection.cursor() as c:
        c.execute("SELECT 1")
        c.fetchone()
    return round((time.perf_counter() - started) * 1000, 1)


def _check_redis():
    started = time.perf_counter()
    get_redis().ping()
    return round((time.perf_counter() - started) * 1000, 1)


def _check_inference():
    from hameeda.ai.inference_client import inference
    return inference.health()


def _check_llm():
    from hameeda.ai.router import router
    return router.health_snapshot()


@never_cache
@require_GET
def readyz(request):
    checks, ok = {}, True
    for name, fn, critical in (("db", _check_db, True), ("redis", _check_redis, True),
                               ("inference", _check_inference, False), ("llm", _check_llm, False)):
        try:
            checks[name] = {"ok": True, "detail": fn()}
        except Exception as exc:
            _log.debug("suppressed %s", "error", exc_info=True)
            checks[name] = {"ok": False, "error": str(exc)[:200]}
            ok = ok and not critical
    checks["breakers"] = [b.snapshot() for b in all_breakers()]
    return JsonResponse({"status": "ready" if ok else "degraded", "checks": checks}, status=200 if ok else 503)


@never_cache
@require_GET
def metrics_view(request):
    token = getattr(settings, "METRICS_TOKEN", "")
    auth = request.META.get("HTTP_AUTHORIZATION", "")
    if not token or not constant_time_equals(auth, f"Bearer {token}"):
        return HttpResponse(status=404)
    try:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    except ImportError:
        return HttpResponse("prometheus_client not installed", status=501)
    return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)
