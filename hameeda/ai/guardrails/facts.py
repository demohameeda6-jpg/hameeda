import re
from dataclasses import dataclass, field

from ..rag.documents import public_link

BHK_RE = re.compile(r"(\d{1,2})\s*(?:-|\s)?(?:bhk|b\.h\.k|bed(?:room)?s?|br)\b", re.IGNORECASE)
AREA_RE = re.compile(r"(\d{3,6}(?:,\d{3})?)\s*(?:sq\.?\s?ft|sqft|square feet|sq feet)\b", re.IGNORECASE)
BATH_RE = re.compile(r"(\d{1,2})\s*(?:bath(?:room)?s?|washrooms?|toilets?)\b", re.IGNORECASE)
PARK_RE = re.compile(r"(\d{1,2})\s*(?:car\s*)?(?:parking|parking spaces?|car parks?)\b", re.IGNORECASE)
FLOOR_RE = re.compile(r"\b(?:on the\s+)?(\d{1,3})(?:st|nd|rd|th)\s+floor\b", re.IGNORECASE)
AMENITY_WORDS = {
    "swimming pool": ("pool", "swimming"), "gym": ("gym", "fitness"), "lift": ("lift", "elevator"),
    "power backup": ("power backup", "generator", "backup"), "clubhouse": ("club",), "garden": ("garden", "park", "lawn"),
    "security": ("security", "cctv", "guard", "gated"), "modular kitchen": ("modular",), "furnished": ("furnished",),
    "balcony": ("balcony", "balconies"), "terrace": ("terrace",), "basement": ("basement",),
}
CLAIM_AMENITY_RE = re.compile(r"\b(?:has|have|with|comes with|includes?|offers?|features?)\b([^.!?\n]{0,80})", re.IGNORECASE)
NEGATION_RE = re.compile(r"\b(no|not|without|doesn'?t|does not|isn'?t)\b", re.IGNORECASE)


@dataclass
class FactReport:
    issues: list = field(default_factory=list)
    checked: int = 0

    @property
    def ok(self):
        return not self.issues


def _num(s):
    return int(str(s).replace(",", ""))


def _segments(text, props):
    anchors = []
    for p in props:
        for a in {public_link(p).lower(), (p.title or "").lower()}:
            if len(a) >= 6:
                anchors.append((a, p))
    segs, current = {}, None
    mentioned = set()
    pre = []
    for line in re.split(r"(?<=[.!?])\s+|\n", text):
        low = line.lower()
        hit = next((p for a, p in anchors if a in low), None)
        if hit is not None:
            current = hit
            mentioned.add(hit.pk)
        if current is None:
            pre.append(line)
            continue
        segs.setdefault(current.pk, (current, []))[1].append(line)
    if pre and len(mentioned) == 1:
        pid = next(iter(mentioned))
        segs[pid][1][:0] = pre
    return segs


def _listing_text(p):
    return " ".join([p.title or "", p.description or "", p.amenities or "", p.address or ""]).lower()


def check(text: str, props) -> FactReport:
    report = FactReport()
    props = [p for p in props if p is not None]
    if not text or not props:
        return report
    for pid, (p, chunks) in _segments(text, props).items():
        seg = " ".join(chunks)
        report.checked += 1
        for m in BHK_RE.finditer(seg):
            if p.bedrooms is not None and _num(m.group(1)) != p.bedrooms and p.bedrooms > 0:
                report.issues.append(f"'{p.title}' has {p.bedrooms} bedrooms, not {m.group(1)}.")
                break
        for m in AREA_RE.finditer(seg):
            if p.area_sqft and abs(_num(m.group(1)) - p.area_sqft) / p.area_sqft > 0.03:
                report.issues.append(f"'{p.title}' is {p.area_sqft} sqft, not {m.group(1)} sqft.")
                break
        for m in BATH_RE.finditer(seg):
            if p.bathrooms and _num(m.group(1)) != p.bathrooms:
                report.issues.append(f"'{p.title}' has {p.bathrooms} bathrooms, not {m.group(1)}.")
                break
        for m in PARK_RE.finditer(seg):
            if _num(m.group(1)) != (p.parking_spaces or 0):
                report.issues.append(f"'{p.title}' has {p.parking_spaces or 0} parking spaces, not {m.group(1)}.")
                break
        for m in FLOOR_RE.finditer(seg):
            if p.floor and re.sub(r"\D", "", p.floor) and re.sub(r"\D", "", p.floor) != m.group(1):
                report.issues.append(f"'{p.title}' is on floor {p.floor}, not floor {m.group(1)}.")
                break
        listing = _listing_text(p)
        for cm in CLAIM_AMENITY_RE.finditer(seg):
            clause = cm.group(1).lower()
            if NEGATION_RE.search(seg[max(0, cm.start() - 25):cm.end()]):
                continue
            for amenity, words in AMENITY_WORDS.items():
                if any(re.search(rf"\b{re.escape(w)}", clause) for w in words) and not any(w in listing for w in words):
                    report.issues.append(f"Nothing in the listing '{p.title}' says it has {amenity}. Do not claim it; say you will check.")
                    break
    report.issues = list(dict.fromkeys(report.issues))[:5]
    return report
