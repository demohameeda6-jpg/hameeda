from django.conf import settings
from django.utils import timezone

STALE_DAYS = 30

CURRENCY_BY_COUNTRY = {
    "uae": "AED", "united arab emirates": "AED", "dubai": "AED", "india": "INR", "saudi arabia": "SAR",
    "qatar": "QAR", "united states": "USD", "usa": "USD", "us": "USD", "united kingdom": "GBP", "uk": "GBP",
    "canada": "CAD", "australia": "AUD", "singapore": "SGD",
}


def currency_for(country: str) -> str:
    return CURRENCY_BY_COUNTRY.get((country or "").strip().lower(), "")


def indian_words(amount: float) -> str:
    if amount >= 1e7:
        return f"{amount / 1e7:.2f}".rstrip("0").rstrip(".") + " crore"
    if amount >= 1e5:
        return f"{amount / 1e5:.2f}".rstrip("0").rstrip(".") + " lakh"
    return f"{int(amount):,}"


def money(p) -> str:
    cur = currency_for(p.country)
    try:
        value = float(p.price)
        amount = f"{int(value):,}"
        if cur == "INR" and value >= 1e5:
            amount += f" ({indian_words(value)})"
    except (TypeError, ValueError):
        amount = str(p.price)
    return f"{cur} {amount}".strip()


def public_link(p) -> str:
    return f"{settings.SITE_URL.rstrip('/')}/view/{p.uuid}"


def document(p) -> str:
    parts = [
        p.title,
        f"{p.get_property_type_display()} for {p.get_listing_type_display().lower()}",
        ", ".join(x for x in (p.address, p.city, p.state, p.country) if x),
        f"price {money(p)}",
    ]
    if p.bedrooms is not None:
        parts.append("studio" if p.bedrooms == 0 else f"{p.bedrooms} BHK {p.bedrooms} bedroom")
    if p.bathrooms:
        parts.append(f"{p.bathrooms} bathroom")
    if p.area_sqft:
        parts.append(f"{p.area_sqft} sqft")
    if p.parking_spaces:
        parts.append(f"{p.parking_spaces} parking")
    if getattr(p, "floor", ""):
        parts.append(f"floor {p.floor}")
    if getattr(p, "amenities", ""):
        parts.append("amenities: " + ", ".join(a.strip() for a in p.amenities.replace("\n", ",").split(",") if a.strip()))
    desc = " ".join((p.description or "").split())
    if desc:
        parts.append(desc[:1200])
    return " | ".join(x for x in parts if x)


def prompt_line(p, desc_chars: int = 160) -> str:
    bits = [f"ID: P{p.pk}", f"Title: {p.title}",
            f"Location: {', '.join(x for x in (p.address, p.city, p.state) if x)}",
            f"Price: {money(p)}" + (" per month" if p.listing_type == "rent" else ""),
            f"Type: {p.property_type} for {p.listing_type}"]
    if p.bedrooms is not None:
        bits.append("Bedrooms: " + ("Studio" if p.bedrooms == 0 else str(p.bedrooms)))
    if p.bathrooms:
        bits.append(f"Bathrooms: {p.bathrooms}")
    if p.area_sqft:
        bits.append(f"Area: {p.area_sqft} sqft")
    if p.parking_spaces:
        bits.append(f"Parking: {p.parking_spaces}")
    if getattr(p, "amenities", ""):
        bits.append("Amenities: " + ", ".join(a.strip() for a in p.amenities.replace("\n", ",").split(",") if a.strip())[:160])
    if p.status and p.status != "available":
        bits.append(f"Status: {p.status}")
    elif getattr(p, "updated_at", None):
        days = (timezone.now() - p.updated_at).days
        if days >= STALE_DAYS:
            bits.append(f"Availability: not confirmed in {days} days")
    desc = " ".join((p.description or "").split())
    if desc:
        bits.append("About: " + desc[:desc_chars].rstrip() + ("..." if len(desc) > desc_chars else ""))
    bits.append(f"Link: {public_link(p)}")
    return "- " + " | ".join(bits)
