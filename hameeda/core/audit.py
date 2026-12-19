import hashlib
import json
import logging

from django.db import transaction

from .models import AuditLog
from .observability import current_request_id
from .ratelimit import client_ip

logger = logging.getLogger(__name__)

SENSITIVE_KEYS = {"password", "token", "access_token", "refresh_token", "secret", "otp", "api_key", "pin"}


def _clean(meta):
    if isinstance(meta, dict):
        return {k: ("***" if k.lower() in SENSITIVE_KEYS else _clean(v)) for k, v in meta.items()}
    if isinstance(meta, list):
        return [_clean(v) for v in meta]
    return meta


def _chain_hash(prev: str, row: dict) -> str:
    body = json.dumps(row, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256((prev + body).encode()).hexdigest()


def record(action: str, *, org=None, actor=None, target=None, request=None, actor_kind="user", **meta):
    try:
        with transaction.atomic():
            prev = (AuditLog.objects.select_for_update().filter(org=org).order_by("-id").values_list("hash", flat=True).first() or "")
            target_type = target.__class__.__name__ if target is not None else ""
            target_id = str(getattr(target, "pk", "") or "") if target is not None else ""
            row = {
                "org": getattr(org, "pk", None),
                "actor": getattr(actor, "pk", None),
                "action": action,
                "target": f"{target_type}:{target_id}",
                "meta": _clean(meta),
            }
            return AuditLog.objects.create(
                org=org,
                actor=actor if getattr(actor, "pk", None) else None,
                actor_kind=actor_kind,
                action=action,
                target_type=target_type,
                target_id=target_id,
                ip=client_ip(request) if request is not None else None,
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request is not None else ""),
                request_id=current_request_id(),
                meta=row["meta"],
                prev_hash=prev,
                hash=_chain_hash(prev, row),
            )
    except Exception:
        logger.exception("audit record failed for %s", action)
        return None


def verify_chain(org) -> tuple:
    prev = ""
    for row in AuditLog.objects.filter(org=org).order_by("id").iterator():
        data = {
            "org": row.org_id,
            "actor": row.actor_id,
            "action": row.action,
            "target": f"{row.target_type}:{row.target_id}",
            "meta": row.meta,
        }
        if row.prev_hash != prev or row.hash != _chain_hash(prev, data):
            return False, row.pk
        prev = row.hash
    return True, None
