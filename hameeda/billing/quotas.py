import logging
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from hameeda.core.redis_client import get_redis

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

DEFAULT_LIMITS = {"ai_replies": 300, "cloud_tokens": 0, "channels": 1, "properties": 50, "seats": 1}


class QuotaExceeded(Exception):
    def __init__(self, what, used, limit):
        super().__init__(f"{what}: {used}/{limit}")
        self.what, self.used, self.limit = what, used, limit


def period_key(dt=None):
    return (dt or timezone.now()).strftime("%Y-%m")


def limits_for(org) -> dict:
    if org is None:
        return dict(DEFAULT_LIMITS)
    key = f"plan_limits:{org.pk}"
    data = cache.get(key)
    if data is not None:
        return data
    from .models import Subscription
    sub = Subscription.objects.select_related("plan").filter(org=org).first()
    if sub is None or not sub.is_usable:
        data = dict(DEFAULT_LIMITS)
        if sub is not None and not sub.is_usable:
            data["ai_replies"] = 0
    else:
        p = sub.plan
        data = {"ai_replies": p.ai_replies_per_month, "cloud_tokens": p.cloud_tokens_per_month, "channels": p.max_channels,
                "properties": p.max_properties, "seats": p.max_seats}
    overrides = (org.ai_settings or {}).get("limits") or {}
    data.update({k: int(v) for k, v in overrides.items() if k in data})
    cache.set(key, data, 120)
    return data


def _counter(org_id, what):
    return f"usage:{period_key()}:{org_id}:{what}"


def _incr(org_id, what, n=1):
    try:
        r = get_redis()
        k = _counter(org_id, what)
        v = r.incrby(k, n)
        if v == n:
            r.expire(k, 40 * 86400)
        return int(v)
    except Exception:
        logger.warning("usage counter unavailable")
        return None


def _get(org_id, what):
    try:
        return int(get_redis().get(_counter(org_id, what)) or 0)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return 0


def _flush(org, **fields):
    from .models import UsagePeriod
    obj, _ = UsagePeriod.objects.get_or_create(org=org, period=period_key())
    UsagePeriod.objects.filter(pk=obj.pk).update(**{k: F(k) + v for k, v in fields.items()})


def consume_reply(user):
    if getattr(settings, "BILLING_ENFORCE", False) is False:
        org = _org(user)
        if org is not None:
            _incr(org.pk, "ai_replies")
            _flush(org, ai_replies=1)
        return
    org = _org(user)
    if org is None:
        return
    limit = limits_for(org)["ai_replies"]
    if limit <= 0:
        raise QuotaExceeded("ai_replies", 0, 0)
    used = _incr(org.pk, "ai_replies")
    if used is not None and used > limit:
        get_redis().decr(_counter(org.pk, "ai_replies"))
        raise QuotaExceeded("ai_replies", used - 1, limit)
    _flush(org, ai_replies=1)


def _org(user):
    from hameeda.core.tenancy import org_for_user
    try:
        return org_for_user(user)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return None


def cloud_ai_allowed(org) -> bool:
    if not getattr(settings, "BILLING_ENFORCE", False):
        return True
    limit = limits_for(org)["cloud_tokens"]
    if limit <= 0:
        return getattr(settings, "AI_CLOUD_FALLBACK_FREE", True)
    return _get(org.pk, "cloud_tokens") < limit


def meter_tokens(org, spec, prompt_tokens, completion_tokens):
    total = int(prompt_tokens) + int(completion_tokens)
    if spec.is_local:
        _flush(org, local_prompt_tokens=prompt_tokens, local_completion_tokens=completion_tokens)
        return
    _incr(org.pk, "cloud_tokens", total)
    cost = Decimal(str(round(prompt_tokens / 1000 * spec.cost_in_per_1k + completion_tokens / 1000 * spec.cost_out_per_1k, 6)))
    _flush(org, cloud_prompt_tokens=prompt_tokens, cloud_completion_tokens=completion_tokens, cloud_cost_usd=cost)


def check_limit(org, what: str, current: int):
    limit = limits_for(org).get(what)
    if limit is not None and getattr(settings, "BILLING_ENFORCE", False) and current >= limit:
        raise QuotaExceeded(what, current, limit)


def usage_snapshot(org) -> dict:
    from .models import UsagePeriod
    row = UsagePeriod.objects.filter(org=org, period=period_key()).first()
    lim = limits_for(org)
    return {
        "period": period_key(),
        "ai_replies": {"used": getattr(row, "ai_replies", 0), "limit": lim["ai_replies"]},
        "cloud_tokens": {"used": (row.cloud_prompt_tokens + row.cloud_completion_tokens) if row else 0, "limit": lim["cloud_tokens"]},
        "local_tokens": (row.local_prompt_tokens + row.local_completion_tokens) if row else 0,
        "cloud_cost_usd": float(row.cloud_cost_usd) if row else 0.0,
    }
