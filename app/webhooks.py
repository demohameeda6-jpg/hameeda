import hmac
import json
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from .followups import cancel_pending
from .integrations import verify_meta_signature
from .models import Conversation, InstagramChannel, InstagramMessage
from .tasks import process_instagram_message
from .utils_instagram import fetch_instagram_profile

logger = logging.getLogger(__name__)


@csrf_exempt
def instagram_webhook(request):
    if request.method == "GET":
        token = request.GET.get("hub.verify_token", "")
        if (
            request.GET.get("hub.mode") == "subscribe"
            and settings.META_VERIFY_TOKEN
            and hmac.compare_digest(token, settings.META_VERIFY_TOKEN)
        ):
            logger.info("Meta webhook verified")
            return HttpResponse(request.GET.get("hub.challenge", ""))
        logger.warning("Meta webhook verification failed (token mismatch)")
        return HttpResponse("Verification failed", status=403)

    if request.method != "POST":
        return HttpResponse(status=405)

    if not verify_meta_signature(request.body, request.headers.get("X-Hub-Signature-256", "")):
        logger.warning(
            "Webhook rejected: bad X-Hub-Signature-256. Check META_APP_SECRET in .env "
            "(or set META_VERIFY_SIGNATURE=false temporarily)"
        )
        return HttpResponse("Invalid signature", status=403)

    try:
        data = json.loads(request.body.decode("utf-8"))
    except ValueError:
        return HttpResponse("Invalid payload", status=400)

    logger.debug("Webhook payload: %s", json.dumps(data)[:2000])

    for entry in data.get("entry", []):
        entry_id = str(entry.get("id", ""))
        channel = InstagramChannel.objects.filter(
            Q(ig_user_id=entry_id) | Q(page_id=entry_id), active=True
        ).first()
        if not channel:
            logger.warning("Webhook for unknown/inactive account %s", entry_id)
            continue

        for event in entry.get("messaging", []):
            message = event.get("message") or {}
            sender_id = str((event.get("sender") or {}).get("id", ""))
            text = message.get("text")

            if message.get("is_echo") or not sender_id or not text:
                continue
            if sender_id in (channel.ig_user_id, channel.page_id):
                continue

            conv, _ = Conversation.objects.get_or_create(
                platform="instagram", instagram_channel=channel, sender=sender_id
            )
            if not (conv.sender_username and conv.sender_name):
                key = f"igprofile:{conv.id}"
                if not conv.sender_username or cache.add(key, 1, 86400):
                    prof = fetch_instagram_profile(sender_id, channel.access_token)
                    changed = []
                    if prof.get("username") and not conv.sender_username:
                        conv.sender_username = prof["username"][:255]
                        changed.append("sender_username")
                    if prof.get("name") and not conv.sender_name:
                        conv.sender_name = prof["name"][:255]
                        changed.append("sender_name")
                    if changed:
                        conv.save(update_fields=changed)

            mid = message.get("mid")
            try:
                incoming = InstagramMessage.objects.create(
                    conversation=conv, sender=sender_id, body=text, external_id=mid or None
                )
            except IntegrityError:
                logger.info("Duplicate webhook delivery for %s ignored", mid)
                continue

            logger.info("IG message %s from %s saved", incoming.id, sender_id)
            cancel_pending(conv)
            process_instagram_message.delay(conv.id, incoming.id)

    return HttpResponse("EVENT_RECEIVED", status=200)
