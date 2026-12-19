import logging
from datetime import datetime
from datetime import timezone as dt_tz

from django.utils import timezone
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from .integrations import GOOGLE_TOKEN_URI, google_client_id_secret
from .models import CalendarConnection

logger = logging.getLogger(__name__)


class CalendarAuthError(Exception):
    pass


def connection_for(user):
    try:
        conn = user.calendar_connection
    except CalendarConnection.DoesNotExist:
        return None
    return conn if conn.active else None


def _service(conn):
    client_id, client_secret = google_client_id_secret()
    expiry = conn.token_expiry
    if expiry is not None and timezone.is_aware(expiry):
        expiry = expiry.astimezone(dt_tz.utc).replace(tzinfo=None)
    creds = Credentials(
        token=conn.access_token, refresh_token=conn.refresh_token, token_uri=GOOGLE_TOKEN_URI,
        client_id=client_id, client_secret=client_secret, expiry=expiry,
    )
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            conn.active = False
            conn.save(update_fields=["active"])
            raise CalendarAuthError(str(exc)) from exc
        conn.access_token = creds.token
        conn.token_expiry = timezone.make_aware(creds.expiry, dt_tz.utc) if creds.expiry else None
        conn.save(update_fields=["access_token", "token_expiry"])
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _rfc3339(dt):
    return dt.astimezone(dt_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def account_label(service, conn):
    res = service.events().list(calendarId=conn.calendar_id, maxResults=1, timeMin=_rfc3339(timezone.now())).execute()
    return res.get("summary") or conn.calendar_id


def busy_between(conn, start, end, exclude_event_id=""):
    svc = _service(conn)
    res = svc.events().list(
        calendarId=conn.calendar_id, timeMin=_rfc3339(start), timeMax=_rfc3339(end),
        singleEvents=True, orderBy="startTime", maxResults=100,
    ).execute()
    out = []
    for ev in res.get("items", []):
        if ev.get("status") == "cancelled" or ev.get("transparency") == "transparent":
            continue
        if exclude_event_id and ev.get("id") == exclude_event_id:
            continue
        s, e = (ev.get("start") or {}).get("dateTime"), (ev.get("end") or {}).get("dateTime")
        if not s or not e:
            continue
        out.append((datetime.fromisoformat(s.replace("Z", "+00:00")), datetime.fromisoformat(e.replace("Z", "+00:00"))))
    return out


def _body(b):
    tz = str(timezone.get_default_timezone())
    title = b.property_title or "Property visit"
    who = b.customer_name or "Customer"
    lines = [f"Booked by Hameeda ({b.source}).", ""]
    lines.append(f"Customer: {who}")
    if b.customer_phone:
        lines.append(f"Phone / WhatsApp: {b.customer_phone}")
    if b.customer_email:
        lines.append(f"Email: {b.customer_email}")
    if b.platform:
        lines.append(f"Chat channel: {b.platform}")
    if b.notes:
        lines += ["", b.notes]
    body = {
        "summary": f"{title} - {who}",
        "description": "\n".join(lines),
        "start": {"dateTime": timezone.localtime(b.start_at).isoformat(), "timeZone": tz},
        "end": {"dateTime": timezone.localtime(b.end_at).isoformat(), "timeZone": tz},
        "extendedProperties": {"private": {"hameeda_booking_id": str(b.pk)}},
        "reminders": {"useDefault": True},
    }
    if b.customer_email and "@" in b.customer_email:
        body["attendees"] = [{"email": b.customer_email, "displayName": who}]
    return body


def create_event(conn, booking):
    svc = _service(conn)
    body = _body(booking)
    ev = svc.events().insert(calendarId=conn.calendar_id, body=body,
                             sendUpdates="all" if body.get("attendees") else "none").execute()
    return ev["id"], ev.get("htmlLink", "")


def update_event(conn, booking):
    svc = _service(conn)
    body = _body(booking)
    svc.events().patch(calendarId=conn.calendar_id, eventId=booking.google_event_id, body=body,
                       sendUpdates="all" if body.get("attendees") else "none").execute()


def delete_event(conn, booking):
    svc = _service(conn)
    try:
        svc.events().delete(calendarId=conn.calendar_id, eventId=booking.google_event_id,
                            sendUpdates="all" if "@" in (booking.customer_email or "") else "none").execute()
    except Exception as exc:
        if "404" in str(exc) or "410" in str(exc):
            return
        raise
