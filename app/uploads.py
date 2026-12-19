import uuid

from django.conf import settings
from django.utils.translation import gettext as tr

ALLOWED = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


class UploadError(Exception):
    pass


def _sniff(head: bytes):
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def safe_upload_name(filename):
    ext = (str(filename).rsplit(".", 1)[-1] if "." in str(filename) else "").lower()
    ext = "jpg" if ext == "jpeg" else ext
    if ext not in ALLOWED:
        ext = "jpg"
    return f"{uuid.uuid4().hex}.{ext}"


def check_image(f):
    max_mb = getattr(settings, "MAX_IMAGE_MB", 5)
    if f.size > max_mb * 1024 * 1024:
        raise UploadError(tr("%(name)s is larger than %(mb)s MB.") % {"name": f.name, "mb": max_mb})
    if f.size < 12:
        raise UploadError(tr("%(name)s is not a valid image.") % {"name": f.name})
    f.seek(0)
    kind = _sniff(f.read(16))
    f.seek(0)
    if not kind:
        raise UploadError(tr("%(name)s is not a JPG, PNG, WEBP or GIF image.") % {"name": f.name})
    return kind


def save_property_images(prop, files):
    from .models import PropertyImage
    limit = getattr(settings, "MAX_PROPERTY_IMAGES", 10)
    have = prop.images.count()
    saved, errors = 0, []
    nxt = (prop.images.order_by("-position").values_list("position", flat=True).first() or 0) + 1
    for f in files:
        if have + saved >= limit:
            errors.append(tr("Only %(n)s photos are allowed per property. The rest were not added.") % {"n": limit})
            break
        try:
            check_image(f)
        except UploadError as exc:
            errors.append(str(exc))
            continue
        PropertyImage.objects.create(property=prop, image=f, position=nxt + saved)
        saved += 1
    return saved, errors
