import logging

from celery import shared_task

from hameeda.core.redis_client import get_redis

_log = logging.getLogger(__name__)


@shared_task(name="heng.run_due", queue="scheduled", time_limit=600, soft_time_limit=560)
def run_due():
    from .engine import run_due as run
    lock = get_redis().lock("heng:run_due", timeout=590, blocking_timeout=0)
    if not lock.acquire(blocking=False):
        return "busy"
    try:
        return run()
    finally:
        try:
            lock.release()
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass


@shared_task(name="heng.listing_alerts", queue="scheduled", acks_late=True, time_limit=900, soft_time_limit=880)
def listing_alerts(property_id: int):
    from app.models import Property

    from .alerts import run
    prop = Property.objects.select_related("owner").filter(pk=property_id).first()
    if prop is None:
        return "missing"
    return run(prop)
