import hashlib
import logging

from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone

from hameeda.core.http import ResilientClient, UpstreamError

from . import debounce, store
from .models import InboundMedia

logger = logging.getLogger(__name__)

EXT = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf",
    "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac", "audio/amr": "amr", "video/mp4": "mp4",
}
MAX_BYTES = 16 * 1024 * 1024
UNDERSTOOD = ("audio", "image")


def _sniff(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"\x89PNG":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"OggS":
        return "audio/ogg"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "audio/mpeg"
    if data[4:8] == b"ftyp":
        return "audio/mp4" if b"M4A" in data[8:16] else "video/mp4"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:6] == b"#!AMR\n":
        return "audio/amr"
    return ""


def _store(conv, channel, external_id, data, declared_mime, caption, message_id):
    real = _sniff(data)
    declared = (declared_mime or "").split(";")[0].strip().lower()
    if not real or real not in EXT:
        raise ValueError(f"media content not recognised (declared {declared or 'none'})")
    if declared and declared.split("/")[0] != real.split("/")[0] and not (declared.startswith("audio") and real == "video/mp4"):
        raise ValueError(f"media type mismatch ({declared} vs {real})")
    mime = real
    digest = hashlib.sha256(data).hexdigest()
    row, created = InboundMedia.objects.get_or_create(
        external_id=external_id,
        defaults={"channel": channel, "conversation": conv, "mime_type": mime, "size_bytes": len(data), "sha256": digest,
                  "caption": (caption or "")[:2000], "message_id": message_id},
    )
    if created:
        row.kind = row.kind_from_mime()
        row.file.save(f"{digest[:24]}.{EXT[mime]}", ContentFile(data), save=False)
        row.save()
    return row


def download_whatsapp(account, media_id):
    from .whatsapp import client as wa
    meta = wa.call("GET", media_id, account).json()
    url, size = meta.get("url"), int(meta.get("file_size") or 0)
    if not url or size > MAX_BYTES:
        raise ValueError("media too large or missing")
    resp = wa.call("GET", url, account, timeout=(3, 30))
    if len(resp.content) > MAX_BYTES:
        raise ValueError("media too large")
    return resp.content, meta.get("mime_type", "")


def download_url(url):
    client = ResilientClient("instagram-media", timeout=(3, 30), max_retries=1)
    resp = client.get(url)
    if len(resp.content) > MAX_BYTES:
        raise ValueError("media too large")
    return resp.content, resp.headers.get("Content-Type", "")


def process(conv_id: int, message_id: int, media: dict) -> str:
    from app.models import Conversation
    from hameeda.ai import media as ai_media
    from hameeda.ai.router import RoutingContext
    conv = Conversation.objects.select_related("whatsapp_channel__user", "instagram_channel__user").filter(pk=conv_id).first()
    if conv is None:
        return "missing"
    Model = store.message_model(conv.platform)
    msg = Model.objects.filter(pk=message_id, conversation=conv).first()
    if msg is None:
        return "missing_message"
    account = conv.channel()
    try:
        if conv.platform == "whatsapp":
            data, mime = download_whatsapp(account, media["id"])
            ext_id = media["id"]
        else:
            data, mime = download_url(media["url"])
            ext_id = media.get("id") or f"ig:{hashlib.sha256(media['url'].encode()).hexdigest()[:40]}"
        row = _store(conv, conv.platform, ext_id, data, media.get("mime_type") or mime, media.get("caption", ""), msg.pk)
    except (UpstreamError, ValueError) as exc:
        logger.warning("media download failed for conversation %s: %s", conv_id, exc)
        Model.objects.filter(pk=msg.pk).update(body=f"[{media.get('type', 'attachment')} that could not be opened]")
        debounce.schedule(conv.pk, msg.pk, conv.platform)
        return "download_failed"
    if row.kind not in UNDERSTOOD or not getattr(settings, "MEDIA_UNDERSTANDING", True):
        if not (msg.body or "").startswith("[") or row.caption:
            debounce.schedule(conv.pk, msg.pk, conv.platform)
        return "stored"
    ctx = RoutingContext(user_id=account.user_id, conversation_id=conv.pk)
    from hameeda.ai.models import CustomerProfile
    lang = (CustomerProfile.objects.filter(conversation=conv).values_list("language", flat=True).first() or "").split("-")[0]
    if row.kind == "audio":
        insight = ai_media.transcribe(data, lang)
        row.transcript = insight.transcript
        row.transcript_language = insight.language
        row.transcript_confidence = insight.confidence
    else:
        insight = ai_media.understand_image(account.user_id, data, row.caption, ctx)
        row.description = insight.description
        row.visible_text = insight.visible_text
        row.matched_property_ids = insight.matched_ids
    row.error = insight.error[:255]
    row.processed_at = timezone.now()
    row.save()
    body = insight.note if not row.caption or row.kind == "image" else f"{insight.note}\n{row.caption}"
    Model.objects.filter(pk=msg.pk).update(body=body[:4000])
    debounce.schedule(conv.pk, msg.pk, conv.platform)
    return f"understood:{row.kind}"
