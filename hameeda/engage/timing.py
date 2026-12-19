from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone


def quiet_hours():
    return tuple(getattr(settings, "QUIET_HOURS", (21, 9)))


def is_quiet(dt) -> bool:
    start, end = quiet_hours()
    h = timezone.localtime(dt).hour
    return h >= start or h < end if start > end else start <= h < end


def _clamp(h):
    return max(0, min(23, int(h)))


def best_hour(profile, default=11):
    default = _clamp(default)
    if profile is None:
        return default
    from hameeda.ai.crm import best_send_hour
    return _clamp(best_send_hour(profile, default, quiet_hours()))


def place(dt, profile=None, snap=False):
    local = timezone.localtime(dt)
    if snap:
        hour = best_hour(profile)
        candidate = local.replace(hour=hour, minute=7, second=0, microsecond=0)
        if candidate < local - timedelta(hours=3):
            candidate += timedelta(days=1)
        local = candidate
    if is_quiet(local):
        start, end = quiet_hours()
        hour = best_hour(profile, default=(end + 2) % 24)
        target = local.replace(hour=hour, minute=7, second=0, microsecond=0)
        if target <= local:
            target += timedelta(days=1)
        if not is_quiet(target) or all(is_quiet(target.replace(hour=h)) for h in range(24)):
            return target
        for step in range(1, 25):
            cand = local + timedelta(hours=step)
            if not is_quiet(cand):
                return cand.replace(minute=7, second=0, microsecond=0)
        local = target
    return local


def next_allowed(now=None, profile=None):
    now = now or timezone.now()
    return place(now, profile) if is_quiet(now) else now


def from_naive(d: datetime):
    return timezone.make_aware(d, timezone.get_current_timezone()) if timezone.is_naive(d) else d
