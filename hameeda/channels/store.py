import logging
from datetime import datetime
from datetime import timezone as dt_tz

from django.db import IntegrityError, transaction

logger = logging.getLogger(__name__)

CUSTOMER_EXCLUDE = ("agent", "owner")


def message_model(platform):
    from app.models import EmailMessage, InstagramMessage, WhatsAppMessage
    return {"email": EmailMessage, "instagram": InstagramMessage, "whatsapp": WhatsAppMessage}[platform]


def get_or_create_conversation(platform, account, sender, profile_name=""):
    from app.models import Conversation
    field = {"email": "email_channel", "instagram": "instagram_channel", "whatsapp": "whatsapp_channel"}[platform]
    for _ in range(2):
        try:
            with transaction.atomic():
                conv, created = Conversation.objects.get_or_create(platform=platform, sender=sender, **{field: account})
                break
        except IntegrityError:
            continue
    else:
        conv = Conversation.objects.get(platform=platform, sender=sender, **{field: account})
        created = False
    if profile_name and not conv.sender_username:
        Conversation.objects.filter(pk=conv.pk, sender_username__in=("", None)).update(sender_username=profile_name[:255])
        conv.sender_username = profile_name[:255]
    return conv, created


def save_inbound(conv, platform, sender, text, external_id, ts=None, **extra):
    Model = message_model(platform)
    if external_id and Model.objects.filter(external_id=external_id).exists():
        return None
    try:
        row = Model.objects.create(conversation=conv, sender=sender, body=text, external_id=external_id or None, **extra)
    except IntegrityError:
        return None
    if ts:
        Model.objects.filter(pk=row.pk).update(timestamp=ts)
        row.timestamp = ts
    return row


def save_outbound(conv, text, external_id="", sender="agent", replied=True, **extra):
    Model = message_model(conv.platform)
    kwargs = {"conversation": conv, "sender": sender, "replied": replied, **extra}
    if sender == "owner":
        kwargs.update(body="", reply_body=text)
    else:
        kwargs.update(body=text)
    if external_id:
        kwargs["external_id"] = external_id
    try:
        return Model.objects.create(**kwargs)
    except IntegrityError:
        return None


def latest_customer_message(conv):
    return (conv.message_qs().exclude(sender__in=CUSTOMER_EXCLUDE).exclude(body="")
            .order_by("-timestamp", "-id").first())


def newer_customer_message_exists(conv, after_id):
    return conv.message_qs().filter(id__gt=after_id).exclude(sender__in=CUSTOMER_EXCLUDE).exclude(body="").exists()


def owner_replied_since(conv, since):
    return conv.message_qs().filter(sender="owner", timestamp__gte=since).exists()


def ts_from_epoch(value, ms=False):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if ms:
        v /= 1000.0
    return datetime.fromtimestamp(v, tz=dt_tz.utc)
