import logging
import os
from datetime import timedelta
from datetime import timezone as dt_tz

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from .models import AgentSettings, Booking, CalendarConnection

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)
PER_PAGE = 15
PLATFORMS = ("email", "instagram", "whatsapp")


def _row(b):
    return {
        "id": b.id,
        "name": b.customer_name or tr("Customer"),
        "phone": b.customer_phone, "email": b.customer_email,
        "property": b.property_title,
        "property_url": reverse("property_detail", args=[b.listing.uuid]) if b.listing_id else "",
        "start": b.start_at.isoformat(), "end": b.end_at.isoformat(), "minutes": b.duration_minutes,
        "status": b.status, "platform": b.platform, "source": b.source,
        "conversation": b.conversation_id,
        "notes": b.notes,
        "calendar": "synced" if b.google_event_id else ("error" if b.calendar_error else ""),
        "calendar_link": b.google_event_link, "calendar_error": b.calendar_error,
    }


def booking_rows(user, status="upcoming", platform="", q="", page=1, per_page=PER_PAGE):
    now = timezone.now()
    qs = Booking.objects.filter(user=user).select_related("listing")
    if platform in PLATFORMS:
        qs = qs.filter(platform=platform)
    if q:
        qs = qs.filter(Q(customer_name__icontains=q) | Q(customer_phone__icontains=q) | Q(customer_email__icontains=q)
                       | Q(property_title__icontains=q))
    if status == "upcoming":
        qs = qs.filter(status="confirmed", start_at__gte=now - timedelta(hours=1)).order_by("start_at")
    elif status == "past":
        qs = qs.exclude(status="cancelled").filter(start_at__lt=now - timedelta(hours=1)).order_by("-start_at")
    elif status == "cancelled":
        qs = qs.filter(status="cancelled").order_by("-start_at")
    else:
        qs = qs.order_by("-start_at")
    total = qs.count()
    pages = max(1, -(-total // per_page))
    page = max(1, min(page, pages))
    rows = [_row(b) for b in qs[(page - 1) * per_page: page * per_page]]
    return {"rows": rows, "total": total, "page": page, "pages": pages}


def booking_counts(user, platform=""):
    now = timezone.now()
    qs = Booking.objects.filter(user=user)
    if platform in PLATFORMS:
        qs = qs.filter(platform=platform)
    today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    up = qs.filter(status="confirmed", start_at__gte=now - timedelta(hours=1))
    return {
        "upcoming": up.count(),
        "today": up.filter(start_at__gte=today, start_at__lt=today + timedelta(days=1)).count(),
        "past": qs.exclude(status="cancelled").filter(start_at__lt=now - timedelta(hours=1)).count(),
        "cancelled": qs.filter(status="cancelled").count(),
        "all": qs.count(),
    }


def booking_summary(user, limit=5):
    d = booking_rows(user, "upcoming", per_page=limit)
    return {"counts": booking_counts(user), "rows": d["rows"]}


@login_required
def bookings_page(request):
    from .gcal import connection_for
    return render(request, "app/bookings.html", {"page": "bookings", "calendar_connected": bool(connection_for(request.user))})


@login_required
def api_bookings(request):
    g = request.GET
    try:
        page = int(g.get("page") or 1)
    except ValueError:
        page = 1
    status = g.get("status") if g.get("status") in ("upcoming", "past", "cancelled", "all") else "upcoming"
    platform = g.get("platform", "")
    try:
        data = booking_rows(request.user, status, platform, (g.get("q") or "").strip()[:100], page)
        data["counts"] = booking_counts(request.user, platform)
        return JsonResponse(data)
    except Exception:
        logger.exception("api_bookings failed")
        return JsonResponse({"error": "server"}, status=500)


@login_required
@require_POST
def api_booking_action(request, booking_id):
    b = get_object_or_404(Booking, pk=booking_id, user=request.user)
    action = request.POST.get("action")
    from . import bookings as engine
    from .followups import cancel_pending
    if action == "cancel" and b.status == "confirmed":
        b.status = "cancelled"
        b.save(update_fields=["status"])
        engine.cancel_booking_side_effects(b)
        if b.conversation_id:
            cancel_pending(b.conversation)
    elif action == "complete":
        b.status = "completed"
        b.save(update_fields=["status"])
    elif action == "delete":
        if b.status == "confirmed":
            engine.cancel_booking_side_effects(b)
            if b.conversation_id:
                cancel_pending(b.conversation)
        b.delete()
        return JsonResponse({"ok": True, "deleted": True})
    else:
        return JsonResponse({"ok": False}, status=400)
    return JsonResponse({"ok": True, "booking": _row(b)})


@login_required
def calendar_page(request):
    agent, _ = AgentSettings.objects.get_or_create(user=request.user)
    if request.method == "POST":
        agent.calendar_url = request.POST.get("calendar_url", "").strip()
        agent.save()
        messages.success(request, tr("Calendar link saved!"))
        return redirect("save_calendar_url")
    conn = CalendarConnection.objects.filter(user=request.user).first()
    return render(request, "dashboard/calendar_url.html", {
        "agent": agent,
        "conn": conn if conn and conn.active else None,
        "conn_lost": bool(conn and not conn.active),
        "google_ready": bool(settings.GOOGLE_CLIENT_ID or os.path.exists(settings.GOOGLE_CLIENT_SECRET_FILE)),
    })


@login_required
def calendar_connect(request):
    from .integrations import google_flow
    try:
        flow = google_flow(scopes=settings.GOOGLE_CALENDAR_SCOPES)
    except RuntimeError as exc:
        messages.error(request, str(exc))
        return redirect("save_calendar_url")
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    request.session["gcal_oauth_state"] = state
    request.session["gcal_code_verifier"] = flow.code_verifier
    return redirect(url)


def _calendar_callback(request, state):
    from . import gcal
    from .integrations import google_flow
    verifier = request.session.pop("gcal_code_verifier", None)
    request.session.pop("gcal_oauth_state", None)
    if request.GET.get("error"):
        messages.error(request, tr("Google Calendar was not connected.") + f" ({request.GET['error']})")
        return redirect("save_calendar_url")
    flow = google_flow(state=state, scopes=settings.GOOGLE_CALENDAR_SCOPES)
    flow.code_verifier = verifier
    try:
        flow.fetch_token(authorization_response=f"{settings.GOOGLE_REDIRECT_URI}?{request.META.get('QUERY_STRING', '')}")
    except Exception:
        logger.exception("Calendar token exchange failed")
        messages.error(request, tr("Could not complete Google sign-in. Please try again."))
        return redirect("save_calendar_url")
    creds = flow.credentials
    conn = CalendarConnection.objects.filter(user=request.user).first()
    refresh = creds.refresh_token or (conn.refresh_token if conn else "")
    if not refresh:
        messages.error(request, tr("Google did not return a refresh token. Remove the app at myaccount.google.com/permissions and connect again."))
        return redirect("save_calendar_url")
    expiry = timezone.make_aware(creds.expiry, dt_tz.utc) if creds.expiry else None
    conn, _ = CalendarConnection.objects.update_or_create(
        user=request.user,
        defaults={"access_token": creds.token or "", "refresh_token": refresh, "token_expiry": expiry,
                  "active": True, "calendar_id": "primary"},
    )
    try:
        conn.google_account = gcal.account_label(gcal._service(conn), conn)[:255]
        conn.save(update_fields=["google_account"])
    except Exception as exc:
        logger.warning("Calendar connected but could not read the name: %s", exc)
        if "accessNotConfigured" in str(exc) or "has not been used" in str(exc):
            messages.error(request, tr("Connected, but the Google Calendar API is switched off in your Google Cloud project. Enable it (APIs & Services -> Library -> Google Calendar API)."))
    messages.success(request, tr("Google Calendar connected. New bookings are added to it."))
    return redirect("save_calendar_url")


@login_required
@require_POST
def calendar_disconnect(request):
    conn = CalendarConnection.objects.filter(user=request.user).first()
    if conn:
        try:
            requests.post("https://oauth2.googleapis.com/revoke", params={"token": conn.refresh_token or conn.access_token}, timeout=8)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass
        conn.delete()
    messages.success(request, tr("Google Calendar disconnected."))
    return redirect("save_calendar_url")


@login_required
def google_callback(request):
    state = request.session.get("gcal_oauth_state")
    if state and request.GET.get("state") == state:
        return _calendar_callback(request, state)
    from .views import gmail_callback
    return gmail_callback(request)
