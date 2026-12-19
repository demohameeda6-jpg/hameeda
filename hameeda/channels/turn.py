import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from app import handover as ho
from hameeda.ai.pipeline.context import AIReplyError
from hameeda.ai.service import generate
from hameeda.core.observability import metrics
from hameeda.core.redis_client import get_redis

from . import debounce, outbox, store
from .registry import adapter

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


class Busy(Exception):
    pass


def _history(conv):
    from app.classify_AI import build_history
    return build_history(conv.message_qs(), getattr(settings, "AI_HISTORY_LIMIT", 40))


def _lock(conv_id):
    r = get_redis()
    return r.lock(f"turn:{conv_id}", timeout=180, blocking_timeout=0)


def _email_payload(conv, incoming):
    subject = (getattr(incoming, "subject", "") or "").strip() or "your enquiry"
    reply_subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    return {"subject": reply_subject[:500], "in_reply_to": getattr(incoming, "message_id", "") or "",
            "references": getattr(incoming, "message_id", "") or "", "thread_id": getattr(incoming, "thread_id", "") or ""}


def run(conv_id: int, message_id: int) -> str:
    from app.models import Conversation
    conv = Conversation.objects.select_related(
        "whatsapp_channel__user", "instagram_channel__user", "email_channel__user").filter(pk=conv_id).first()
    if conv is None:
        return "missing_conversation"
    account = conv.channel()
    if account is None or not account.active:
        return "channel_inactive"
    Model = store.message_model(conv.platform)
    incoming = Model.objects.filter(pk=message_id, conversation=conv).first()
    if incoming is None:
        return "missing_message"
    if not debounce.is_latest(conv.pk, incoming.pk) or store.newer_customer_message_exists(conv, incoming.pk):
        return "superseded"
    lock = _lock(conv.pk)
    try:
        got = lock.acquire(blocking=False)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        got = True
        lock = None
    if not got:
        raise Busy(conv.pk)
    try:
        return _run_locked(conv, account, incoming, Model)
    finally:
        if lock is not None:
            try:
                lock.release()
            except Exception:
                _log.debug("suppressed %s", "error", exc_info=True)
                pass


def flood_check(conv):
    from hameeda.core import ratelimit
    per_hour = getattr(settings, "AI_REPLIES_PER_CONVERSATION_HOUR", 40)
    per_day = getattr(settings, "AI_REPLIES_PER_CONVERSATION_DAY", 150)
    try:
        hour = ratelimit.hit(f"flood:conv:{conv.pk}:h", per_hour, 3600)
        day = ratelimit.hit(f"flood:conv:{conv.pk}:d", per_day, 86400)
    except Exception:
        logger.warning("flood limiter unavailable", exc_info=True)
        return None
    if not day.allowed:
        return "day"
    if not hour.allowed:
        return "hour"
    return None


def _run_locked(conv, account, incoming, Model):
    if not Model.objects.filter(pk=incoming.pk, replied=False).update(replied=True):
        return "already_handled"
    try:
        if ho.ai_paused_for(conv, incoming):
            if ho.is_human_request(incoming.body or ""):
                ho.open_handover(conv, "human", trigger=incoming.body)
            return "handed_over"
        flood = flood_check(conv)
        if flood:
            metrics.pipeline_outcomes.labels(conv.platform, f"flood_{flood}").inc()
            if get_redis().set(f"flood:alerted:{conv.pk}", "1", nx=True, ex=86400):
                logger.warning("conversation %s hit the %s AI reply limit", conv.pk, flood)
                ho.open_handover(conv, "cant_answer", trigger=incoming.body,
                                 summary=f"This chat sent an unusual number of messages, so automatic replies are paused for the {flood}. "
                                         "Please check whether it is a real customer.")
            return f"flood_{flood}"
        minutes = getattr(settings, "WHATSAPP_HUMAN_TAKEOVER_MINUTES", 30)
        if conv.platform in ("whatsapp", "instagram") and minutes and \
                store.owner_replied_since(conv, timezone.now() - timedelta(minutes=minutes)):
            return "human_active"
        from hameeda.billing.quotas import QuotaExceeded, consume_reply
        try:
            consume_reply(account.user)
        except QuotaExceeded as exc:
            logger.warning("reply quota exhausted for user %s: %s", account.user.pk, exc)
            ho.open_handover(conv, "cant_answer", summary="Monthly AI reply limit reached; please reply personally.",
                             trigger=incoming.body)
            return "quota_exceeded"
        ad = adapter(conv.platform)
        try:
            ad.before_reply(conv, incoming)
        except Exception:
            logger.debug("before_reply hook failed", exc_info=True)
        result = generate(_history(conv), account.user, platform=conv.platform,
                          customer_name=conv.sender_username or None, conversation=conv)
        if result.skip or not result.text:
            metrics.pipeline_outcomes.labels(conv.platform, "no_reply").inc()
            return result.outcome or "no_reply"
        if store.newer_customer_message_exists(conv, incoming.pk):
            Model.objects.filter(pk=incoming.pk).update(replied=True)
            return "superseded_after_generation"
        payload = _email_payload(conv, incoming) if conv.platform == "email" else {}
        if conv.platform == "whatsapp" and incoming.external_id and getattr(settings, "WHATSAPP_QUOTE_REPLIES", False):
            payload["reply_to"] = incoming.external_id
        outbox.enqueue(conv, result.text, origin="ai", kind="text", payload=payload,
                       dedupe_key=f"reply:{conv.platform}:{incoming.pk}", priority=8, expires_in=timedelta(hours=6))
        Model.objects.filter(pk=incoming.pk).update(reply_body=result.text)
        if result.card_ids:
            try:
                from .cards import send as send_cards
                send_cards(conv, result.card_ids, f"{conv.platform}:{incoming.pk}", result.stage)
            except Exception:
                logger.warning("listing cards not sent", exc_info=True)
        from app.followups import schedule_followup
        if not type(conv).objects.filter(pk=conv.pk, ai_paused=True).exists():
            try:
                schedule_followup(conv, conv.platform, _history(conv) + [{"role": "assistant", "content": result.text}])
            except Exception:
                logger.warning("follow-up planning failed", exc_info=True)
            try:
                from hameeda.engage.engine import enroll
                enroll(conv)
            except Exception:
                logger.warning("cadence enrollment failed", exc_info=True)
        return result.outcome
    except AIReplyError:
        Model.objects.filter(pk=incoming.pk).update(replied=False)
        raise
    except Exception:
        Model.objects.filter(pk=incoming.pk).update(replied=False)
        raise
