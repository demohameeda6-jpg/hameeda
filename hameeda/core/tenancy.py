import hashlib
import logging

from django.core.cache import cache
from django.db import IntegrityError, transaction

from .models import FeatureFlag, Membership, Organization
from .observability import set_org

logger = logging.getLogger(__name__)

ROLE_RANK = {Membership.VIEWER: 0, Membership.AGENT: 1, Membership.ADMIN: 2, Membership.OWNER: 3}

PERMISSIONS = {
    "conversation.view": Membership.VIEWER,
    "conversation.reply": Membership.AGENT,
    "conversation.handover": Membership.AGENT,
    "conversation.delete": Membership.ADMIN,
    "property.view": Membership.VIEWER,
    "property.edit": Membership.AGENT,
    "property.delete": Membership.ADMIN,
    "booking.manage": Membership.AGENT,
    "channel.manage": Membership.ADMIN,
    "ai.configure": Membership.ADMIN,
    "billing.manage": Membership.OWNER,
    "member.manage": Membership.ADMIN,
    "apikey.manage": Membership.ADMIN,
    "audit.view": Membership.ADMIN,
}


def personal_org(user) -> Organization:
    m = Membership.objects.filter(user=user, is_active=True).select_related("org").order_by("id").first()
    if m:
        return m.org
    name = (getattr(user, "first_name", "") or user.get_username() or "Workspace").strip()
    for _ in range(3):
        try:
            with transaction.atomic():
                org = Organization.objects.create(name=f"{name}'s workspace", slug=Organization.unique_slug(name), owner=user)
                Membership.objects.create(org=org, user=user, role=Membership.OWNER)
                return org
        except IntegrityError:
            continue
    raise RuntimeError("could not create organization")


def org_for_user(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    key = f"org_of_user:{user.pk}"
    org_id = cache.get(key)
    if org_id:
        org = Organization.objects.filter(pk=org_id, is_active=True).first()
        if org:
            return org
    org = personal_org(user)
    cache.set(key, org.pk, 300)
    return org


def role_of(user, org) -> str:
    if user is None or org is None:
        return ""
    if org.owner_id == user.pk:
        return Membership.OWNER
    m = Membership.objects.filter(org=org, user=user, is_active=True).values_list("role", flat=True).first()
    return m or ""


def can(user, org, permission: str) -> bool:
    needed = PERMISSIONS.get(permission)
    if needed is None:
        return False
    role = role_of(user, org)
    return bool(role) and ROLE_RANK[role] >= ROLE_RANK[needed]


def activate(org):
    set_org(org.pk if org else None)


def flag_enabled(key: str, org=None) -> bool:
    cache_key = f"ff:{key}"
    data = cache.get(cache_key)
    if data is None:
        f = FeatureFlag.objects.filter(key=key).first()
        data = {"enabled": False, "pct": 0, "orgs": []} if not f else {
            "enabled": f.enabled, "pct": f.rollout_percent, "orgs": list(f.allow_orgs.values_list("id", flat=True))}
        cache.set(cache_key, data, 60)
    if not data["enabled"]:
        return False
    if org is not None and org.pk in data["orgs"]:
        return True
    if data["pct"] >= 100:
        return True
    if org is None or data["pct"] <= 0:
        return False
    bucket = int(hashlib.sha256(f"{key}:{org.pk}".encode()).hexdigest()[:8], 16) % 100
    return bucket < data["pct"]
