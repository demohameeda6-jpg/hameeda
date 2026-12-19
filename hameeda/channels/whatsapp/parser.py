from ..base import InboundEvent
from ..store import ts_from_epoch

SKIP_TYPES = {"reaction", "unsupported", "edit", "revoke", "system", "request_welcome", "ephemeral"}
MEDIA_TYPES = {"image", "audio", "video", "document", "sticker", "voice"}


def _text_of(msg):
    t = msg.get("type")
    if t == "text":
        return (msg.get("text") or {}).get("body", ""), True
    if t == "button":
        return (msg.get("button") or {}).get("text", ""), True
    if t == "interactive":
        inter = msg.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        return reply.get("title", ""), True
    if t in MEDIA_TYPES:
        media = msg.get(t) or {}
        caption = (media.get("caption") or "").strip()
        return (caption or f"[{t}]"), bool(caption)
    if t == "location":
        loc = msg.get("location") or {}
        parts = [loc.get("name"), loc.get("address")]
        label = ", ".join(p for p in parts if p) or f"{loc.get('latitude')},{loc.get('longitude')}"
        return f"[location: {label}]", True
    if t == "contacts":
        c = (msg.get("contacts") or [{}])[0]
        name = (c.get("name") or {}).get("formatted_name", "")
        phones = ", ".join(p.get("phone", "") for p in c.get("phones", []))
        return f"[shared contact: {name} {phones}]".strip(), True
    return f"[{t}]", False


def parse_change(field, value, account, own_number=""):
    events = []
    if field == "messages":
        names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in value.get("contacts", [])}
        for msg in value.get("messages", []):
            sender = str(msg.get("from", ""))
            if not sender or sender == own_number or msg.get("type") in SKIP_TYPES:
                continue
            text, answerable = _text_of(msg)
            media = []
            if msg.get("type") in MEDIA_TYPES:
                m = msg.get(msg["type"]) or {}
                media.append({"id": m.get("id"), "mime_type": m.get("mime_type", ""), "sha256": m.get("sha256", ""),
                              "caption": m.get("caption", ""), "type": msg["type"]})
            payload = ""
            if msg.get("type") == "interactive":
                inter = msg.get("interactive") or {}
                payload = (inter.get("button_reply") or inter.get("list_reply") or {}).get("id", "")
            elif msg.get("type") == "button":
                payload = (msg.get("button") or {}).get("payload", "")
            location = {}
            if msg.get("type") == "location":
                loc = msg.get("location") or {}
                try:
                    location = {"lat": float(loc.get("latitude")), "lng": float(loc.get("longitude")),
                                "name": str(loc.get("name") or "")[:200], "address": str(loc.get("address") or "")[:300]}
                except (TypeError, ValueError):
                    location = {}
            events.append(InboundEvent(
                kind="message", account=account, sender=sender, text=text, external_id=msg.get("id", ""),
                timestamp=ts_from_epoch(msg.get("timestamp")), profile_name=names.get(sender, ""),
                answerable=answerable, media=media, reply_to=(msg.get("context") or {}).get("id", ""), payload=payload,
                location=location, raw=msg))
        for st in value.get("statuses", []):
            err = (st.get("errors") or [{}])[0]
            events.append(InboundEvent(
                kind="status", account=account, external_id=st.get("id", ""), status=st.get("status", ""),
                recipient=str(st.get("recipient_id", "")), timestamp=ts_from_epoch(st.get("timestamp")),
                error_code=str(err.get("code", "") or ""), error_title=str(err.get("title", "") or ""), raw=st))
    elif field == "smb_message_echoes":
        for echo in value.get("message_echoes", []):
            kind = echo.get("type")
            text = (echo.get(kind) or {}).get("body") if kind == "text" else None
            events.append(InboundEvent(kind="echo", account=account, recipient=str(echo.get("to", "")),
                                       text=text or f"[{kind}]", external_id=echo.get("id", ""),
                                       timestamp=ts_from_epoch(echo.get("timestamp")), raw=echo))
    elif field == "history":
        events.append(InboundEvent(kind="history", account=account, raw=value))
    elif field == "message_template_status_update":
        events.append(InboundEvent(kind="template_status", account=account, raw=value))
    elif field == "smb_app_state_sync":
        events.append(InboundEvent(kind="contacts_sync", account=account, raw=value))
    return events
