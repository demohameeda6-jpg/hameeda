import logging
from datetime import timezone as dt_tz
from html import escape
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.utils import timezone

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

SUBJECTS = {
    "booked": "Your visit is booked: {when}",
    "rescheduled": "Your visit has been moved: {when}",
    "cancelled": "Your visit has been cancelled: {when}",
}
INTROS = {
    "booked": "your visit is confirmed. Here are the details:",
    "rescheduled": "your visit has been moved to a new time. Here are the updated details:",
    "cancelled": "your visit below has been cancelled. If you would like a new time, just reply to this email.",
}


def clean_email(value):
    value = (value or "").strip().strip("<>").strip()[:254]
    if not value:
        return ""
    try:
        validate_email(value)
    except ValidationError:
        return ""
    return value


def _agent(b):
    from .models import AgentProfile, AgentSettings
    u = b.user
    prof = AgentProfile.objects.filter(user=u).first()
    ai = AgentSettings.objects.filter(user=u).first()
    name = (prof.display_name if prof else "") or u.get_full_name() or (ai.agent_name if ai else "") or u.username
    agency = prof.agency if prof else ""
    phone = prof.phone if prof else ""
    if not phone:
        try:
            from .models import WhatsAppChannel
            ch = WhatsAppChannel.objects.filter(user=u).exclude(display_phone_number="").first()
            phone = ch.display_phone_number if ch else ""
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            phone = ""
    return name, agency, phone, (u.email or "")


def _location(b):
    p = b.listing
    if not p:
        return ""
    parts = [getattr(p, "address", ""), getattr(p, "city", ""), getattr(p, "state", "")]
    return ", ".join(x.strip() for x in parts if x and x.strip())


def _property_url(b):
    if not b.listing_id:
        return ""
    try:
        from django.urls import reverse
        return settings.SITE_URL + reverse("property_detail", args=[b.listing.uuid])
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return ""


def _title(b, agent_name):
    return f"{b.property_title or 'Property visit'} with {agent_name}"


def _description(b, agent):
    name, agency, phone, email = agent
    lines = [f"Meeting with {name}" + (f" ({agency})" if agency else "")]
    if phone:
        lines.append(f"Phone / WhatsApp: {phone}")
    if email:
        lines.append(f"Email: {email}")
    url = _property_url(b)
    if url:
        lines.append(f"Property: {url}")
    if b.notes:
        lines += ["", b.notes]
    return "\n".join(lines)


def _utc(dt):
    return dt.astimezone(dt_tz.utc).strftime("%Y%m%dT%H%M%SZ")


def google_calendar_link(b):
    agent = _agent(b)
    q = {
        "action": "TEMPLATE",
        "text": _title(b, agent[0]),
        "dates": f"{_utc(b.start_at)}/{_utc(b.end_at)}",
        "details": _description(b, agent),
        "ctz": str(timezone.get_default_timezone()),
    }
    loc = _location(b)
    if loc:
        q["location"] = loc
    return "https://calendar.google.com/calendar/render?" + urlencode(q)


def _ics_text(value):
    return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line):
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        c = ch.encode("utf-8")
        if len(cur) + len(c) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += c
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def uid(b):
    host = settings.SITE_URL.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0] or "hameeda"
    return f"hameeda-booking-{b.pk}@{host}"


def build_ics(b, cancelled=False):
    agent = _agent(b)
    organizer = settings.DEFAULT_FROM_EMAIL
    now = timezone.now()
    lines = [
        "BEGIN:VCALENDAR",
        "PRODID:-//Hameeda//Bookings//EN",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        f"METHOD:{'CANCEL' if cancelled else 'REQUEST'}",
        "BEGIN:VEVENT",
        f"UID:{uid(b)}",
        f"SEQUENCE:{int(now.timestamp()) - 1_700_000_000}",
        f"DTSTAMP:{_utc(now)}",
        f"DTSTART:{_utc(b.start_at)}",
        f"DTEND:{_utc(b.end_at)}",
        f"SUMMARY:{_ics_text(_title(b, agent[0]))}",
        f"DESCRIPTION:{_ics_text(_description(b, agent))}",
        f"ORGANIZER;CN={_ics_text(agent[0])}:mailto:{organizer}",
        f"ATTENDEE;CN={_ics_text(b.customer_name or 'Guest')};ROLE=REQ-PARTICIPANT;"
        f"PARTSTAT={'DECLINED' if cancelled else 'ACCEPTED'};RSVP=FALSE:mailto:{b.customer_email}",
        f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
        "TRANSP:OPAQUE",
    ]
    loc = _location(b)
    if loc:
        lines.append(f"LOCATION:{_ics_text(loc)}")
    url = _property_url(b)
    if url:
        lines.append(f"URL:{url}")
    if not cancelled:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Reminder", "TRIGGER:-PT1H", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


class _InviteEmail(EmailMultiAlternatives):

    def _create_mime_attachment(self, content, mimetype):
        if mimetype.startswith("text/calendar"):
            from django.core.mail.message import SafeMIMEText
            part = SafeMIMEText(content, "calendar", "utf-8")
            method = mimetype.split("method=", 1)[-1] if "method=" in mimetype else "REQUEST"
            part.set_param("method", method)
            return part
        return super()._create_mime_attachment(content, mimetype)


def google_invite_sent(b):
    from . import gcal
    return bool(b.google_event_id and clean_email(b.customer_email) and gcal.connection_for(b.user))


def _bodies(b, what, when, add_link, google_sent):
    name, agency, phone, email = agent = _agent(b)
    hello = f"Hi {b.customer_name}," if b.customer_name else "Hi,"
    rows = [("When", when), ("Duration", f"{b.duration_minutes} minutes")]
    if b.property_title:
        rows.append(("Property", b.property_title))
    loc = _location(b)
    if loc:
        rows.append(("Address", loc))
    rows.append(("With", name + (f" ({agency})" if agency else "")))
    if phone:
        rows.append(("Phone / WhatsApp", phone))
    prop_url = _property_url(b)

    if what == "cancelled":
        cal_txt = "If it was in your calendar, it will be removed automatically."
    elif google_sent:
        cal_txt = "A Google Calendar invite has also been sent to this address, so it is already in your calendar."
    else:
        cal_txt = "The invite is attached, so your calendar app can add it. Or add it to Google Calendar here:"

    text = [hello, "", f"Thank you, {INTROS[what]}" if what != "cancelled" else f"Sorry, {INTROS[what]}", ""]
    text += [f"{k}: {v}" for k, v in rows]
    if prop_url:
        text.append(f"Property page: {prop_url}")
    text.append("")
    if cal_txt:
        text.append(cal_txt)
    if what != "cancelled" and not google_sent:
        text.append(add_link)
    if what != "cancelled":
        text += ["", "Need to change the time? Just reply to this email or message us in the same chat."]
    text += ["", "See you soon," if what != "cancelled" else "Best regards,", name + (f", {agency}" if agency else "")]

    tr = "".join(
        f'<tr><td style="padding:6px 12px 6px 0;color:#6b7280;white-space:nowrap;vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:6px 0;color:#111827;font-weight:600">{escape(v)}</td></tr>' for k, v in rows)
    button = ""
    if what != "cancelled" and not google_sent:
        button = (f'<p style="margin:20px 0"><a href="{escape(add_link)}" style="background:#1a73e8;color:#fff;'
                  'text-decoration:none;padding:10px 18px;border-radius:6px;display:inline-block;font-weight:600">'
                  'Add to Google Calendar</a></p>')
    prop_html = (f'<p style="margin:8px 0"><a href="{escape(prop_url)}" style="color:#1a73e8">View the property</a></p>'
                 if prop_url else "")
    lead = f"Thank you, {INTROS[what]}" if what != "cancelled" else f"Sorry, {INTROS[what]}"
    html = f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#111827;max-width:560px">
<p>{escape(hello)}</p>
<p>{escape(lead)}</p>
<table style="border-collapse:collapse;margin:12px 0">{tr}</table>
{prop_html}
{f'<p style="color:#374151">{escape(cal_txt)}</p>' if cal_txt else ''}
{button}
{'<p style="color:#6b7280">Need to change the time? Just reply to this email or message us in the same chat.</p>' if what != 'cancelled' else ''}
<p>{'See you soon,' if what != 'cancelled' else 'Best regards,'}<br>{escape(name)}{f', {escape(agency)}' if agency else ''}</p>
</div>"""
    return "\n".join(text), html, agent


def notify_customer(b, what, google_sent=None):
    to = clean_email(b.customer_email)
    if not to or what not in SUBJECTS:
        return False
    try:
        from .bookings import fmt_when
        when = fmt_when(b.start_at)
        if google_sent is None:
            google_sent = google_invite_sent(b)
        add_link = google_calendar_link(b)
        text, html, agent = _bodies(b, what, when, add_link, google_sent)
        sender = settings.DEFAULT_FROM_EMAIL
        msg = _InviteEmail(
            subject=SUBJECTS[what].format(when=when),
            body=text,
            from_email=sender if "<" in sender else f'"{agent[0]}" <{sender}>',
            to=[to],
            reply_to=[agent[3]] if agent[3] else None,
        )
        msg.attach_alternative(html, "text/html")
        if not google_sent:
            cancelled = what == "cancelled"
            ics = build_ics(b, cancelled=cancelled)
            method = "CANCEL" if cancelled else "REQUEST"
            msg.attach_alternative(ics, f"text/calendar;method={method}")
            msg.attach("invite.ics", ics, "application/ics")
        msg.send(fail_silently=False)
        logger.info("Booking %s: '%s' email sent to customer %s", b.pk, what, to)
        return True
    except Exception:
        logger.warning("Booking %s: could not email the customer %s", b.pk, to, exc_info=True)
        return False
