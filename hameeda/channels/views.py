import base64
import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from hameeda.core.crypto import constant_time_equals
from hameeda.core.observability import metrics

from .models import WebhookEvent

logger = logging.getLogger(__name__)

MAX_BODY = 2 * 1024 * 1024


def _meta_secret(channel):
    if channel == "whatsapp":
        return getattr(settings, "WHATSAPP_APP_SECRET", "") or settings.META_APP_SECRET
    return settings.META_APP_SECRET


def _verify_meta(channel, body: bytes, header: str) -> bool:
    if not getattr(settings, "META_VERIFY_SIGNATURE", True) and settings.DEBUG:
        return True
    secret = _meta_secret(channel)
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def _verify_token(channel):
    if channel == "whatsapp":
        return getattr(settings, "WHATSAPP_VERIFY_TOKEN", "") or settings.META_VERIFY_TOKEN
    return settings.META_VERIFY_TOKEN


def _store_and_queue(channel, body: bytes, data: dict):
    from .tasks import process_webhook_event
    key = f"{channel}:{hashlib.sha256(body).hexdigest()}"
    try:
        with transaction.atomic():
            ev = WebhookEvent.objects.create(channel=channel, dedupe_key=key, payload=data, payload_bytes=len(body))
    except IntegrityError:
        metrics.webhooks.labels(channel, "delivery", "duplicate").inc()
        return
    process_webhook_event.apply_async(args=[ev.pk], priority=9)
    metrics.webhooks.labels(channel, "delivery", "accepted").inc()


def _meta_hook(request, channel):
    if request.method == "GET":
        token = request.GET.get("hub.verify_token", "")
        expected = _verify_token(channel)
        if request.GET.get("hub.mode") == "subscribe" and expected and constant_time_equals(token, expected):
            return HttpResponse(request.GET.get("hub.challenge", ""), content_type="text/plain")
        return HttpResponse("Verification failed", status=403)
    if request.method != "POST":
        return HttpResponse(status=405)
    body = request.body
    if len(body) > MAX_BODY:
        return HttpResponse(status=413)
    if not _verify_meta(channel, body, request.headers.get("X-Hub-Signature-256", "")):
        metrics.webhooks.labels(channel, "delivery", "bad_signature").inc()
        logger.warning("%s webhook rejected: bad signature", channel)
        return HttpResponse("Invalid signature", status=403)
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError:
        return HttpResponse("Invalid payload", status=400)
    try:
        _store_and_queue(channel, body, data)
    except Exception:
        logger.exception("%s webhook could not be stored", channel)
        return HttpResponse(status=500)
    return HttpResponse("EVENT_RECEIVED", status=200)


@csrf_exempt
def whatsapp_webhook(request):
    return _meta_hook(request, "whatsapp")


@csrf_exempt
def instagram_webhook(request):
    return _meta_hook(request, "instagram")


@csrf_exempt
def gmail_push(request):
    from .email.gmail import verify_push_jwt
    from .tasks import gmail_sync_for_address
    if request.method != "POST":
        return HttpResponse(status=405)
    if not verify_push_jwt(request.headers.get("Authorization", "")):
        return HttpResponse(status=403)
    try:
        envelope = json.loads(request.body.decode("utf-8"))
        data = json.loads(base64.b64decode(envelope["message"]["data"]).decode("utf-8"))
        address = str(data.get("emailAddress", "")).lower()
        history_id = str(data.get("historyId", ""))
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=204)
    if address:
        gmail_sync_for_address.apply_async(args=[address, history_id], priority=8)
        metrics.webhooks.labels("email", "push", "accepted").inc()
    return HttpResponse(status=204)


def channel_status(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "auth"}, status=401)
    from django.db.models import Count

    from .models import OutboundMessage
    rows = (OutboundMessage.objects.filter(conversation__in=_user_convs(request.user))
            .values("channel", "status").annotate(n=Count("id")))
    return JsonResponse({"outbound": list(rows)})


def _user_convs(user):
    from django.db.models import Q

    from app.models import Conversation
    return Conversation.objects.filter(Q(email_channel__user=user) | Q(instagram_channel__user=user) | Q(whatsapp_channel__user=user))
