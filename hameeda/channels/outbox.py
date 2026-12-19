import logging
import random
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from hameeda.core import ratelimit
from hameeda.core.observability import metrics

from .models import OutboundMessage
from .registry import account_ref, adapter
from .store import message_model

logger = logging.getLogger(__name__)

BACKOFF = (5, 20, 60, 180, 600, 1800)


def enqueue(conv, text, *, origin="ai", kind="text", payload=None, dedupe_key, recipient=None, priority=5,
            expires_in=None, dispatch=True):
    payload = dict(payload or {})
    if kind in ("text", "email") and text is not None:
        payload["text"] = text
    try:
        with transaction.atomic():
            out = OutboundMessage.objects.create(
                channel=conv.platform, account_ref=account_ref(conv), conversation=conv,
                recipient=recipient or _recipient(conv), kind=kind, origin=origin, payload=payload, priority=priority,
                dedupe_key=dedupe_key[:160],
                expires_at=(timezone.now() + expires_in) if expires_in else None,
            )
            if dispatch:
                transaction.on_commit(lambda: _queue(out.pk, priority))
    except IntegrityError:
        logger.info("outbound %s already queued", dedupe_key)
        return OutboundMessage.objects.filter(dedupe_key=dedupe_key[:160]).first()
    metrics.outbox.labels(conv.platform, "queued").inc()
    return out


def _recipient(conv):
    if conv.platform == "email":
        import re
        m = re.search(r"<([^>]+)>", conv.sender or "")
        return (m.group(1) if m else conv.sender).strip().lower()
    return conv.sender


def _queue(out_id, priority=5):
    from .tasks import dispatch_outbound
    dispatch_outbound.apply_async(args=[out_id], priority=max(0, min(9, 9 - priority)))


def _claim(out_id):
    with transaction.atomic():
        out = OutboundMessage.objects.select_for_update(skip_locked=True).filter(pk=out_id).first()
        if out is None or out.status not in (OutboundMessage.QUEUED,):
            return None
        if out.next_attempt_at > timezone.now() + timedelta(seconds=1):
            return None
        out.status = OutboundMessage.SENDING
        out.attempts += 1
        out.save(update_fields=["status", "attempts"])
        return out


def _record_legacy(out, external_id):
    if out.conversation is None:
        return
    text = (out.payload or {}).get("text") or (out.payload or {}).get("display_text") or ""
    Model = message_model(out.channel)
    if out.legacy_model and out.legacy_id:
        Model.objects.filter(pk=out.legacy_id).update(external_id=external_id or None)
        return
    extra = {}
    if out.channel == "email":
        extra["subject"] = (out.payload or {}).get("subject", "")[:500]
    sender = "agent" if out.origin in ("ai", "followup", "system") else "owner"
    kwargs = {"conversation": out.conversation, "sender": sender, "replied": True, **extra}
    if sender == "owner":
        kwargs.update(body="", reply_body=text)
    else:
        kwargs.update(body=text)
    if external_id and out.channel != "email" and not Model.objects.filter(external_id=external_id).exists():
        kwargs["external_id"] = external_id
    try:
        with transaction.atomic():
            row = Model.objects.create(**kwargs)
    except IntegrityError:
        kwargs.pop("external_id", None)
        row = Model.objects.create(**kwargs)
    OutboundMessage.objects.filter(pk=out.pk).update(legacy_model=Model.__name__, legacy_id=row.pk)


def dispatch(out_id) -> str:
    out = _claim(out_id)
    if out is None:
        return "not_claimed"
    ad = adapter(out.channel)
    if out.expires_at and out.expires_at < timezone.now():
        OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.EXPIRED, last_error="expired before send")
        metrics.outbox.labels(out.channel, "expired").inc()
        return "expired"
    if out.conversation is not None and out.kind in ("text", "interactive", "media") and out.origin != "alert":
        if not ad.can_send_freeform(out.conversation, human=out.origin == "manual"):
            OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.FAILED, error_code="window_closed",
                                                             last_error="customer service window closed")
            metrics.outbox.labels(out.channel, "window_closed").inc()
            return "window_closed"
    bucket = f"send:{out.channel}:{out.account_ref}"
    if not ratelimit.wait_for_token(bucket, ad.rate_per_sec, ad.burst, max_wait_s=5):
        _retry(out, "local rate limit", 3)
        return "throttled"
    texts = ad.split((out.payload or {}).get("text", "")) if out.kind == "text" else [None]
    result = None
    external_ids = []
    for i, part in enumerate(texts):
        if part is not None and len(texts) > 1:
            out.payload = {**out.payload, "text": part}
        result = ad.send(out)
        if not result.ok:
            break
        external_ids.append(result.external_id)
        if i + 1 < len(texts):
            ratelimit.wait_for_token(bucket, ad.rate_per_sec, ad.burst, max_wait_s=5)
    if result is not None and result.ok:
        now = timezone.now()
        OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.SENT, sent_at=now,
                                                         external_id=external_ids[0] if external_ids else "", last_error="")
        out.payload = OutboundMessage.objects.get(pk=out.pk).payload
        _record_legacy(out, external_ids[0] if external_ids else "")
        metrics.outbox.labels(out.channel, "sent").inc()
        metrics.outbox_lag.labels(out.channel).observe((now - out.created_at).total_seconds())
        return "sent"
    err = result.error if result else "unknown"
    if result is not None and (result.permanent or not result.retryable):
        OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.FAILED, last_error=err[:1000],
                                                         error_code=result.error_code[:40])
        metrics.outbox.labels(out.channel, "failed").inc()
        logger.warning("outbound %s failed permanently: %s", out.pk, err)
        _on_permanent_failure(out, result)
        return "failed"
    _retry(out, err, result.retry_after_s if result else 0, code=getattr(result, "error_code", ""))
    return "retry"


def _retry(out, err, retry_after=0, code=""):
    if out.attempts >= out.max_attempts:
        OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.FAILED, last_error=f"gave up: {err}"[:1000],
                                                         error_code=code[:40])
        metrics.outbox.labels(out.channel, "gave_up").inc()
        return
    base = BACKOFF[min(out.attempts - 1, len(BACKOFF) - 1)]
    delay = max(retry_after, base) * random.uniform(0.8, 1.3)
    nxt = timezone.now() + timedelta(seconds=delay)
    OutboundMessage.objects.filter(pk=out.pk).update(status=OutboundMessage.QUEUED, next_attempt_at=nxt,
                                                     last_error=str(err)[:1000], error_code=code[:40])
    from .tasks import dispatch_outbound
    dispatch_outbound.apply_async(args=[out.pk], countdown=delay)
    metrics.outbox.labels(out.channel, "retry").inc()


def _on_permanent_failure(out, result):
    if result.error_code in ("auth", "190"):
        from hameeda.core.audit import record
        record("channel.auth_failed", actor_kind="system", channel=out.channel, account=out.account_ref)


def requeue_stuck(older_than_s=300) -> int:
    cutoff = timezone.now() - timedelta(seconds=older_than_s)
    stuck = OutboundMessage.objects.filter(status=OutboundMessage.SENDING, created_at__lt=cutoff)
    n = 0
    for out in stuck[:500]:
        if OutboundMessage.objects.filter(pk=out.pk, status=OutboundMessage.SENDING).update(status=OutboundMessage.QUEUED,
                                                                                         next_attempt_at=timezone.now()):
            _queue(out.pk)
            n += 1
    due = OutboundMessage.objects.filter(status=OutboundMessage.QUEUED, next_attempt_at__lte=cutoff).values_list("pk", flat=True)[:500]
    for pk in due:
        _queue(pk)
        n += 1
    return n
