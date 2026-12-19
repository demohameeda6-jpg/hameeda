from django.utils import timezone

from . import crypto
from .models import ApiKey

KEY_PREFIX = "hmd_"


def issue(org, name: str, scopes, created_by=None, expires_at=None):
    prefix = crypto.generate_token(6)[:10]
    secret = crypto.generate_token(32)
    key = ApiKey.objects.create(org=org, name=name, prefix=prefix, secret_hash=crypto.hash_secret(secret),
                                scopes=list(scopes or []), created_by=created_by, expires_at=expires_at)
    return key, f"{KEY_PREFIX}{prefix}.{secret}"


def authenticate(raw: str, ip: str | None = None):
    if not raw or not raw.startswith(KEY_PREFIX) or "." not in raw:
        return None
    prefix, secret = raw[len(KEY_PREFIX):].split(".", 1)
    key = ApiKey.objects.select_related("org").filter(prefix=prefix).first()
    if key is None or not key.is_valid or not key.org.is_active:
        crypto.verify_secret(secret, "pbkdf2_sha256$200000$AAAAAAAAAAAAAAAAAAAAAA==$AAAA")
        return None
    if not crypto.verify_secret(secret, key.secret_hash):
        return None
    now = timezone.now()
    if not key.last_used_at or (now - key.last_used_at).total_seconds() > 60:
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=now, last_used_ip=ip)
    return key


def revoke(key: ApiKey):
    ApiKey.objects.filter(pk=key.pk).update(revoked_at=timezone.now())
