import logging
import re
import uuid

logger = logging.getLogger(__name__)

PREFIX = "hmd:"
PAYLOAD_RE = re.compile(r"^hmd:(book|more|agent|details|slot):?([0-9a-fA-F-]{0,36})(?::(\d{12}))?$")


def build(action: str, prop=None, extra: str = "") -> str:
    ref = str(prop.uuid) if prop is not None else ""
    return f"{PREFIX}{action}:{ref}" + (f":{extra}" if extra else "")


def resolve(owner, payload: str):
    m = PAYLOAD_RE.match(payload or "")
    if not m:
        return None
    action, ref, extra = m.group(1), m.group(2), m.group(3)
    prop = None
    if ref:
        from app.models import Property
        try:
            prop = Property.objects.filter(owner=owner, uuid=uuid.UUID(ref)).first()
        except ValueError:
            prop = None
    title = prop.title if prop else "that property"
    if action == "book":
        return f"I'd like to book a visit to {title}."
    if action == "more":
        if prop is None:
            return "Can you show me more options?"
        bits = [prop.get_property_type_display()]
        if prop.bedrooms:
            bits.append(f"{prop.bedrooms} BHK")
        if prop.city:
            bits.append(f"in {prop.city}")
        return f"Show me more options similar to {title} ({' '.join(bits)}, around the same price)."
    if action == "details":
        return f"Tell me more about {title}."
    if action == "agent":
        return "I want to talk to the agent."
    if action == "slot" and extra:
        from datetime import datetime
        try:
            when = datetime.strptime(extra, "%Y%m%d%H%M")
            return f"Please book the visit to {title} on {when:%A %d %B at %I:%M %p}."
        except ValueError:
            return None
    return None
