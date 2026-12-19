import logging

from django.db.models import Q
from django.utils import timezone

from hameeda.core.observability import metrics

from .. import debounce, store
from ..models import OutboundMessage
from .adapter import adapter
from .parser import parse_entry

logger = logging.getLogger(__name__)


def handle_payload(data: dict):
    from app.models import InstagramChannel
    for entry in data.get("entry", []):
        entry_id = str(entry.get("id", ""))
        account = InstagramChannel.objects.filter(Q(ig_user_id=entry_id) | Q(page_id=entry_id), active=True).first()
        if account is None:
            metrics.webhooks.labels("instagram", "entry", "unknown_account").inc()
            continue
        for ev in parse_entry(entry, account):
            handler = {"message": on_message, "echo": on_echo, "read": on_read, "comment": on_comment}.get(ev.kind)
            if handler:
                handler(ev)
            metrics.webhooks.labels("instagram", ev.kind, "ok").inc()


def _enrich(conv, account):
    if conv.sender_username and conv.sender_name:
        return
    prof = adapter.profile(account, conv.sender)
    upd = {}
    if prof.get("username") and not conv.sender_username:
        upd["sender_username"] = str(prof["username"])[:255]
    if prof.get("name") and not conv.sender_name:
        upd["sender_name"] = str(prof["name"])[:255]
    if upd:
        type(conv).objects.filter(pk=conv.pk).update(**upd)
        for k, v in upd.items():
            setattr(conv, k, v)


def on_message(ev):
    from app.followups import cancel_pending
    if not ev.sender or not ev.text:
        return
    if ev.payload:
        from ..actions import resolve
        translated = resolve(ev.account.user, ev.payload)
        if translated:
            ev.text = translated
            ev.answerable = True
    conv, _ = store.get_or_create_conversation("instagram", ev.account, ev.sender)
    try:
        _enrich(conv, ev.account)
    except Exception:
        logger.debug("instagram profile lookup failed", exc_info=True)
    row = store.save_inbound(conv, "instagram", ev.sender, ev.text, ev.external_id, ev.timestamp)
    if row is None:
        return
    from hameeda.engage.engine import stop as stop_cadence
    stop_cadence(conv, "customer_replied")
    cancel_pending(conv)
    media = [m for m in ev.media if m.get("url") and m.get("type") in ("image", "audio")]
    if media:
        from ..tasks import process_media
        process_media.delay(conv.pk, row.pk, {**media[0], "id": f"{ev.external_id}:0", "caption": "" if ev.text.startswith("[") else ev.text})
        return
    if ev.answerable:
        debounce.schedule(conv.pk, row.pk, "instagram")


def on_comment(ev):
    from ..tasks import handle_instagram_comment
    handle_instagram_comment.delay(ev.account.pk, {"id": ev.external_id, "from": ev.sender, "username": ev.profile_name,
                                                   "text": ev.text, "media_id": ev.reply_to})


def on_echo(ev):
    if not ev.recipient or not ev.external_id:
        return
    if OutboundMessage.objects.filter(channel="instagram", external_id=ev.external_id).exists():
        return
    from app.models import InstagramMessage
    if InstagramMessage.objects.filter(external_id=ev.external_id).exists():
        return
    conv, _ = store.get_or_create_conversation("instagram", ev.account, ev.recipient)
    if store.save_outbound(conv, ev.text, ev.external_id, sender="owner") is not None:
        from app.followups import cancel_pending
        cancel_pending(conv)
        OutboundMessage.objects.filter(conversation=conv, status=OutboundMessage.QUEUED, origin__in=("ai", "followup")).update(
            status=OutboundMessage.CANCELLED, last_error="owner replied from Instagram")


def on_read(ev):
    OutboundMessage.objects.filter(channel="instagram", recipient=ev.sender, status__in=("sent", "delivered"),
                                   sent_at__lte=ev.timestamp or timezone.now()).update(status="read", read_at=ev.timestamp or timezone.now())
