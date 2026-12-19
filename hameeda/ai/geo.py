import math
from datetime import timedelta

from django.utils import timezone

EARTH_KM = 6371.0088


def haversine_km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


def bbox(lat, lng, radius_km):
    dlat = radius_km / 111.32
    dlng = radius_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    return lat - dlat, lat + dlat, lng - dlng, lng + dlng


def nearest(owner_id, lat, lng, radius_km=15.0, limit=5, filters=None):
    from app.models import Property
    lo_lat, hi_lat, lo_lng, hi_lng = bbox(lat, lng, radius_km)
    qs = Property.objects.filter(owner_id=owner_id, status="available", latitude__isnull=False, longitude__isnull=False,
                                 latitude__gte=lo_lat, latitude__lte=hi_lat, longitude__gte=lo_lng, longitude__lte=hi_lng)
    f = filters or {}
    if f.get("listing_type"):
        qs = qs.filter(listing_type=f["listing_type"])
    if f.get("property_type"):
        qs = qs.filter(property_type=f["property_type"])
    if f.get("max_price"):
        qs = qs.filter(price__lte=f["max_price"] * 1.1)
    scored = []
    for p in qs[:2000]:
        d = haversine_km(lat, lng, float(p.latitude), float(p.longitude))
        if d <= radius_km:
            scored.append((d, p))
    scored.sort(key=lambda x: x[0])
    return [(p, round(d, 1)) for d, p in scored[:limit]]


def recent_location(conv, minutes=60):
    from hameeda.channels.models import InboundLocation
    return InboundLocation.objects.filter(conversation=conv, created_at__gte=timezone.now() - timedelta(minutes=minutes)).order_by("-created_at").first()
