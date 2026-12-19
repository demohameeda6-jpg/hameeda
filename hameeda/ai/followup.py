import logging
from datetime import timedelta

from django.utils import timezone

from .guardrails import output_guard
from .prompts.tasks import FOLLOWUP_SCHEMA, FOLLOWUP_SYSTEM
from .router import RoutingContext, router
from .types import AllProvidersFailed

logger = logging.getLogger(__name__)

MIN_HOURS, MAX_HOURS = 4, 72


def transcript(history, limit=20):
    return "\n".join(f"{m['role'].upper()}: {str(m['content'])[:400]}" for m in history[-limit:])


def analyze(history, platform="email", now=None, latest_send_at=None, user=None, booking_note="", conversation=None):
    now = now or timezone.now()
    if not history or history[-1]["role"] != "assistant":
        return None
    if conversation is not None:
        from .models import CustomerProfile
        if CustomerProfile.objects.filter(conversation=conversation, opted_out=True).exists():
            return None
    ctx = RoutingContext(user_id=getattr(user, "pk", None), conversation_id=getattr(conversation, "pk", None))
    payload = f"Channel: {platform}\nNow: {timezone.localtime(now):%A %d %B %Y %H:%M}\n"
    if booking_note:
        payload += f"Bookings: {booking_note}\n"
    payload += "\nChat:\n" + transcript(history)
    try:
        data, _ = router.complete_json("followup", FOLLOWUP_SYSTEM, payload, FOLLOWUP_SCHEMA, ctx=ctx, max_tokens=220,
                                       temperature=0.2)
    except (AllProvidersFailed, ValueError) as exc:
        logger.info("follow-up analysis unavailable: %s", exc)
        return None
    if not isinstance(data, dict) or not data.get("should_follow_up"):
        return None
    message = output_guard.strip_markdown(str(data.get("message") or "").strip())[0][:600]
    if not message:
        return None
    try:
        hours = float(data.get("send_after_hours") or 24)
    except (TypeError, ValueError):
        hours = 24.0
    hours = max(MIN_HOURS, min(MAX_HOURS, hours))
    send_at = now + timedelta(hours=hours)
    if latest_send_at and send_at > latest_send_at:
        send_at = latest_send_at
    if send_at <= now + timedelta(minutes=30):
        return None
    return {"send_at": send_at, "message": message, "reason": str(data.get("reason") or "")[:200]}
