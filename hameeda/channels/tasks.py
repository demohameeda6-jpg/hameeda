import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from hameeda.core.observability import metrics, set_request_id

from .models import WebhookEvent

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


@shared_task(name="hch.process_webhook_event", queue="webhooks", acks_late=True, bind=True, max_retries=5)
def process_webhook_event(self, event_id: int):
    set_request_id(f"whe-{event_id}")
    with transaction.atomic():
        ev = WebhookEvent.objects.select_for_update(skip_locked=True).filter(pk=event_id).first()
        if ev is None or ev.status in (WebhookEvent.DONE, WebhookEvent.IGNORED):
            return "skip"
        ev.status = WebhookEvent.PROCESSING
        ev.attempts += 1
        ev.save(update_fields=["status", "attempts"])
    try:
        if ev.channel == "whatsapp":
            from .whatsapp.pipeline import handle_payload
        elif ev.channel == "instagram":
            from .instagram.pipeline import handle_payload
        else:
            raise ValueError(f"no pipeline for {ev.channel}")
        handle_payload(ev.payload or {})
    except Exception as exc:
        WebhookEvent.objects.filter(pk=ev.pk).update(status=WebhookEvent.FAILED, error=repr(exc)[:2000])
        metrics.tasks.labels("process_webhook_event", "error").inc()
        raise self.retry(exc=exc, countdown=min(600, 5 * (2 ** self.request.retries)))
    WebhookEvent.objects.filter(pk=ev.pk).update(status=WebhookEvent.DONE, processed_at=timezone.now(), error="")
    metrics.tasks.labels("process_webhook_event", "ok").inc()
    return "done"


@shared_task(name="hch.reply_turn", queue="ai", acks_late=True, bind=True, max_retries=4, time_limit=240, soft_time_limit=200)
def reply_turn(self, conv_id: int, message_id: int):
    from hameeda.ai.pipeline.context import AIReplyError

    from .turn import Busy, run
    set_request_id(f"turn-{conv_id}-{message_id}")
    try:
        outcome = run(conv_id, message_id)
    except Busy:
        raise self.retry(countdown=3)
    except AIReplyError as exc:
        metrics.tasks.labels("reply_turn", "ai_error").inc()
        logger.error("reply failed for conversation %s: %s", conv_id, exc)
        if self.request.retries >= self.max_retries:
            _escalate(conv_id, message_id, str(exc))
            return "escalated"
        raise self.retry(exc=exc, countdown=10 * (2 ** self.request.retries))
    metrics.tasks.labels("reply_turn", outcome).inc()
    return outcome


def _escalate(conv_id, message_id, err):
    from app import handover as ho
    from app.models import Conversation
    conv = Conversation.objects.filter(pk=conv_id).first()
    if conv:
        ho.open_handover(conv, "cant_answer", summary="The assistant could not reply (AI unavailable). Please answer personally.")


@shared_task(name="hch.process_media", queue="ai", acks_late=True, time_limit=240, soft_time_limit=220)
def process_media(conv_id: int, message_id: int, media: dict):
    from .media_pipeline import process
    set_request_id(f"media-{conv_id}-{message_id}")
    return process(conv_id, message_id, media)


@shared_task(name="hch.handle_instagram_comment", queue="ai", acks_late=True, time_limit=120, soft_time_limit=110)
def handle_instagram_comment(account_id: int, data: dict):
    from app.models import InstagramChannel

    from .base import InboundEvent
    from .instagram.comments import handle
    account = InstagramChannel.objects.filter(pk=account_id, active=True).first()
    if account is None:
        return "inactive"
    ev = InboundEvent(kind="comment", account=account, sender=str(data.get("from", "")), profile_name=data.get("username", ""),
                      text=data.get("text", ""), external_id=str(data.get("id", "")), reply_to=str(data.get("media_id", "")))
    return handle(ev)


@shared_task(name="hch.dispatch_outbound", queue="outbound", acks_late=True, time_limit=90, soft_time_limit=80)
def dispatch_outbound(out_id: int):
    from .outbox import dispatch
    return dispatch(out_id)


@shared_task(name="hch.sweep_outbox", queue="maintenance")
def sweep_outbox():
    from .outbox import requeue_stuck
    return requeue_stuck()


@shared_task(name="hch.replay_failed_webhooks", queue="maintenance")
def replay_failed_webhooks(max_age_hours: int = 24):
    cutoff = timezone.now() - timedelta(hours=max_age_hours)
    ids = list(WebhookEvent.objects.filter(status__in=(WebhookEvent.FAILED, WebhookEvent.RECEIVED), received_at__gte=cutoff,
                                           received_at__lte=timezone.now() - timedelta(minutes=2), attempts__lt=8)
               .values_list("pk", flat=True)[:500])
    for pk in ids:
        process_webhook_event.delay(pk)
    return len(ids)


@shared_task(name="hch.purge_webhooks", queue="maintenance")
def purge_webhooks(days: int = 14):
    n, _ = WebhookEvent.objects.filter(status__in=(WebhookEvent.DONE, WebhookEvent.IGNORED),
                                       received_at__lt=timezone.now() - timedelta(days=days)).delete()
    return n


@shared_task(name="hch.gmail_sync_channel", queue="webhooks", acks_late=True, time_limit=300)
def gmail_sync_channel(channel_id: int):
    from app.models import EmailChannel
    from app.utils_gmail_fetch import GmailAuthError
    from hameeda.core.redis_client import get_redis

    from .email.pipeline import sync_channel
    channel = EmailChannel.objects.filter(pk=channel_id, active=True, provider="gmail_api").first()
    if channel is None:
        return "inactive"
    lock = get_redis().lock(f"gmail-sync:{channel_id}", timeout=280, blocking_timeout=0)
    if not lock.acquire(blocking=False):
        return "busy"
    try:
        return sync_channel(channel)
    except GmailAuthError as exc:
        logger.error("Gmail channel %s needs reconnecting: %s", channel_id, exc)
        return "auth_error"
    finally:
        try:
            lock.release()
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass


@shared_task(name="hch.gmail_sync_for_address", queue="webhooks")
def gmail_sync_for_address(address: str, history_id: str = ""):
    from app.models import EmailChannel
    ids = list(EmailChannel.objects.filter(email__iexact=address, active=True, provider="gmail_api").values_list("pk", flat=True))
    for pk in ids:
        gmail_sync_channel.delay(pk)
    return len(ids)


@shared_task(name="hch.gmail_poll_all", queue="scheduled")
def gmail_poll_all():
    from app.models import EmailChannel

    from .models import GmailWatch
    now = timezone.now()
    watched = set(GmailWatch.objects.filter(expiration__gt=now, last_sync_at__gte=now - timedelta(minutes=10))
                  .values_list("email_channel_id", flat=True))
    n = 0
    for pk in EmailChannel.objects.filter(active=True, provider="gmail_api").values_list("pk", flat=True):
        if pk in watched and now.minute % 5:
            continue
        gmail_sync_channel.delay(pk)
        n += 1
    return n


@shared_task(name="hch.gmail_renew_watches", queue="scheduled")
def gmail_renew_watches():
    from app.models import EmailChannel

    from .email.gmail import start_watch, topic
    if not topic():
        return "no topic"
    soon = timezone.now() + timedelta(days=2)
    renewed = 0
    for ch in EmailChannel.objects.filter(active=True, provider="gmail_api").select_related("gmail_watch"):
        w = getattr(ch, "gmail_watch", None)
        if w is None or not w.expiration or w.expiration < soon:
            try:
                start_watch(ch)
                renewed += 1
            except Exception as exc:
                logger.warning("watch renew failed for %s: %s", ch.pk, exc)
    return renewed


@shared_task(name="hch.sync_whatsapp_templates", queue="scheduled")
def sync_whatsapp_templates():
    from app.models import WhatsAppChannel

    from .whatsapp.templates import sync
    return sum(sync(ch) for ch in WhatsAppChannel.objects.filter(active=True))


@shared_task(name="hch.queue_depths", queue="maintenance")
def queue_depths():
    from hameeda.core.redis_client import get_redis
    r = get_redis()
    out = {}
    for q in ("webhooks", "ai", "outbound", "ai_batch", "scheduled", "maintenance", "celery"):
        try:
            n = r.llen(q)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            n = -1
        metrics.queue_depth.labels(q).set(n)
        out[q] = n
    return out
