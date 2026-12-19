import logging
import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from hameeda.core.crypto import blind_index
from hameeda.core.validators import clean_email, normalize_phone

from .models import Contact, ContactIdentity, CustomerProfile

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

STAGE_ORDER = ["new", "discovery", "shortlisting", "visit_scheduled", "visited", "negotiating", "closing"]
DORMANT_AFTER = timedelta(days=14)
LOST_AFTER = timedelta(days=60)

STAGE_GUIDANCE = {
    "new": "First contact. Answer the question, then learn ONE thing that matters most (what they want, where, budget).",
    "discovery": "Still learning needs. Fill the single most important missing detail, then show 1-2 good matches.",
    "shortlisting": "They have seen options. Help compare, answer details, and suggest a visit to the best fit.",
    "visit_scheduled": "A visit is booked. Confirm details if asked, share directions or documents to bring; do not push new listings unless asked.",
    "visited": "They have visited. Ask how it went, address concerns, and offer the agent's help for next steps.",
    "negotiating": "They are discussing price. Never negotiate; hand over to the agent and keep answering factual questions.",
    "closing": "Ready to buy or rent. Hand over to the agent immediately and keep things warm.",
    "dormant": "They went quiet. Re-engage gently with something new and relevant, no pressure.",
    "lost": "They opted out or said no. Be brief and respectful; only answer what they ask.",
}


def identities_for(conv, profile=None):
    out = []
    country = getattr(getattr(getattr(conv.channel(), "user", None), "profile", None), "country", "in") or "in"
    sender = (conv.sender or "").strip()
    if conv.platform == "whatsapp":
        phone = normalize_phone("+" + re.sub(r"\D", "", sender), country)
        if phone:
            out.append(("phone", phone))
    elif conv.platform == "email":
        m = re.search(r"<([^>]+)>", sender)
        email = clean_email(m.group(1) if m else sender)
        if email:
            out.append(("email", email))
    elif conv.platform == "instagram" and sender:
        out.append(("instagram", sender))
    if profile is not None:
        if profile.phone:
            out.append(("phone", profile.phone))
        if profile.email:
            out.append(("email", profile.email))
    seen, uniq = set(), []
    for k, v in out:
        if (k, v) not in seen:
            seen.add((k, v))
            uniq.append((k, v))
    return uniq


def _hint(kind, value):
    if kind == "phone":
        return "…" + value[-4:]
    if kind == "email":
        local, _, domain = value.partition("@")
        return f"{local[:2]}…@{domain}"
    return "ig…" + value[-4:]


def link(conv, profile: CustomerProfile = None) -> Contact:
    owner = getattr(conv.channel(), "user", None)
    if owner is None:
        return None
    profile = profile or CustomerProfile.objects.filter(conversation=conv).first()
    ids = identities_for(conv, profile)
    if not ids:
        return None
    hashes = [(k, blind_index(v, f"contact:{k}"), v) for k, v in ids]
    with transaction.atomic():
        found = list(ContactIdentity.objects.select_related("contact").filter(
            owner_id=owner.pk, kind__in=[k for k, _, _ in hashes], value_hash__in=[h for _, h, _ in hashes]))
        contacts = list({i.contact_id: i.contact for i in found}.values())
        if not contacts:
            contact = Contact.objects.create(owner_id=owner.pk, display_name=(profile.name if profile else "") or conv.sender_username or "")
        else:
            contacts.sort(key=lambda c: c.pk)
            contact = contacts[0]
            for other in contacts[1:]:
                merge(contact, other)
        known = {(i.kind, i.value_hash) for i in found}
        for k, h, v in hashes:
            if (k, h) in known:
                continue
            try:
                with transaction.atomic():
                    ContactIdentity.objects.create(contact=contact, owner_id=owner.pk, kind=k, value_hash=h, hint=_hint(k, v))
            except IntegrityError:
                pass
        if profile is not None and profile.contact_id != contact.pk:
            CustomerProfile.objects.filter(pk=profile.pk).update(contact=contact)
            profile.contact_id = contact.pk
    refresh(contact)
    return contact


def merge(keep: Contact, other: Contact):
    if keep.pk == other.pk:
        return keep
    ContactIdentity.objects.filter(contact=other).update(contact=keep)
    CustomerProfile.objects.filter(contact=other).update(contact=keep)
    if not keep.display_name and other.display_name:
        keep.display_name = other.display_name
        keep.save(update_fields=["display_name"])
    other.delete()
    logger.info("merged contact %s into %s", other.pk, keep.pk)
    return keep


def refresh(contact: Contact):
    profiles = list(CustomerProfile.objects.filter(contact=contact).order_by("updated_at"))
    merged = {}
    for p in profiles:
        for k, v in (p.slots or {}).items():
            if v not in (None, "", [], {}):
                merged[k] = v
    best_stage = max((p.stage for p in profiles), key=lambda s: STAGE_ORDER.index(s) if s in STAGE_ORDER else -1, default="new")
    name = next((p.name for p in reversed(profiles) if p.name), contact.display_name)
    score = max((p.lead_score for p in profiles), default=0.0)
    Contact.objects.filter(pk=contact.pk).update(merged_slots=merged, stage=best_stage, display_name=name[:150], lead_score=score,
                                                 last_seen_at=timezone.now())


def cross_channel_memory(conv, max_items: int = 3) -> str:
    profile = CustomerProfile.objects.filter(conversation=conv).select_related("contact").first()
    if profile is None or profile.contact_id is None:
        return ""
    others = (CustomerProfile.objects.filter(contact_id=profile.contact_id).exclude(conversation=conv)
              .select_related("conversation").order_by("-updated_at")[:max_items])
    lines = []
    for o in others:
        c = o.conversation
        bits = []
        s = o.slots or {}
        if s.get("max_price"):
            bits.append(f"budget up to {int(s['max_price']):,}")
        if s.get("city") or s.get("areas"):
            bits.append("area " + ", ".join([x for x in [s.get("city")] + list(s.get("areas") or []) if x]))
        if s.get("bedrooms") is not None:
            bits.append(f"{s['bedrooms']} bedrooms")
        if s.get("property_type"):
            bits.append(s["property_type"])
        try:
            from .memory.summarizer import current
            summ = current(c)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            summ = ""
        when = timezone.localtime(o.updated_at).strftime("%d %b")
        line = f"- On {c.get_platform_display()} (last {when}), stage {o.stage}" + (f": {'; '.join(bits)}" if bits else "")
        if summ:
            line += f". Earlier summary: {summ[:300]}"
        lines.append(line)
    if not lines:
        return ""
    return ("THE SAME CUSTOMER ALSO TALKED TO YOU ON OTHER CHANNELS (same phone/email). Use this naturally; do not ask again for what is known:\n"
            + "\n".join(lines))


def compute_stage(conv, profile: CustomerProfile, intent: str = "") -> str:
    from app.models import Booking, Handover
    now = timezone.now()
    if profile.opted_out:
        return "lost"
    bookings = Booking.objects.filter(conversation=conv)
    if Handover.objects.filter(conversation=conv, reason="ready", resolved=False).exists() or intent == "ready_to_buy":
        return "closing"
    if intent == "price_negotiation" or Handover.objects.filter(conversation=conv, reason="negotiation", resolved=False).exists():
        return "negotiating"
    if bookings.filter(status="completed").exists():
        return "visited"
    if bookings.filter(status="confirmed", start_at__gte=now - timedelta(hours=2)).exists():
        return "visit_scheduled"
    last = (conv.message_qs().exclude(sender__in=("agent", "owner")).exclude(body="")
            .order_by("-timestamp").values_list("timestamp", flat=True).first())
    if last and now - last > LOST_AFTER:
        return "lost"
    if last and now - last > DORMANT_AFTER:
        return "dormant"
    if profile.shared_property_ids:
        return "shortlisting"
    slots = profile.slots or {}
    if any(slots.get(k) not in (None, "", []) for k in ("city", "max_price", "bedrooms", "property_type", "areas")):
        return "discovery"
    return "new"


def update_stage(conv, profile: CustomerProfile, intent: str = "") -> str:
    stage = compute_stage(conv, profile, intent)
    if stage != profile.stage:
        CustomerProfile.objects.filter(pk=profile.pk).update(stage=stage, stage_changed_at=timezone.now())
        profile.stage = stage
    return stage


def learn_active_hours(conv, profile: CustomerProfile):
    stamps = list(conv.message_qs().exclude(sender__in=("agent", "owner")).exclude(body="")
                  .order_by("-timestamp").values_list("timestamp", flat=True)[:200])
    if len(stamps) < 3:
        return
    hist = {}
    for ts in stamps:
        h = timezone.localtime(ts).hour
        hist[str(h)] = hist.get(str(h), 0) + 1
    CustomerProfile.objects.filter(pk=profile.pk).update(active_hours=hist)


def best_send_hour(profile: CustomerProfile, default: int = 11, quiet=(21, 9)) -> int:
    hist = {int(k): v for k, v in (profile.active_hours or {}).items()}
    start, end = quiet
    allowed = [h for h in range(24) if not (h >= start or h < end)]
    if not hist:
        return default
    scored = sorted(allowed, key=lambda h: -(hist.get(h, 0) + 0.5 * hist.get((h - 1) % 24, 0) + 0.5 * hist.get((h + 1) % 24, 0)))
    return scored[0] if scored else default
