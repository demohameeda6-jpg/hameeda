import logging
import re
from datetime import datetime, time, timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .models import (
    AgentSettings,
    Booking,
    Conversation,
    EmailChannel,
    EmailMessage,
    Handover,
    InstagramChannel,
    InstagramMessage,
    Property,
    WhatsAppChannel,
    WhatsAppMessage,
)

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

STALE_DAYS = 30
LIST_MAX = 15


def _digits(s):
    return re.sub(r"\D", "", s or "")


def _settings(user):
    return AgentSettings.objects.filter(user=user).first()


def _user_convs(user):
    return Conversation.objects.filter(
        Q(email_channel__user=user) | Q(instagram_channel__user=user) | Q(whatsapp_channel__user=user))


def _has_channel(user):
    return (EmailChannel.objects.filter(user=user, active=True).exists()
            or InstagramChannel.objects.filter(user=user, active=True).exists()
            or WhatsAppChannel.objects.filter(user=user, active=True).exists())


def site_link(user, name, *args, query=""):
    country = getattr(getattr(user, "profile", None), "country", None) or "in"
    try:
        path = reverse(name, args=args)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return settings.SITE_URL
    return f"{settings.SITE_URL}/{country}{path}{query}"


def alert_email(user):
    s = _settings(user)
    return ((s.alert_email if s else "") or user.email or "").strip()


def alert_whatsapp(user):
    s = _settings(user)
    num = (s.alert_whatsapp if s else "") or ""
    if not num:
        prof = getattr(user, "agent_profile", None)
        try:
            num = prof.phone if prof else ""
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            num = ""
    return _digits(num)


def is_agent_number(channel, wa_id):
    mine = alert_whatsapp(channel.user)
    theirs = _digits(wa_id)
    return bool(mine and theirs and len(mine) >= 8 and (mine.endswith(theirs[-10:]) or theirs.endswith(mine[-10:])))


def _send_whatsapp(user, text):
    from .utils_whatsapp import _call, channel_token, send_whatsapp_message
    to = alert_whatsapp(user)
    ch = WhatsAppChannel.objects.filter(user=user, active=True).order_by("connected_at", "id").first()
    if not to or not ch:
        return False
    template = (getattr(settings, "WHATSAPP_ALERT_TEMPLATE", "") or "").strip()
    if template:
        flat = re.sub(r"\s*\n+\s*", " | ", text).strip()
        flat = re.sub(r" {4,}", "   ", flat)[:1000]
        _call("POST", f"{ch.phone_number_id}/messages", channel_token(ch), json={
            "messaging_product": "whatsapp", "to": to, "type": "template",
            "template": {"name": template, "language": {"code": getattr(settings, "WHATSAPP_ALERT_TEMPLATE_LANG", "en") or "en"},
                         "components": [{"type": "body", "parameters": [{"type": "text", "text": flat}]}]},
        })
    else:
        send_whatsapp_message(ch, to, text)
    return True


def deliver(user, subject, text):
    sent, errors = [], []
    to = alert_email(user)
    if to:
        try:
            send_mail(subject, text, getattr(settings, "DEFAULT_FROM_EMAIL", None), [to], fail_silently=False)
            sent.append("email")
        except Exception as exc:
            logger.warning("Agent email to %s failed: %s", to, exc)
            errors.append(f"email: {exc}")
    try:
        if _send_whatsapp(user, text):
            sent.append("whatsapp")
    except Exception as exc:
        logger.warning("Agent WhatsApp alert for user %s failed: %s", user.pk, exc)
        errors.append(f"whatsapp: {exc}")
    return sent, "; ".join(errors)[:250]


def _platform(p):
    return {"email": "Email", "instagram": "Instagram", "whatsapp": "WhatsApp"}.get(p, p or "")


BUDGET_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(lakh|lakhs|lac|lacs|l\b|cr\b|crore|crores|k\b|million|m\b|aed)", re.IGNORECASE)
BHK_RE = re.compile(r"\b(\d)\s*-?\s*bhk\b", re.IGNORECASE)
AREA_RE = re.compile(r"\b(sector|phase|block)\s*-?\s*(\d+[a-z]?)\b", re.IGNORECASE)


def _buyer_texts(conv, limit=30):
    rows = list(conv.message_qs().order_by("-timestamp", "-id")[:limit])[::-1]
    out = []
    for m in rows:
        if m.sender in ("agent", "owner") or not (m.body or "").strip():
            continue
        if conv.platform == "email" and m.sender != "customer":
            continue
        out.append(" ".join(m.body.split()))
    return out


def fallback_summary(conv, reason, trigger=""):
    from .bookings import fmt_when, upcoming
    from .handover import REASON_LABELS
    texts = _buyer_texts(conv)
    joined = " ".join(texts)
    bits = [conv.display_name or "Buyer"]
    b = BUDGET_RE.findall(joined)
    if b:
        n, unit = b[-1]
        bits.append(f"budget {n} {unit.lower()}")
    k = BHK_RE.findall(joined)
    want = f"{k[-1]}BHK" if k else ""
    a = AREA_RE.findall(joined)
    if a:
        want = (want + " in " if want else "") + f"{a[-1][0].title()} {a[-1][1]}"
    if want:
        bits.append(f"wants {want}")
    meeting = (upcoming(conv) or [None])[0]
    if meeting:
        bits.append(f"visit booked {fmt_when(meeting.start_at)}")
    last = trigger or (texts[-1] if texts else "")
    line2 = REASON_LABELS.get(reason, reason)
    if last:
        line2 += f': "{last[:140]}"'
    return ", ".join(bits) + ".\n" + line2


def ai_summary(conv, reason):
    if not getattr(settings, "AI_ENABLED", True):
        return ""
    from .classify_AI import build_history
    from .handover import REASON_LABELS
    from .utils_ai import _call_model
    history = build_history(conv.message_qs(), 30)
    chat = "\n".join(f"{'Buyer' if m['role'] == 'user' else 'Assistant'}: {m['content'][:400]}" for m in history)[-6000:]
    prompt = ("Summarise this property enquiry for the real estate agent in EXACTLY two short lines, plain text, no labels.\n"
              "Line 1: buyer name if known, budget, what they want, area, any visit booked with day and time. "
              'Example: "Rahul, budget 80 lakh, wants 3BHK in Sector 20, visit booked Saturday 11 am."\n'
              f"Line 2: why the agent is needed now ({REASON_LABELS.get(reason, reason)}), in a few words.\n"
              "Only use facts from the chat. Never invent a name, budget or date.")
    try:
        out = _call_model([{"role": "system", "content": prompt}, {"role": "user", "content": chat or "(empty chat)"}])
    except Exception:
        logger.warning("AI summary for conversation %s failed, using the fallback", conv.pk)
        return ""
    lines = [ln.strip(" -*") for ln in (out or "").splitlines() if ln.strip()]
    return "\n".join(lines[:2])[:400]


@shared_task(name="app.agent_alerts.send_handover_alert")
def send_handover_alert(handover_id):
    from .handover import REASON_LABELS
    h = Handover.objects.select_related("conversation", "user").filter(pk=handover_id).first()
    if not h or h.alert_sent_at:
        return "skip"
    conv, user = h.conversation, h.user
    summary = h.summary.strip() or ai_summary(conv, h.reason) or fallback_summary(conv, h.reason, h.trigger_text)
    label = REASON_LABELS.get(h.reason, h.reason)
    contact = conv.sender if conv.platform != "instagram" else (conv.sender_username or conv.sender)
    if conv.platform == "whatsapp":
        contact = "+" + _digits(contact)
    status = ("Hameeda has paused in this chat, so the buyer is waiting for you."
              if h.paused_ai else "Hameeda is still answering, step in when you like.")
    lines = [f"{label}", "", summary, ""]
    if h.trigger_text and h.trigger_text[:60] not in summary:
        lines.append(f'Buyer said: "{h.trigger_text[:300]}"')
    lines += [f"Channel: {_platform(conv.platform)} ({contact})", status, f"Open the chat: {site_link(user, 'conversation_view', conv.pk)}"]
    text = "\n".join(lines)
    channels, error = deliver(user, f"Hameeda: {label} ({conv.display_name})", text)
    Handover.objects.filter(pk=h.pk).update(summary=summary[:600], alert_sent_at=timezone.now(),
                                            alert_channels=",".join(channels), alert_error=error)
    logger.info("Handover alert %s sent via %s", h.pk, channels or "nothing")
    return ",".join(channels) or "not-sent"


def _buyer_rows(user, since, until):
    convs = _user_convs(user)
    em = EmailMessage.objects.filter(conversation__in=convs, sender="customer", timestamp__gte=since, timestamp__lt=until)
    ig = (InstagramMessage.objects.filter(conversation__in=convs, timestamp__gte=since, timestamp__lt=until)
          .exclude(sender="agent").exclude(body=""))
    wa = (WhatsAppMessage.objects.filter(conversation__in=convs, timestamp__gte=since, timestamp__lt=until)
          .exclude(sender__in=("agent", "owner")).exclude(body=""))
    return em, ig, wa


def daily_report(user, day=None):
    tz = timezone.get_current_timezone()
    day = day or timezone.localtime().date()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = start + timedelta(days=1)
    em, ig, wa = _buyer_rows(user, start, end)
    active = (set(em.values_list("conversation_id", flat=True)) | set(ig.values_list("conversation_id", flat=True))
              | set(wa.values_list("conversation_id", flat=True)))
    new = _user_convs(user).filter(id__in=active, created_at__gte=start, created_at__lt=end).count()
    visits = list(Booking.objects.filter(user=user, created_at__gte=start, created_at__lt=end, status="confirmed").order_by("start_at"))
    unanswered = list(Handover.objects.filter(user=user, reason="cant_answer", created_at__gte=start, created_at__lt=end)
                      .select_related("conversation").order_by("created_at"))
    waiting = list(Handover.objects.filter(user=user, resolved=False, paused_ai=True).select_related("conversation")
                   .order_by("-created_at"))
    seen, waiting_uniq = set(), []
    for h in waiting:
        if h.conversation_id not in seen and h.conversation.ai_paused:
            seen.add(h.conversation_id)
            waiting_uniq.append(h)
    return {"day": day, "enquiries": len(active), "new": new, "visits": visits, "unanswered": unanswered, "waiting": waiting_uniq}


def daily_summary_text(user, r):
    from .bookings import fmt_when
    from .handover import agent_first_name
    hi = agent_first_name(_settings(user), user)
    out = [f"Hi {hi}," if hi else "Hi,", f"Here is your Hameeda summary for {r['day']:%A, %d %B}.", ""]
    out.append(f"Enquiries: {r['enquiries']}" + (f" ({r['new']} new)" if r["new"] else ""))
    out.append(f"Visits booked: {len(r['visits'])}")
    for b in r["visits"][:LIST_MAX]:
        out.append(f"  - {b.customer_name or 'Buyer'}, {fmt_when(b.start_at)}" + (f", {b.property_title}" if b.property_title else ""))
    out.append(f"Chats where Hameeda could not answer: {len(r['unanswered'])}")
    for h in r["unanswered"][:LIST_MAX]:
        line = (h.summary.splitlines() or [""])[-1] or (h.trigger_text[:120] if h.trigger_text else "")
        out.append(f"  - {h.conversation.display_name} ({_platform(h.conversation.platform)}): {line[:160]}")
        out.append(f"    {site_link(user, 'conversation_view', h.conversation_id)}")
    if r["waiting"]:
        out += ["", f"Waiting for you (Hameeda paused): {len(r['waiting'])}"]
        for h in r["waiting"][:LIST_MAX]:
            out.append(f"  - {h.conversation.display_name}: {h.get_reason_display()} - {site_link(user, 'conversation_view', h.conversation_id)}")
    out += ["", f"Inbox: {site_link(user, 'conversations')}"]
    return "\n".join(out)


def send_daily_summary(user, force=False):
    today = timezone.localtime().date()
    s = _settings(user)
    if not s:
        return False
    if not force:
        claimed = AgentSettings.objects.filter(pk=s.pk, daily_summary=True).filter(
            Q(last_daily_summary_on__isnull=True) | Q(last_daily_summary_on__lt=today)).update(last_daily_summary_on=today)
        if not claimed:
            return False
    r = daily_report(user, today)
    subject = (f"Hameeda today: {r['enquiries']} enquiries, {len(r['visits'])} visits booked, "
               f"{len(r['unanswered'])} not answered")
    channels, error = deliver(user, subject, daily_summary_text(user, r))
    logger.info("Daily summary for user %s via %s %s", user.pk, channels, error)
    return bool(channels)


@shared_task(name="app.agent_alerts.send_daily_summaries")
def send_daily_summaries():
    sent = 0
    for s in AgentSettings.objects.filter(daily_summary=True).select_related("user"):
        try:
            if _has_channel(s.user) and send_daily_summary(s.user):
                sent += 1
        except Exception:
            logger.exception("Daily summary failed for user %s", s.user_id)
    return f"sent={sent}"


def stale_listings(user, days=STALE_DAYS):
    return Property.objects.filter(owner=user, status="available", updated_at__lt=timezone.now() - timedelta(days=days)).order_by("updated_at")


def listing_check_text(user, rows, total):
    from .handover import agent_first_name
    hi = agent_first_name(_settings(user), user)
    n = total
    head = (f"These {n} listings haven't been updated in {STALE_DAYS} days. Still available?" if n != 1
            else f"This listing hasn't been updated in {STALE_DAYS} days. Still available?")
    out = [f"Hi {hi}," if hi else "Hi,", head, ""]
    for p in rows[:LIST_MAX]:
        days = (timezone.now() - p.updated_at).days
        out.append(f"  - {p.title} ({p.city}) - last updated {days} days ago")
    if n > LIST_MAX:
        out.append(f"  ...and {n - LIST_MAX} more")
    out += ["", "Until you confirm, Hameeda tells buyers it will double-check these before a visit.",
            f"Confirm or mark sold / rented in one tap: {site_link(user, 'listing_review')}"]
    return "\n".join(out)


def send_listing_check(user, force=False):
    s = _settings(user)
    if not s:
        return False
    qs = stale_listings(user)
    total = qs.count()
    if not total:
        return False
    today = timezone.localtime().date()
    if not force:
        claimed = AgentSettings.objects.filter(pk=s.pk, weekly_listing_check=True).filter(
            Q(last_listing_check_on__isnull=True) | Q(last_listing_check_on__lte=today - timedelta(days=6))
        ).update(last_listing_check_on=today)
        if not claimed:
            return False
    subject = (f"{total} listings haven't been updated in {STALE_DAYS} days. Still available?" if total != 1
               else f"1 listing hasn't been updated in {STALE_DAYS} days. Still available?")
    channels, error = deliver(user, subject, listing_check_text(user, list(qs[:LIST_MAX]), total))
    logger.info("Listing check for user %s (%d stale) via %s %s", user.pk, total, channels, error)
    return bool(channels)


@shared_task(name="app.agent_alerts.send_weekly_listing_checks")
def send_weekly_listing_checks():
    sent = 0
    for s in AgentSettings.objects.filter(weekly_listing_check=True).select_related("user"):
        try:
            if send_listing_check(s.user):
                sent += 1
        except Exception:
            logger.exception("Listing check failed for user %s", s.user_id)
    return f"sent={sent}"
