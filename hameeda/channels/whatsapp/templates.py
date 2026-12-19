import logging

from hameeda.core.http import UpstreamError

from ..models import WhatsAppTemplate
from . import client as wa

logger = logging.getLogger(__name__)

PURPOSE_HINTS = {
    "followup": ("follow", "reengage", "check_in", "checkin", "reminder"),
    "visit_reminder": ("visit", "appointment", "booking", "viewing"),
    "agent_alert": ("alert", "handover", "lead"),
}


def guess_purpose(name: str) -> str:
    low = name.lower()
    for purpose, words in PURPOSE_HINTS.items():
        if any(w in low for w in words):
            return purpose
    return ""


def sync(account) -> int:
    try:
        data = wa.call("GET", f"{account.waba_id}/message_templates", account,
                       params={"fields": "name,language,status,category,components", "limit": 200}).json()
    except UpstreamError as exc:
        logger.warning("template sync failed for WABA %s: %s", account.waba_id, exc)
        return 0
    seen = set()
    for t in data.get("data", []):
        key = (t["name"], t.get("language", "en"))
        seen.add(key)
        WhatsAppTemplate.objects.update_or_create(
            channel=account, name=t["name"], language=t.get("language", "en"),
            defaults={"status": t.get("status", ""), "category": t.get("category", ""),
                      "components": t.get("components", []), "purpose": guess_purpose(t["name"])},
        )
    for row in WhatsAppTemplate.objects.filter(channel=account):
        if (row.name, row.language) not in seen:
            row.delete()
    return len(seen)


def pick(account, purpose: str, language: str = "en"):
    qs = WhatsAppTemplate.objects.filter(channel=account, status="APPROVED", purpose=purpose)
    return qs.filter(language__startswith=language[:2]).first() or qs.filter(language__startswith="en").first() or qs.first()


def body_params(template, values):
    body = next((c for c in template.components if c.get("type") == "BODY"), None)
    if not body:
        return []
    n = body.get("text", "").count("{{")
    if n == 0:
        return []
    vals = (list(values) + [""] * n)[:n]
    return [{"type": "body", "parameters": [{"type": "text", "text": str(v)[:1024] or "-"} for v in vals]}]
