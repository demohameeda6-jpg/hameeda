import base64
import hashlib
import logging

from django.core.files.base import ContentFile

from hameeda.core.http import UpstreamError

from ..models import InboundMedia
from . import client as wa

logger = logging.getLogger(__name__)

ALLOWED = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf",
    "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "video/mp4": "mp4",
}
MAX_BYTES = 16 * 1024 * 1024


def fetch(account, conv, media: dict):
    media_id = media.get("id")
    if not media_id or InboundMedia.objects.filter(external_id=media_id).exists():
        return None
    mime = (media.get("mime_type") or "").split(";")[0].strip().lower()
    if mime not in ALLOWED:
        logger.info("WhatsApp media %s skipped: type %s not allowed", media_id, mime)
        return None
    try:
        meta = wa.call("GET", media_id, account).json()
        url = meta.get("url")
        size = int(meta.get("file_size") or 0)
        if not url or size > MAX_BYTES:
            return None
        resp = wa.call("GET", url, account, timeout=(3, 30))
    except UpstreamError as exc:
        logger.warning("WhatsApp media %s download failed: %s", media_id, exc)
        return None
    blob = resp.content
    if len(blob) > MAX_BYTES:
        return None
    digest = hashlib.sha256(blob).hexdigest()
    expected = media.get("sha256")
    if expected and expected != digest and base64.b64encode(bytes.fromhex(digest)).decode() != expected:
        logger.warning("WhatsApp media %s checksum mismatch", media_id)
        return None
    row = InboundMedia(channel="whatsapp", conversation=conv, external_id=media_id, mime_type=mime, size_bytes=len(blob),
                       sha256=digest, caption=(media.get("caption") or "")[:2000])
    row.kind = row.kind_from_mime()
    row.file.save(f"{digest[:24]}.{ALLOWED[mime]}", ContentFile(blob), save=False)
    row.save()
    return row
