import logging

from django.conf import settings

from hameeda.core.observability import metrics

from .. import debounce, store
from ..models import DeliveryEvent, OutboundMessage
from .parser import parse_change

logger = logging.getLogger(__name__)


def _account(value, waba_id):
    from app.models import WhatsAppChannel
    pid = str(((value or {}).get("metadata") or {}).get("phone_number_id", ""))
    qs = WhatsAppChannel.objects.filter(active=True)
    return qs.filter(phone_number_id=pid).first() if pid else qs.filter(waba_id=waba_id).first()


def _own(account):
    return (account.display_phone_number or "").lstrip("+").replace(" ", "").replace("-", "")


def handle_payload(data: dict):
    for entry in data.get("entry", []):
        waba_id = str(entry.get("id", ""))
        for change in entry.get("changes", []):
            field, value = change.get("field"), change.get("value") or {}
            try:
                if field == "account_update":
                    _account_update(waba_id, value)
                    continue
                account = _account(value, waba_id)
                if account is None:
                    metrics.webhooks.labels("whatsapp", field or "?", "unknown_account").inc()
                    continue
                for ev in parse_change(field, value, account, _own(account)):
                    _dispatch(ev)
                    metrics.webhooks.labels("whatsapp", ev.kind, "ok").inc()
            except Exception:
                metrics.webhooks.labels("whatsapp", field or "?", "error").inc()
                logger.exception("WhatsApp change %s failed", field)
                raise


def _dispatch(ev):
    {"message": on_message, "status": on_status, "echo": on_echo, "history": on_history,
     "template_status": on_template_status, "contacts_sync": lambda e: None}.get(ev.kind, lambda e: None)(ev)


def on_message(ev):
    from app.agent_alerts import is_agent_number
    from app.followups import cancel_pending
    account = ev.account
    if is_agent_number(account, ev.sender):
        _agent_command(account, ev)
        return
    if ev.payload:
        from ..actions import resolve
        translated = resolve(account.user, ev.payload)
        if translated:
            ev.text = translated
            ev.answerable = True
    conv, _ = store.get_or_create_conversation("whatsapp", account, ev.sender, ev.profile_name)
    row = store.save_inbound(conv, "whatsapp", ev.sender, ev.text, ev.external_id, ev.timestamp)
    if row is None:
        return
    from hameeda.engage.engine import stop as stop_cadence
    stop_cadence(conv, "customer_replied")
    if ev.location:
        from ..models import InboundLocation
        InboundLocation.objects.create(conversation=conv, message_id=row.pk, latitude=ev.location["lat"],
                                       longitude=ev.location["lng"], name=ev.location.get("name", ""),
                                       address=ev.location.get("address", ""))
    cancel_pending(conv)
    if ev.media:
        from ..tasks import process_media
        for m in ev.media[:1]:
            process_media.delay(conv.pk, row.pk, m)
        return
    if ev.answerable:
        debounce.schedule(conv.pk, row.pk, "whatsapp")


def _agent_command(account, ev):
    text = (ev.text or "").strip().lower()
    logger.info("message from the agent's own alert number (command=%s)", text[:20])
    verb, _, ref = text.partition(" ")
    if verb not in ("resume", "pause") or not ref.strip().isdigit():
        return
    from django.db.models import Q

    from app import handover as ho
    from app.models import Conversation
    owner = account.user
    conv = Conversation.objects.filter(
        Q(whatsapp_channel__user=owner) | Q(instagram_channel__user=owner) | Q(email_channel__user=owner),
        pk=int(ref.strip())).first()
    if conv:
        (ho.resume if verb == "resume" else ho.pause)(conv)


def on_echo(ev):
    from app.followups import cancel_pending
    if not ev.recipient:
        return
    if OutboundMessage.objects.filter(channel="whatsapp", external_id=ev.external_id).exists():
        return
    conv, _ = store.get_or_create_conversation("whatsapp", ev.account, ev.recipient)
    if store.save_outbound(conv, ev.text, ev.external_id, sender="owner") is not None:
        cancel_pending(conv)
        OutboundMessage.objects.filter(conversation=conv, status=OutboundMessage.QUEUED, origin__in=("ai", "followup")).update(
            status=OutboundMessage.CANCELLED, last_error="owner replied from the WhatsApp Business app")


STATUS_ORDER = {"sent": 1, "delivered": 2, "read": 3, "failed": 9}


def on_status(ev):
    from django.utils import timezone
    out = OutboundMessage.objects.filter(channel="whatsapp", external_id=ev.external_id).first()
    DeliveryEvent.objects.get_or_create(channel="whatsapp", external_id=ev.external_id, status=ev.status,
                                        defaults={"outbound": out, "error_code": ev.error_code, "error_title": ev.error_title[:255],
                                                  "occurred_at": ev.timestamp or timezone.now()})
    if out is None:
        return
    cur = STATUS_ORDER.get(out.status, 0)
    new = STATUS_ORDER.get(ev.status, 0)
    if new <= cur and ev.status != "failed":
        return
    upd = {"status": ev.status if ev.status in ("delivered", "read", "failed") else out.status}
    if ev.status == "delivered":
        upd["delivered_at"] = ev.timestamp or timezone.now()
    elif ev.status == "read":
        upd["read_at"] = ev.timestamp or timezone.now()
        upd.setdefault("delivered_at", out.delivered_at or upd["read_at"])
    elif ev.status == "failed":
        upd.update(error_code=ev.error_code, last_error=ev.error_title[:500])
        metrics.outbox.labels("whatsapp", "failed_async").inc()
    OutboundMessage.objects.filter(pk=out.pk).update(**upd)


def on_history(ev):
    from app.tasks_whatsapp import import_whatsapp_history
    import_whatsapp_history.delay(ev.account.pk, ev.raw)


def on_template_status(ev):
    from ..models import WhatsAppTemplate
    v = ev.raw or {}
    WhatsAppTemplate.objects.filter(channel=ev.account, name=v.get("message_template_name", "")).update(
        status=str(v.get("event", "")).upper()[:24])


def _account_update(waba_id, value):
    from app.models import WhatsAppChannel
    event = (value or {}).get("event", "")
    qs = WhatsAppChannel.objects.filter(waba_id=waba_id)
    if event in ("PARTNER_REMOVED", "ACCOUNT_OFFBOARDED", "DISABLED_UPDATE"):
        n = qs.update(active=False)
        logger.warning("WhatsApp %s for WABA %s: %d number(s) paused", event, waba_id, n)
    elif event == "ACCOUNT_RECONNECTED":
        qs.update(active=True)


def takeover_minutes():
    return getattr(settings, "WHATSAPP_HUMAN_TAKEOVER_MINUTES", 30)
