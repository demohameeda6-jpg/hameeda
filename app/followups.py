import logging
from datetime import timedelta

from django.utils import timezone

from .models import EmailMessage, FollowUp, InstagramMessage, WhatsAppMessage
from .text_clean import plain_text
from .utils_followup_ai import analyze_followup_need

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3

MIN_DELAY = timedelta(minutes=10)
MAX_DELAY = timedelta(days=14)
LATE_GRACE = timedelta(hours=3)
IG_WINDOW = timedelta(hours=24)
IG_SAFETY = timedelta(hours=1)
WINDOWED = ("instagram", "whatsapp")
HUMAN_SENDERS = ("agent", "owner")


def cancel_pending(conversation):
    n, _ = FollowUp.objects.filter(conversation=conversation, sent=False).delete()
    if n:
        logger.info("Cancelled %d pending follow-up(s) for conversation %s", n, conversation.id)
    try:
        from hameeda.engage.engine import stop
        stop(conversation, "activity")
    except Exception:
        logger.debug("cadence stop failed", exc_info=True)


def last_customer_message(conversation, platform):
    if platform == "email":
        return conversation.messages.filter(sender="customer").order_by("-timestamp", "-id").first()
    if platform == "whatsapp":
        return (conversation.wa_messages.exclude(sender__in=HUMAN_SENDERS).exclude(body="")
                .order_by("-timestamp", "-id").first())
    return conversation.ig_messages.exclude(sender="agent").order_by("-timestamp", "-id").first()


def schedule_followup(conversation, platform, history):
    last_in = last_customer_message(conversation, platform)
    if not last_in:
        return None

    now = timezone.now()
    latest = (last_in.timestamp + IG_WINDOW - IG_SAFETY) if platform in WINDOWED else None
    if latest and latest <= now + MIN_DELAY:
        logger.info("No time left in the 24h window for conversation %s", conversation.id)
        return None

    from .bookings import fmt_when, upcoming
    meeting = (upcoming(conversation) or [None])[0]
    if meeting and meeting.start_at <= now + MIN_DELAY:
        meeting = None
    try:
        channel = conversation.channel()
        note = (f"{fmt_when(meeting.start_at)}" + (f", {meeting.property_title}" if meeting.property_title else "")
                + (f", customer {meeting.customer_name}" if meeting.customer_name else "")) if meeting else ""
        decision = analyze_followup_need(history, platform=platform, now=now, latest_send_at=latest,
                                         user=getattr(channel, "user", None), booking_note=note)
    except Exception:
        logger.exception("Follow-up analysis failed")
        decision = {"followup": False}
    if meeting and not decision.get("followup"):
        decision = _meeting_reminder(meeting, now)
    logger.info("Follow-up decision for conversation %s: %s", conversation.id, decision)

    newest = last_customer_message(conversation, platform)
    if newest and newest.id != last_in.id:
        return None

    cancel_pending(conversation)
    if not decision.get("followup"):
        return None

    send_at = decision.get("send_at") or now + timedelta(hours=decision.get("delay_hours", 24))
    send_at = min(max(send_at, now + MIN_DELAY), now + (MAX_DELAY if not meeting else max(MAX_DELAY, meeting.start_at - now)))
    if meeting:
        send_at = min(send_at, meeting.start_at - timedelta(minutes=30))
        send_at = max(send_at, now + MIN_DELAY)
    if latest:
        send_at = min(send_at, latest)

    return FollowUp.objects.create(
        conversation=conversation,
        platform=platform,
        scheduled_for=send_at,
        message=decision.get("message") or "Just following up 🙂",
    )


def _meeting_reminder(meeting, now):
    start = timezone.localtime(meeting.start_at)
    at = start - timedelta(hours=3)
    if start.hour < 11:
        at = (start - timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)
    what = f"your visit to {meeting.property_title}" if meeting.property_title else "your visit"
    name = (meeting.customer_name or "").split(" ")[0]
    from .bookings import fmt_when
    return {"followup": True, "send_at": at, "delay_hours": 24,
            "message": f"Hi{(' ' + name) if name else ''}! Just a reminder about {what} on {fmt_when(meeting.start_at)}. See you there 🙂"}


def customer_replied_since(fu):
    conv = fu.conversation
    if fu.platform == "email":
        return EmailMessage.objects.filter(conversation=conv, sender="customer", timestamp__gt=fu.created_at).exists()
    if fu.platform == "whatsapp":
        return (WhatsAppMessage.objects.filter(conversation=conv, timestamp__gt=fu.created_at)
                .exclude(sender__in=HUMAN_SENDERS).exclude(body="").exists())
    return InstagramMessage.objects.filter(conversation=conv, timestamp__gt=fu.created_at).exclude(sender="agent").exists()


def _cannot_send_reason(fu):
    now = timezone.now()
    if getattr(fu.conversation, "ai_paused", False):
        return "Skipped: the agent took over this chat (Hameeda is paused)"
    if now - fu.scheduled_for > LATE_GRACE:
        return "Skipped: it was more than 3 hours past its scheduled time (the message would be out of date)"
    if fu.platform in WINDOWED:
        last_in = last_customer_message(fu.conversation, fu.platform)
        if last_in and now - last_in.timestamp > IG_WINDOW:
            return f"Skipped: {fu.platform.title()} only allows free-form messages within 24h of the customer's last message"
    return None


def send_followup(fu):
    from hameeda.channels import outbox
    conv = fu.conversation
    text = plain_text(fu.message) or "Just following up"
    channel = conv.channel()
    if not channel or not channel.active:
        raise RuntimeError(f"{fu.platform} channel missing or inactive")
    payload = {}
    if fu.platform == "email":
        last = conv.messages.exclude(sender="agent").order_by("-timestamp").first()
        payload = {"subject": f"Re: {last.subject}" if last and last.subject else "Just following up",
                   "in_reply_to": getattr(last, "message_id", "") or "", "thread_id": getattr(last, "thread_id", "") or ""}
    out = outbox.enqueue(conv, text, origin="followup", payload=payload, dedupe_key=f"followup:{fu.pk}", priority=4)
    if out is None:
        raise RuntimeError("follow-up could not be queued")


def run_due_followups():
    sent = failed = skipped = 0
    due = FollowUp.objects.filter(
        sent=False, attempts__lt=MAX_ATTEMPTS, scheduled_for__lte=timezone.now()
    ).select_related("conversation")

    from hameeda.engage import timing
    if timing.is_quiet(timezone.now()):
        return 0, 0, 0
    for fu in due:
        from hameeda.ai.models import CustomerProfile
        if CustomerProfile.objects.filter(conversation=fu.conversation, opted_out=True).exists():
            fu.delete()
            skipped += 1
            continue
        if customer_replied_since(fu):
            fu.delete()
            skipped += 1
            continue
        reason = _cannot_send_reason(fu)
        if reason:
            fu.attempts = MAX_ATTEMPTS
            fu.last_error = reason
            fu.save(update_fields=["attempts", "last_error"])
            logger.warning("Follow-up %s skipped: %s", fu.id, reason)
            failed += 1
            continue
        try:
            send_followup(fu)
        except Exception as exc:
            fu.attempts += 1
            fu.last_error = str(exc)[:1000]
            fu.save(update_fields=["attempts", "last_error"])
            logger.error("Follow-up %s failed (attempt %d/%d): %s", fu.id, fu.attempts, MAX_ATTEMPTS, exc)
            failed += 1
        else:
            fu.sent = True
            fu.save(update_fields=["sent"])
            logger.info("Follow-up %s sent (%s, conversation %s)", fu.id, fu.platform, fu.conversation_id)
            sent += 1
    return sent, failed, skipped