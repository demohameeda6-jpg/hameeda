import json
import logging
import re
import uuid as uuidlib

from django.conf import settings
from django.db.models import Count, Max, Min, Q

from .models import Property

logger = logging.getLogger(__name__)


TOP_N = 10
DESC_CHARS = 160
HISTORY_FOR_FILTERS = 8
MAX_SHARED = 5
MAX_KEYWORDS = 8

CURRENCY_BY_COUNTRY = {
    "uae": "AED", "united arab emirates": "AED", "dubai": "AED",
    "india": "INR", "saudi arabia": "SAR", "qatar": "QAR",
    "united states": "USD", "usa": "USD", "us": "USD",
    "united kingdom": "GBP", "uk": "GBP", "canada": "CAD",
    "australia": "AUD", "singapore": "SGD",
}

PROPERTY_TYPES = {c[0] for c in Property.PROPERTY_TYPE_CHOICES}
LISTING_TYPES = {c[0] for c in Property.LISTING_TYPE_CHOICES}

_STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "in", "on", "at", "to", "of", "with", "is",
    "are", "i", "me", "my", "you", "your", "we", "can", "could", "would", "please",
    "hi", "hello", "hey", "thanks", "thank", "want", "need", "looking", "show", "any",
    "have", "has", "do", "does", "what", "which", "how", "much", "about", "some",
    "property", "properties", "available", "interested", "like", "get", "give", "tell",
}


def currency_for(country):
    return CURRENCY_BY_COUNTRY.get((country or "").strip().lower(), "")


def _money(p):
    cur = currency_for(p.country)
    try:
        amount = f"{int(p.price):,}"
    except (TypeError, ValueError):
        amount = str(p.price)
    return f"{cur} {amount}".strip()


STALE_DAYS = 30


def property_line(p, site_url):
    bits = [f"Title: {p.title}", f"Location: {', '.join(x for x in (p.address, p.city, p.state) if x)}"]
    bits.append(f"Price: {_money(p)}" + (" /rent" if p.listing_type == "rent" else ""))
    bits.append(f"Type: {p.property_type} for {p.listing_type}")
    if p.bedrooms is not None:
        bits.append("Bedrooms: " + ("Studio" if p.bedrooms == 0 else str(p.bedrooms)))
    if p.bathrooms:
        bits.append(f"Bathrooms: {p.bathrooms}")
    if p.area_sqft:
        bits.append(f"Area: {p.area_sqft} sqft")
    if p.status and p.status != "available":
        bits.append(f"Status: {p.status}")
    elif getattr(p, "updated_at", None):
        from django.utils import timezone
        days = (timezone.now() - p.updated_at).days
        if days >= STALE_DAYS:
            bits.append(f"Availability: not confirmed in {days} days")
    desc = " ".join((p.description or "").split())
    if desc:
        bits.append("About: " + (desc[:DESC_CHARS].rstrip() + ("..." if len(desc) > DESC_CHARS else "")))
    bits.append(f"Link: {site_url}/view/{p.uuid}")
    return "- " + " | ".join(bits)


def _to_number(v):
    if v in (None, "", "null"):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fallback_keywords(text):
    words = re.split(r"[\s,.;:!?()\[\]{}\"'/\\|<>@#$%^&*+=~`\u0964\u061f\u060c\u3001\u3002\uff0c-]+", (text or "").lower())
    out = []
    for w in words:
        if 3 <= len(w) <= 30 and w not in _STOPWORDS and w not in out:
            out.append(w)
    return out[:MAX_KEYWORDS]


def extract_filters(conversation_history):
    last_user = next((m["content"] for m in reversed(conversation_history) if m.get("role") == "user"), "")
    fallback = {"keywords": _fallback_keywords(last_user)}
    if not conversation_history:
        return fallback
    try:
        from hameeda.ai.nlu.slots import extract
        s = extract(conversation_history)
    except Exception as exc:
        logger.warning("Filter extraction failed, using keyword fallback: %s", exc)
        return fallback
    return {
        "city": s.city, "state": None,
        "property_type": s.property_type if s.property_type in PROPERTY_TYPES else None,
        "listing_type": s.listing_type if s.listing_type in LISTING_TYPES else None,
        "min_price": s.min_price, "max_price": s.max_price,
        "bedrooms": s.bedrooms, "min_bedrooms": s.min_bedrooms,
        "keywords": s.keywords or fallback["keywords"],
    }


def _apply(qs, f, use_keywords=True, use_beds=True, price_slack=0.0):
    if f.get("city"):
        qs = qs.filter(Q(city__icontains=f["city"]) | Q(address__icontains=f["city"]))
    if f.get("state"):
        qs = qs.filter(Q(state__icontains=f["state"]) | Q(city__icontains=f["state"]))
    if f.get("property_type"):
        qs = qs.filter(property_type=f["property_type"])
    if f.get("listing_type"):
        qs = qs.filter(listing_type=f["listing_type"])
    if f.get("min_price") is not None:
        qs = qs.filter(price__gte=f["min_price"] * (1 - price_slack))
    if f.get("max_price") is not None:
        qs = qs.filter(price__lte=f["max_price"] * (1 + price_slack))
    if use_beds:
        if f.get("bedrooms") is not None:
            qs = qs.filter(bedrooms=int(f["bedrooms"]))
        if f.get("min_bedrooms") is not None:
            qs = qs.filter(bedrooms__gte=int(f["min_bedrooms"]))
    if use_keywords and f.get("keywords"):
        q = Q()
        for kw in f["keywords"]:
            q |= (Q(title__icontains=kw) | Q(description__icontains=kw)
                  | Q(address__icontains=kw) | Q(city__icontains=kw))
        qs = qs.filter(q)
    return qs


def search_properties(user, filters, limit=TOP_N):
    base = Property.objects.filter(owner=user, status="available")
    max_price = filters.get("max_price")
    min_price = filters.get("min_price")

    def order(qs):
        price_order = "-price" if max_price is not None else "price"
        qs = qs.order_by("-is_featured", price_order, "id")
        return list(qs[:limit])

    attempts = [
        ("exact match", dict(use_keywords=True, use_beds=True, price_slack=0.0)),
        ("budget stretched +15%", dict(use_keywords=True, use_beds=True, price_slack=0.15)),
        ("ignoring keywords", dict(use_keywords=False, use_beds=True, price_slack=0.15)),
        ("ignoring bedrooms", dict(use_keywords=False, use_beds=False, price_slack=0.15)),
    ]
    for label, kw in attempts:
        if label.startswith("budget") and max_price is None and min_price is None:
            continue
        results = order(_apply(base, filters, **kw))
        if results:
            return results, label

    return order(base), "no close match - showing featured listings"


def catalogue_summary(user):
    qs = Property.objects.filter(owner=user, status="available")
    agg = qs.aggregate(total=Count("id"), lo=Min("price"), hi=Max("price"))
    if not agg["total"]:
        return None
    cities = list(qs.values("city").annotate(n=Count("id")).order_by("-n")[:15])
    types = list(qs.values("property_type").annotate(n=Count("id")).order_by("-n"))
    sample = qs.first()
    cur = currency_for(sample.country) if sample else ""
    city_txt = ", ".join("%s (%d)" % (c["city"], c["n"]) for c in cities)
    type_txt = ", ".join("%s (%d)" % (t["property_type"], t["n"]) for t in types)
    return (
        "Total available listings: %d. Price range: %s %s to %s %s. Cities: %s. Types: %s."
        % (agg["total"], cur, format(int(agg["lo"]), ","), cur, format(int(agg["hi"]), ","), city_txt, type_txt)
    )


_VIEW_LINK = re.compile(r"/view/([0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12})")


def previously_shared(user, conversation_history, exclude_ids=()):
    uuids = []
    for m in reversed(conversation_history or []):
        if m.get("role") != "assistant":
            continue
        for u in reversed(_VIEW_LINK.findall(str(m.get("content") or ""))):
            if u not in uuids:
                uuids.append(u)
    if not uuids:
        return []
    found = {str(p.uuid): p for p in Property.objects.filter(owner=user, uuid__in=uuids[:MAX_SHARED * 2])
             if p.id not in exclude_ids}
    ordered = [found[u] for u in (str(uuidlib.UUID(x)) for x in uuids) if u in found]
    return ordered[:MAX_SHARED]


def describe_filters(f):
    bits = []
    if f.get("listing_type"):
        bits.append(f"for {f['listing_type']}")
    if f.get("property_type"):
        bits.append(f["property_type"])
    if f.get("bedrooms") is not None:
        bits.append("studio" if int(f["bedrooms"]) == 0 else f"{int(f['bedrooms'])} BHK")
    elif f.get("min_bedrooms") is not None:
        bits.append(f"{int(f['min_bedrooms'])}+ BHK")
    place = ", ".join(x for x in (f.get("city"), f.get("state")) if x)
    if place:
        bits.append(f"in {place}")
    if f.get("min_price") is not None and f.get("max_price") is not None:
        bits.append(f"budget {int(f['min_price']):,} to {int(f['max_price']):,}")
    elif f.get("max_price") is not None:
        bits.append(f"budget up to {int(f['max_price']):,}")
    elif f.get("min_price") is not None:
        bits.append(f"budget from {int(f['min_price']):,}")
    if f.get("keywords"):
        bits.append("keywords: " + ", ".join(f["keywords"]))
    return ", ".join(bits)


def build_property_context(user, conversation_history):
    filters = extract_filters(conversation_history)
    results, how = search_properties(user, filters)
    summary = catalogue_summary(user)
    total_available = Property.objects.filter(owner=user, status="available").count()
    if summary is None:
        return "No properties available.", filters, 0
    shared = previously_shared(user, conversation_history, exclude_ids={p.id for p in results})
    lines = [property_line(p, settings.SITE_URL) for p in results]
    text = (
        f"CATALOGUE OVERVIEW: {summary}\n\n"
        f"BEST MATCHES FOR THIS CUSTOMER ({how}; showing {len(results)}{', more exist in the catalogue' if total_available > len(results) else ''}):\n"
        + "\n".join(lines)
    )
    if shared:
        text += ("\n\nALREADY SHARED EARLIER IN THIS CHAT (the customer may be referring to these):\n"
                 + "\n".join(property_line(p, settings.SITE_URL) for p in shared))
    wants = describe_filters(filters)
    if wants:
        text += f"\n\nWHAT THE CUSTOMER WANTS SO FAR (auto-detected, double-check against the chat): {wants}"
    logger.info("Property search filters=%s -> %d results (%s), %d shared earlier", filters, len(results), how, len(shared))
    return text, filters, len(results)