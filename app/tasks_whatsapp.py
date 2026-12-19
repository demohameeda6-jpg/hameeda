import logging
from datetime import datetime
from datetime import timezone as dt_tz

from celery import shared_task

from .models import Conversation, WhatsAppChannel, WhatsAppMessage

logger = logging.getLogger(__name__)

MAX_THREADS = 300
MAX_PER_THREAD = 40


def _msg_text(m):
    kind = m.get("type")
    if kind == "text":
        return (m.get("text") or {}).get("body", "")
    return f"[{kind}]" if kind and kind != "media_placeholder" else "[media]"


@shared_task(name="app.tasks_whatsapp.import_whatsapp_history")
def import_whatsapp_history(channel_id, value):
    channel = WhatsAppChannel.objects.filter(id=channel_id).first()
    if not channel:
        return "no-channel"
    own = channel.display_phone_number.lstrip("+").replace(" ", "")
    saved = 0

    for block in value.get("history", []):
        for err in block.get("errors", []):
            if err.get("code") == 2593109:
                logger.info("WhatsApp history: business chose not to share chat history")
                WhatsAppChannel.objects.filter(id=channel_id).update(sync_note="history not shared")
                return "declined"
        for thread in (block.get("threads") or [])[:MAX_THREADS]:
            wa_id = str(thread.get("id", ""))
            msgs = (thread.get("messages") or [])[-MAX_PER_THREAD:]
            if not wa_id or not msgs:
                continue
            conv, _ = Conversation.objects.get_or_create(platform="whatsapp", whatsapp_channel=channel, sender=wa_id)
            for m in msgs:
                wamid = m.get("id")
                if not wamid or WhatsAppMessage.objects.filter(external_id=wamid).exists():
                    continue
                text = _msg_text(m)
                if not text:
                    continue
                try:
                    ts = datetime.fromtimestamp(int(m.get("timestamp")), tz=dt_tz.utc)
                except (TypeError, ValueError):
                    ts = None
                from_business = str(m.get("from", "")) == own
                row = WhatsAppMessage.objects.create(
                    conversation=conv,
                    sender="owner" if from_business else wa_id,
                    body="" if from_business else text,
                    reply_body=text if from_business else None,
                    replied=True,
                    external_id=wamid,
                )
                if ts:
                    WhatsAppMessage.objects.filter(id=row.id).update(timestamp=ts)
                saved += 1

    if saved:
        WhatsAppChannel.objects.filter(id=channel_id).update(sync_note="history imported")
    logger.info("WhatsApp history import for channel %s: %d message(s)", channel_id, saved)
    return f"saved={saved}"
