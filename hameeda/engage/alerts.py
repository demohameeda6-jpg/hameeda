import logging
from datetime import timedelta

from django.db import IntegrityError
from django.utils import timezone

from hameeda.ai.rag.documents import money, public_link

from .models import ListingAlert

logger = logging.getLogger(__name__)

ACTIVE_WITHIN = timedelta(days=60)
PER_CONTACT_GAP = timedelta(days=3)
MAX_ALERTS_PER_LISTING = 200
THRESHOLD = 0.7


def match_score(slots: dict, p) -> float:
    if not slots:
        return 0.0
    checks, score = 0, 0.0
    city = (slots.get("city") or "").lower()
    areas = [a.lower() for a in (slots.get("areas") or [])]
    loc_text = " ".join([p.city or "", p.address or "", p.title or ""]).lower()
    if city or areas:
        checks += 1
        if (city and city in loc_text) or any(a in loc_text for a in areas):
            score += 1
        else:
            return 0.0
    if slots.get("listing_type"):
        checks += 1
        if slots["listing_type"] != p.listing_type:
            return 0.0
        score += 1
    if slots.get("property_type"):
        checks += 1
        score += 1 if slots["property_type"] == p.property_type else 0
    price = float(p.price or 0)
    hi, lo = slots.get("max_price"), slots.get("min_price")
    if hi or lo:
        checks += 1
        if hi and price > float(hi) * 1.1:
            return 0.0
        if lo and price < float(lo) * 0.85:
            score += 0.3
        else:
            score += 1
    beds, min_beds = slots.get("bedrooms"), slots.get("min_bedrooms")
    if beds is not None or min_beds is not None:
        checks += 1
        if p.bedrooms is None:
            score += 0.5
        elif beds is not None:
            score += 1 if p.bedrooms == int(beds) else (0.4 if abs(p.bedrooms - int(beds)) == 1 else 0)
        else:
            score += 1 if p.bedrooms >= int(min_beds) else 0
    if checks < 2:
        return 0.0
    return round(score / checks, 3)


def candidates(prop):
    from django.db.models import Q

    from hameeda.ai.models import CustomerProfile
    owner = prop.owner
    since = timezone.now() - ACTIVE_WITHIN
    return (CustomerProfile.objects.select_related("conversation")
            .filter(updated_at__gte=since, opted_out=False)
            .exclude(stage__in=("lost", "closing"))
            .filter(Q(conversation__whatsapp_channel__user=owner) | Q(conversation__instagram_channel__user=owner)
                    | Q(conversation__email_channel__user=owner))
            .exclude(conversation__ai_paused=True))


def alert_text(prop, profile):
    name = (profile.name or "").split(" ")[0]
    hi = f"Hi {name}! " if name else "Hi! "
    bits = [money(prop)]
    if prop.bedrooms:
        bits.append(f"{prop.bedrooms} BHK")
    if prop.area_sqft:
        bits.append(f"{prop.area_sqft} sqft")
    loc = ", ".join(x for x in (prop.address, prop.city) if x)
    return (f"{hi}A new listing just came in that fits what you were looking for: {prop.title} in {loc} ({', '.join(bits)}).\n"
            f"{public_link(prop)}\nWould you like to see it?")


def run(prop) -> dict:
    from .engine import deliver
    if prop.status != "available" or not prop.owner_id:
        return {"skipped": "not available"}
    stats = {"matched": 0, "sent": 0, "skipped": 0}
    recent_cut = timezone.now() - PER_CONTACT_GAP
    seen_contacts = set()
    for profile in candidates(prop)[:5000]:
        if stats["matched"] >= MAX_ALERTS_PER_LISTING:
            break
        score = match_score(profile.slots or {}, prop)
        if score < THRESHOLD:
            continue
        if profile.contact_id and profile.contact_id in seen_contacts:
            continue
        conv = profile.conversation
        if ListingAlert.objects.filter(conversation=conv, created_at__gte=recent_cut).exists():
            stats["skipped"] += 1
            continue
        stats["matched"] += 1
        try:
            alert = ListingAlert.objects.create(conversation=conv, property=prop, score=score)
        except IntegrityError:
            continue
        text = alert_text(prop, profile)
        out, mode, why = deliver(conv, text, "template_ok", "listing_alert", f"alert:{conv.pk}:{prop.pk}", origin="followup",
                                 template_values=[(profile.name or "there").split(" ")[0], prop.title, money(prop), public_link(prop)],
                                 profile=profile)
        ListingAlert.objects.filter(pk=alert.pk).update(outbound=out, mode=mode, status="sent" if out else "skipped")
        if out:
            stats["sent"] += 1
            if profile.contact_id:
                seen_contacts.add(profile.contact_id)
            from hameeda.ai.memory import profile as prof
            prof.update(conv, shared_ids=[prop.pk])
        else:
            stats["skipped"] += 1
            logger.info("listing alert for conversation %s skipped: %s", conv.pk, why)
    return stats
