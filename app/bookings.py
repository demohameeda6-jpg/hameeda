import json
import logging
import re
from datetime import datetime, timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .booking_emails import clean_email, notify_customer
from .models import Booking, Property

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

ACTION_RE = re.compile(r"\[\[\s*(BOOK|RESCHEDULE|CANCEL|UPDATE)\b(.*?)\]\]", re.DOTALL | re.IGNORECASE)
DANGLING_RE = re.compile(r"\[\[\s*(?:BOOK|RESCHEDULE|CANCEL|UPDATE)\b.*$", re.DOTALL | re.IGNORECASE)
MAX_DAYS_AHEAD = 120
STEP = timedelta(minutes=30)


def extract_actions(text):
    actions = []

    def grab(m):
        data = {}
        raw = (m.group(2) or "").strip()
        j = re.search(r"\{.*\}", raw, re.DOTALL)
        if j:
            try:
                data = json.loads(j.group(0))
            except ValueError:
                data = {}
        actions.append({"type": m.group(1).upper(), "data": data if isinstance(data, dict) else {}})
        return ""

    clean = ACTION_RE.sub(grab, text or "")
    clean = DANGLING_RE.sub("", clean)
    return clean.strip(), actions


def _parse_when(data):
    d = str(data.get("date") or "").strip()
    t = str(data.get("time") or "").strip().upper()
    try:
        day = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return None
    for fmt in ("%H:%M", "%H.%M", "%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            tm = datetime.strptime(t, fmt).time()
            break
        except ValueError:
            continue
    else:
        return None
    return timezone.make_aware(datetime.combine(day, tm), timezone.get_default_timezone())


def _minutes(data):
    try:
        m = int(float(data.get("duration") or settings.BOOKING_DEFAULT_MINUTES))
    except (TypeError, ValueError):
        m = settings.BOOKING_DEFAULT_MINUTES
    return max(15, min(m, 240))


def fmt_when(dt):
    loc = timezone.localtime(dt)
    return f"{loc:%A, %d %B %Y} at {loc:%I:%M %p}".replace(" 0", " ")


def _busy(user, a, b, exclude=None):
    out = []
    qs = Booking.objects.filter(user=user, status="confirmed", start_at__lt=b, start_at__gte=a - timedelta(hours=8))
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    for x in qs:
        if x.end_at > a:
            out.append((x.start_at, x.end_at))
    from . import gcal
    conn = gcal.connection_for(user)
    if conn:
        try:
            out += gcal.busy_between(conn, a, b, exclude_event_id=(exclude.google_event_id if exclude else ""))
        except Exception:
            logger.warning("Could not read Google Calendar for user %s (only Hameeda bookings are checked)", user.pk, exc_info=True)
    return out


def _within_hours(start, minutes):
    s = timezone.localtime(start)
    e = s + timedelta(minutes=minutes)
    return (s.hour >= settings.BOOKING_OPEN_HOUR and s.date() == e.date()
            and (e.hour, e.minute) <= (settings.BOOKING_CLOSE_HOUR, 0))


def free_slots(user, near, minutes, count=3, exclude=None):
    tz = timezone.get_default_timezone()
    now = timezone.now() + timedelta(minutes=30)
    day0 = timezone.localtime(near, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    busy = _busy(user, day0, day0 + timedelta(days=5), exclude=exclude)
    out = []
    for d in range(4):
        day = day0 + timedelta(days=d)
        cur = day.replace(hour=settings.BOOKING_OPEN_HOUR)
        while cur < day.replace(hour=settings.BOOKING_CLOSE_HOUR):
            end = cur + timedelta(minutes=minutes)
            if (cur >= max(now, near - timedelta(hours=2) if d == 0 else now) and _within_hours(cur, minutes)
                    and not any(cur < be and end > bs for bs, be in busy)):
                out.append(cur)
                if len(out) >= count:
                    return out
            cur += STEP
    return out


def check_slot(user, start, minutes, exclude=None):
    now = timezone.now()
    if start <= now + timedelta(minutes=10):
        return "that time has already passed or is too soon"
    if start > now + timedelta(days=MAX_DAYS_AHEAD):
        return "that date is too far ahead"
    if not _within_hours(start, minutes):
        return f"visits are only possible between {settings.BOOKING_OPEN_HOUR}:00 and {settings.BOOKING_CLOSE_HOUR}:00"
    end = start + timedelta(minutes=minutes)
    if any(start < be and end > bs for bs, be in _busy(user, start, end, exclude=exclude)):
        return "that slot is already taken"
    return None


class Outcome:
    def __init__(self, kind, ok, booking=None, reason="", alternatives=()):
        self.kind, self.ok, self.booking, self.reason, self.alternatives = kind, ok, booking, reason, list(alternatives)

    def failure_note(self):
        alt = "; ".join(fmt_when(a) for a in self.alternatives)
        return (f"SYSTEM NOTE: the {self.kind.lower()} you just tried was NOT saved because {self.reason}. "
                "Do NOT say it is booked. Tell the customer briefly and naturally that this time does not work"
                + (f" and offer these free times: {alt}." if alt else " and ask for another day or time.")
                + " Do not output any [[...]] line in this reply.")


def _contact(conv, data):
    phone = re.sub(r"[^\d+ ()-]", "", str(data.get("phone") or "")).strip()[:40]
    email = clean_email(str(data.get("email") or ""))
    digits = re.sub(r"\D", "", conv.sender or "")
    if conv.platform == "whatsapp" and not phone and digits:
        phone = "+" + digits
    if conv.platform == "email" and not email and "@" in (conv.sender or ""):
        email = clean_email(re.sub(r"^.*<([^>]+)>.*$", r"\1", conv.sender))
    return phone, email


def _find_property(user, data):
    pid = str(data.get("property_id") or "").strip()
    if pid:
        try:
            p = Property.objects.filter(owner=user, uuid=pid).first()
            if p:
                return p
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass
    title = str(data.get("property") or "").strip()
    if title:
        return (Property.objects.filter(owner=user, title__iexact=title).first()
                or Property.objects.filter(owner=user, title__icontains=title[:80]).first())
    return None


def upcoming(conv):
    return list(Booking.objects.filter(conversation=conv, status="confirmed", start_at__gte=timezone.now() - timedelta(hours=1))
                .order_by("start_at"))


def _sync_calendar(b, op):
    from . import gcal
    conn = gcal.connection_for(b.user)
    if not conn:
        return
    try:
        if op == "create":
            b.google_event_id, b.google_event_link = gcal.create_event(conn, b)
        elif op == "update" and b.google_event_id:
            gcal.update_event(conn, b)
        elif op == "update":
            b.google_event_id, b.google_event_link = gcal.create_event(conn, b)
        elif op == "delete" and b.google_event_id:
            gcal.delete_event(conn, b)
            b.google_event_id = b.google_event_link = ""
        b.calendar_error = ""
    except Exception as exc:
        logger.warning("Google Calendar %s failed for booking %s: %s", op, b.pk, exc)
        b.calendar_error = (f"Google Calendar: {exc}")[:250]
    b.save(update_fields=["google_event_id", "google_event_link", "calendar_error"])


def _notify_agent(b, what):
    email = b.user.email
    if not email:
        return
    try:
        send_mail(
            subject=f"Meeting {what}: {b.customer_name or 'customer'} - {fmt_when(b.start_at)}",
            message=(f"{b.customer_name or 'A customer'} {what} a meeting.\n\nWhen: {fmt_when(b.start_at)}\n"
                     f"Property: {b.property_title or '-'}\nPhone: {b.customer_phone or '-'}\nEmail: {b.customer_email or '-'}\n"
                     f"Channel: {b.platform or '-'}\nNotes: {b.notes or '-'}\n\nSee it in your dashboard: Bookings."),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None), recipient_list=[email], fail_silently=True,
        )
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        pass


def _drop_old_reminder(conv):
    from .followups import cancel_pending
    cancel_pending(conv)


def _book(conv, user, data):
    start, minutes = _parse_when(data), _minutes(data)
    if not start:
        return Outcome("BOOK", False, reason="the date or time was not clear (a date and a time are both needed)")
    dup = Booking.objects.filter(conversation=conv, status="confirmed", start_at=start).first()
    if dup:
        return Outcome("BOOK", True, dup)
    with transaction.atomic():
        reason = check_slot(user, start, minutes)
        if reason:
            return Outcome("BOOK", False, reason=reason, alternatives=free_slots(user, start, minutes))
        phone, email = _contact(conv, data)
        prop = _find_property(user, data)
        b = Booking.objects.create(
            user=user, conversation=conv, platform=conv.platform,
            customer_name=(str(data.get("name") or "").strip() or conv.sender_username or "")[:150],
            customer_phone=phone, customer_email=email,
            listing=prop, property_title=((prop.title if prop else str(data.get("property") or "")).strip())[:255],
            start_at=start, duration_minutes=minutes, notes=str(data.get("notes") or "").strip()[:1000], source="ai",
        )
    _sync_calendar(b, "create")
    _notify_agent(b, "booked")
    notify_customer(b, "booked")
    logger.info("Booking %s created from conversation %s for %s", b.pk, conv.pk, start)
    return Outcome("BOOK", True, b)


def _reschedule(conv, user, data):
    current = upcoming(conv)
    if not current:
        return _book(conv, user, data)
    b = current[0]
    start, minutes = _parse_when(data), _minutes(data) if data.get("duration") else b.duration_minutes
    if not start:
        return Outcome("RESCHEDULE", False, reason="the new date or time was not clear")
    with transaction.atomic():
        reason = check_slot(user, start, minutes, exclude=b)
        if reason:
            return Outcome("RESCHEDULE", False, reason=reason, alternatives=free_slots(user, start, minutes, exclude=b))
        b.start_at, b.duration_minutes = start, minutes
        _set_contact(b, data)
        b.save()
    _sync_calendar(b, "update")
    _notify_agent(b, "rescheduled")
    notify_customer(b, "rescheduled")
    _drop_old_reminder(conv)
    return Outcome("RESCHEDULE", True, b)


def _cancel(conv, user, data):
    current = upcoming(conv)
    if not current:
        return Outcome("CANCEL", False, reason="there is no upcoming meeting for this customer")
    b = current[0]
    b.status = "cancelled"
    b.save(update_fields=["status"])
    cancel_booking_side_effects(b)
    _notify_agent(b, "cancelled")
    _drop_old_reminder(conv)
    return Outcome("CANCEL", True, b)


def cancel_booking_side_effects(b):
    from .booking_emails import google_invite_sent
    google_had_guest = google_invite_sent(b)
    _sync_calendar(b, "delete")
    notify_customer(b, "cancelled", google_sent=google_had_guest)


def _set_contact(b, data):
    changed = []
    name = str(data.get("name") or "").strip()[:150]
    phone = re.sub(r"[^\d+ ()-]", "", str(data.get("phone") or "")).strip()[:40]
    email = clean_email(str(data.get("email") or ""))
    for field, value in (("customer_name", name), ("customer_phone", phone), ("customer_email", email)):
        if value and getattr(b, field) != value:
            setattr(b, field, value)
            changed.append(field)
    return changed


def _update(conv, user, data):
    current = upcoming(conv)
    if not current:
        return Outcome("UPDATE", False, reason="there is no upcoming meeting for this customer")
    b = current[0]
    changed = _set_contact(b, data)
    if not changed:
        return Outcome("UPDATE", True, b)
    b.save(update_fields=changed)
    if "customer_email" in changed or "customer_name" in changed:
        _sync_calendar(b, "update")
    if "customer_email" in changed:
        notify_customer(b, "booked")
    return Outcome("UPDATE", True, b)


def apply_actions(conv, actions):
    channel = conv.channel()
    user = getattr(channel, "user", None)
    out = []
    if not user:
        return out
    for a in actions[:2]:
        try:
            fn = {"BOOK": _book, "RESCHEDULE": _reschedule, "CANCEL": _cancel, "UPDATE": _update}[a["type"]]
            out.append(fn(conv, user, a["data"]))
        except Exception:
            logger.exception("Booking action %s failed for conversation %s", a["type"], conv.pk)
            out.append(Outcome(a["type"], False, reason="of a technical problem"))
    return out


def bookings_prompt(conv, platform):
    o, c = settings.BOOKING_OPEN_HOUR, settings.BOOKING_CLOSE_HOUR
    ask_email = ("Also ask once for their email address, saying it is so you can send the booking confirmation and add it to "
                 "their Google Calendar. If they do not want to share it, that is fine: book anyway with email empty.")
    known = {
        "whatsapp": "Their WhatsApp number is already known (this chat): do not ask for a phone number. " + ask_email,
        "email": "Their email address is already known (this chat): do not ask for it. A phone number is optional. "
                 "They will get a confirmation email with a calendar invite automatically.",
    }.get(platform, "Ask for a phone / WhatsApp number once, before booking (their contact on this channel is not a number). " + ask_email)
    mine = ""
    if conv is not None:
        rows = upcoming(conv)
        past = list(Booking.objects.filter(conversation=conv).exclude(pk__in=[r.pk for r in rows]).order_by("-start_at")[:3])
        if rows:
            mine += "MEETINGS ALREADY BOOKED FOR THIS CUSTOMER (this is your memory, they ARE booked):\n" + "\n".join(
                f"- {fmt_when(b.start_at)}" + (f", {b.property_title}" if b.property_title else "") + (f", for {b.customer_name}" if b.customer_name else "")
                for b in rows) + "\n"
        for b in past:
            mine += (f"- (earlier, {b.get_status_display().lower()}) {fmt_when(b.start_at)}" + (f", {b.property_title}" if b.property_title else "") + "\n")
        if not mine:
            mine = "No meeting is booked for this customer yet.\n"
    return f"""
VISIT / MEETING BOOKING (you can book it yourself, right here in the chat):
- When the customer wants to see a property or meet, collect these, ONE short question at a time, never asking again for what you already know: which property (or area), the day, the time, their name. {known}
- Convert words like "tomorrow" or "Saturday" into the exact date using the current date above. Visits are possible only between {o}:00 and {c}:00 local time, about {settings.BOOKING_DEFAULT_MINUTES} minutes each. If they ask for another time, suggest the nearest one inside these hours.
- Only when you have date + time + name AND the customer clearly agreed to that slot: write your normal confirmation (the day, the time, the property, warmly and briefly) and end the reply with this line, alone on the last line, exactly in this format:
[[BOOK {{"date":"YYYY-MM-DD","time":"HH:MM","name":"customer name","phone":"number or empty","email":"their email or empty","property":"property title","property_id":"the id after /view/ in the property Link, or empty","notes":"anything important"}}]]
  Time is 24-hour local time. The system removes that line, saves the booking and adds it to the calendar. Never mention the line. Never write "booked" or "confirmed" without it.
- Never put the line in a reply that only asks a question or offers options. Never repeat it for a meeting that is already listed below.
- To MOVE a meeting that is already booked use [[RESCHEDULE {{"date":"YYYY-MM-DD","time":"HH:MM"}}]] (never [[BOOK ...]] again). To CANCEL it use [[CANCEL]]. Same rule: only after the customer clearly asked.
- If the customer gives their email (or a new phone / name) AFTER the meeting is booked, end the reply with [[UPDATE {{"email":"their email"}}]] and tell them the confirmation and calendar invite are on the way.
- When an email was given, you may say a confirmation email with a calendar invite has been sent to it.
- You have no other way to book. Do not share a booking link; do not say someone will call to confirm.
{mine}"""
