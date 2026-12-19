import hmac
import json
import logging

from django.conf import settings
from django.db import IntegrityError
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from .agent_alerts import is_agent_number
from .followups import cancel_pending
from .models import Conversation, WhatsAppChannel, WhatsAppMessage
from .tasks import process_whatsapp_message
from .tasks_whatsapp import import_whatsapp_history
from .utils_whatsapp import verify_signature, verify_token

logger = logging.getLogger(__name__)

SKIP_TYPES = {"reaction", "unsupported", "edit", "revoke", "system", "request_welcome", "ephemeral"}


def _inbound_text(msg):
    t = msg.get("type")
    if t == "text":
        return (msg.get("text") or {}).get("body", ""), True
    if t == "button":
        return (msg.get("button") or {}).get("text", ""), True
    if t == "interactive":
        inter = msg.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        return reply.get("title", ""), True
    return f"[{t}]", False


def _get_conv(channel, wa_id, name=None):
    conv, _ = Conversation.objects.get_or_create(platform="whatsapp", whatsapp_channel=channel, sender=wa_id)
    if name and not conv.sender_username:
        conv.sender_username = name
        conv.save(update_fields=["sender_username"])
    return conv


def _channel_for(value, waba_id):
    pid = str(((value or {}).get("metadata") or {}).get("phone_number_id", ""))
    qs = WhatsAppChannel.objects.filter(active=True)
    if pid:
        return qs.filter(phone_number_id=pid).first()
    return qs.filter(waba_id=waba_id).first()


def _handle_messages(channel, value):
    names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts", [])}
    for msg in value.get("messages", []):
        wa_id = str(msg.get("from", ""))
        if not wa_id or wa_id == channel.display_phone_number.lstrip("+").replace(" ", ""):
            continue
        if msg.get("type") in SKIP_TYPES:
            continue
        if is_agent_number(channel, wa_id):
            logger.info("WhatsApp message from the agent's own alert number ignored (no AI reply)")
            continue
        text, answerable = _inbound_text(msg)
        if not text:
            continue

        conv = _get_conv(channel, wa_id, names.get(wa_id))
        try:
            incoming = WhatsAppMessage.objects.create(
                conversation=conv, sender=wa_id, body=text, external_id=msg.get("id") or None
            )
        except IntegrityError:
            logger.info("Duplicate WhatsApp delivery %s ignored", msg.get("id"))
            continue

        logger.info("WhatsApp message %s from %s saved (%s)", incoming.id, wa_id, msg.get("type"))
        cancel_pending(conv)
        if answerable:
            process_whatsapp_message.delay(conv.id, incoming.id)


def _handle_echoes(channel, value):
    for echo in value.get("message_echoes", []):
        to = str(echo.get("to", ""))
        if not to:
            continue
        kind = echo.get("type")
        text = (echo.get(kind) or {}).get("body") if kind == "text" else None
        text = text or f"[{kind}]"
        conv = _get_conv(channel, to)
        try:
            WhatsAppMessage.objects.create(
                conversation=conv, sender="owner", body="", reply_body=text,
                replied=True, external_id=echo.get("id") or None,
            )
        except IntegrityError:
            continue
        cancel_pending(conv)
        logger.info("WhatsApp echo saved for conversation %s", conv.id)


def _handle_account_update(waba_id, value):
    event = (value or {}).get("event", "")
    channels = WhatsAppChannel.objects.filter(waba_id=waba_id)
    if event in ("PARTNER_REMOVED", "ACCOUNT_OFFBOARDED"):
        n = channels.update(active=False)
        logger.warning("WhatsApp %s for WABA %s: %d channel(s) paused (%s)", event, waba_id, n, value.get("disconnection_info"))
    elif event == "ACCOUNT_RECONNECTED":
        channels.update(active=True)
        logger.info("WhatsApp ACCOUNT_RECONNECTED for WABA %s", waba_id)


@csrf_exempt
def whatsapp_webhook(request):
    if request.method == "GET":
        token = request.GET.get("hub.verify_token", "")
        expected = verify_token()
        if request.GET.get("hub.mode") == "subscribe" and expected and hmac.compare_digest(token, expected):
            logger.info("WhatsApp webhook verified")
            return HttpResponse(request.GET.get("hub.challenge", ""))
        logger.warning("WhatsApp webhook verification failed (token mismatch)")
        return HttpResponse("Verification failed", status=403)

    if request.method != "POST":
        return HttpResponse(status=405)

    if not verify_signature(request.body, request.headers.get("X-Hub-Signature-256", "")):
        logger.warning("WhatsApp webhook rejected: bad X-Hub-Signature-256. Check WHATSAPP_APP_SECRET / META_APP_SECRET in .env")
        return HttpResponse("Invalid signature", status=403)

    try:
        data = json.loads(request.body.decode("utf-8"))
    except ValueError:
        return HttpResponse("Invalid payload", status=400)

    logger.debug("WhatsApp payload: %s", json.dumps(data)[:2000])

    for entry in data.get("entry", []):
        waba_id = str(entry.get("id", ""))
        for change in entry.get("changes", []):
            field, value = change.get("field"), change.get("value") or {}
            try:
                if field == "account_update":
                    _handle_account_update(waba_id, value)
                    continue
                channel = _channel_for(value, waba_id)
                if not channel:
                    logger.warning("WhatsApp webhook (%s) for unknown/inactive account (waba %s)", field, waba_id)
                    continue
                if field == "messages":
                    _handle_messages(channel, value)
                elif field == "smb_message_echoes":
                    _handle_echoes(channel, value)
                elif field == "history":
                    import_whatsapp_history.delay(channel.id, value)
                elif field == "smb_app_state_sync":
                    logger.info("WhatsApp contact sync: %d item(s)", len(value.get("state_sync", [])))
            except Exception:
                logger.exception("WhatsApp webhook: failed handling %s", field)

    return HttpResponse("EVENT_RECEIVED", status=200)
