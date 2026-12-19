import logging

from django.conf import settings

from hameeda.ai.rag.documents import money, public_link

from . import actions, outbox

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

MAX_CARDS = 3


def absolute(url: str) -> str:
    if not url:
        return ""
    if url.startswith("https://"):
        return url
    if url.startswith("/"):
        base = settings.SITE_URL.rstrip("/")
        return base + url if base.startswith("https://") else ""
    return ""


def facts_line(p) -> str:
    bits = [money(p) + (" / month" if p.listing_type == "rent" else "")]
    if p.bedrooms is not None:
        bits.append("Studio" if p.bedrooms == 0 else f"{p.bedrooms} BHK")
    if p.area_sqft:
        bits.append(f"{p.area_sqft} sqft")
    loc = ", ".join(x for x in (p.address, p.city) if x)
    if loc:
        bits.append(loc)
    return " · ".join(bits)


def whatsapp_card(p, stage: str = ""):
    body = f"{p.title}\n{facts_line(p)}\n\n{public_link(p)}"
    buttons = [{"id": actions.build("book", p), "title": "Book a visit"},
               {"id": actions.build("more", p), "title": "More like this"}]
    if stage in ("negotiating", "closing", "visited"):
        buttons.append({"id": actions.build("agent"), "title": "Talk to agent"})
    inter = {"type": "button", "body": {"text": body[:1024]},
             "action": {"buttons": [{"type": "reply", "reply": {"id": b["id"][:256], "title": b["title"][:20]}} for b in buttons[:3]]}}
    photo = absolute(p.cover_url())
    if photo:
        inter["header"] = {"type": "image", "image": {"link": photo}}
    else:
        inter["header"] = {"type": "text", "text": p.title[:60]}
    inter["footer"] = {"text": "Tap a button or just reply"}
    return inter


def instagram_carousel(props):
    elements = []
    for p in props[:10]:
        el = {"title": p.title[:80], "subtitle": facts_line(p)[:80],
              "buttons": [{"type": "web_url", "url": public_link(p), "title": "View details"},
                          {"type": "postback", "title": "Book a visit", "payload": actions.build("book", p)},
                          {"type": "postback", "title": "More like this", "payload": actions.build("more", p)}]}
        photo = absolute(p.cover_url())
        if photo:
            el["image_url"] = photo
        el["default_action"] = {"type": "web_url", "url": public_link(p)}
        elements.append(el)
    return {"attachment": {"type": "template", "payload": {"template_type": "generic", "elements": elements}}}


def enabled_for(user) -> bool:
    from hameeda.core.tenancy import org_for_user
    try:
        org = org_for_user(user)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return True
    return bool((org.ai_settings or {}).get("rich_cards", True)) if org else True


def send(conv, property_ids, reply_key: str, stage: str = ""):
    from app.models import Property
    if conv.platform not in ("whatsapp", "instagram") or not property_ids:
        return 0
    owner = conv.channel().user
    if not enabled_for(owner):
        return 0
    props = {p.pk: p for p in Property.objects.filter(pk__in=property_ids[:MAX_CARDS], owner=owner).prefetch_related("images")}
    ordered = [props[i] for i in property_ids[:MAX_CARDS] if i in props]
    if not ordered:
        return 0
    if conv.platform == "whatsapp":
        for i, p in enumerate(ordered):
            outbox.enqueue(conv, None, origin="ai", kind="interactive", payload={"interactive": whatsapp_card(p, stage),
                           "display_text": f"[card] {p.title}"}, dedupe_key=f"card:{reply_key}:{p.pk}", priority=7)
        return len(ordered)
    outbox.enqueue(conv, None, origin="ai", kind="interactive",
                   payload={"template": instagram_carousel(ordered), "display_text": "[cards] " + ", ".join(p.title for p in ordered)},
                   dedupe_key=f"carousel:{reply_key}", priority=7)
    return len(ordered)
