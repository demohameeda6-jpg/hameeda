import logging
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, DateTimeField, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Greatest, TruncDate
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    Conversation,
    EmailChannel,
    EmailMessage,
    FollowUp,
    Handover,
    InstagramChannel,
    InstagramMessage,
    WhatsAppChannel,
    WhatsAppMessage,
)

logger = logging.getLogger(__name__)


def _convs(user):
    return Conversation.objects.filter(
        Q(email_channel__user=user) | Q(instagram_channel__user=user) | Q(whatsapp_channel__user=user)
    )


def _followups(user, limit=8):
    from .followups import MAX_ATTEMPTS
    from .text_clean import plain_text
    fus = (FollowUp.objects.filter(Q(conversation__email_channel__user=user) | Q(conversation__instagram_channel__user=user)
                                   | Q(conversation__whatsapp_channel__user=user))
           .select_related("conversation").order_by("-created_at")[:200])
    counts = {"scheduled": 0, "sent": 0, "failed": 0}
    rows = []
    for f in fus:
        st = "sent" if f.sent else ("failed" if f.attempts >= MAX_ATTEMPTS else "scheduled")
        counts[st] += 1
        c = f.conversation
        rows.append({"id": c.id, "name": c.display_name, "platform": f.platform, "status": st,
                     "message": plain_text(f.message)[:140], "when": f.scheduled_for.isoformat(),
                     "error": (f.last_error or "")[:160] if st == "failed" else ""})
    order = {"scheduled": 0, "failed": 1, "sent": 2}
    rows.sort(key=lambda r: (order[r["status"]], r["when"] if r["status"] == "scheduled" else "", ), reverse=False)
    scheduled = sorted([r for r in rows if r["status"] == "scheduled"], key=lambda r: r["when"])
    rest = sorted([r for r in rows if r["status"] != "scheduled"], key=lambda r: r["when"], reverse=True)
    return {"counts": counts, "rows": (scheduled + rest)[:limit]}


def _lead_map(conv_ids):
    out = {}
    for M in (EmailMessage, InstagramMessage, WhatsAppMessage):
        rows = (M.objects.filter(conversation_id__in=conv_ids)
                .exclude(lead_status__isnull=True).exclude(lead_status="")
                .order_by("timestamp", "id").values_list("conversation_id", "lead_status"))
        for cid, label in rows:
            k = (label or "").strip().lower()
            if k in ("hot", "warm", "cold"):
                out[cid] = k
    return out


PLATFORMS = ("email", "instagram", "whatsapp")
PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
_MSG_MODELS = (EmailMessage, InstagramMessage, WhatsAppMessage)


def _latest(M):
    base = M.objects.filter(conversation=OuterRef("pk")).order_by("-timestamp", "-id")
    return base.values("timestamp")[:1], base.values("id")[:1]


def _filtered(user, q="", platform=""):
    qs = _convs(user)
    if platform in PLATFORMS:
        qs = qs.filter(platform=platform)
    if q:
        qs = qs.filter(
            Q(sender__icontains=q) | Q(sender_username__icontains=q) | Q(sender_name__icontains=q)
            | Exists(EmailMessage.objects.filter(conversation=OuterRef("pk"), body__icontains=q))
            | Exists(InstagramMessage.objects.filter(conversation=OuterRef("pk"), body__icontains=q))
            | Exists(WhatsAppMessage.objects.filter(conversation=OuterRef("pk"), body__icontains=q))
            | Exists(EmailMessage.objects.filter(conversation=OuterRef("pk"), reply_body__icontains=q))
        )
    return qs


def platform_counts(user):
    counts = {"all": 0, "email": 0, "instagram": 0, "whatsapp": 0}
    for r in _convs(user).values("platform").annotate(n=Count("id")):
        if r["platform"] in counts:
            counts[r["platform"]] = r["n"]
    counts["all"] = counts["email"] + counts["instagram"] + counts["whatsapp"]
    return counts


def _needs_you(user):
    return Handover.objects.filter(user=user, resolved=False).values("conversation_id")


def needs_you_count(user):
    return _convs(user).filter(id__in=_needs_you(user)).count()


def _page(user, q="", platform="", lead="", page=1, per_page=PAGE_SIZE, needs=False):
    per_page = max(1, min(int(per_page or PAGE_SIZE), MAX_PAGE_SIZE))
    qs = _filtered(user, q, platform)
    if needs:
        qs = qs.filter(id__in=_needs_you(user))
    lead = (lead or "").strip().lower()
    if lead in ("hot", "warm", "cold"):
        labels = _lead_map(qs.values("id"))
        qs = qs.filter(id__in=[cid for cid, k in labels.items() if k == lead])

    ts = [Coalesce(Subquery(_latest(M)[0]), F("created_at"), output_field=DateTimeField()) for M in _MSG_MODELS]
    qs = qs.annotate(last_ts=Greatest(*ts, output_field=DateTimeField())).order_by("-last_ts", "-id")

    total = qs.count()
    pages = max(1, -(-total // per_page))
    page = max(1, min(int(page or 1), pages))
    convs = list(qs.annotate(
        last_em=Subquery(_latest(EmailMessage)[1]), last_ig=Subquery(_latest(InstagramMessage)[1]),
        last_wa=Subquery(_latest(WhatsAppMessage)[1]),
    )[(page - 1) * per_page: page * per_page])

    ids = [c.id for c in convs]
    last = {}
    for M, attr in ((EmailMessage, "last_em"), (InstagramMessage, "last_ig"), (WhatsAppMessage, "last_wa")):
        want = [getattr(c, attr) for c in convs if getattr(c, attr)]
        for m in M.objects.filter(id__in=want):
            last[m.conversation_id] = m
    leads_by_conv = _lead_map(ids)
    needs_ids = set(Handover.objects.filter(conversation_id__in=ids, resolved=False).values_list("conversation_id", flat=True))
    rows = []
    for c in convs:
        m = last.get(c.id)
        text = ((m.body or "").strip() or (m.reply_body or "").strip()) if m else ""
        rows.append({
            "id": c.id, "platform": c.platform, "name": c.display_name,
            "snippet": text[:110],
            "ts": (m.timestamp if m else c.created_at).isoformat(),
            "lead": leads_by_conv.get(c.id, "").capitalize(),
            "replied": bool(m and m.replied),
            "needs": c.id in needs_ids, "paused": c.ai_paused,
        })
    return {"rows": rows, "total": total, "page": page, "pages": pages, "per_page": per_page}


def _rows(user, q="", platform="", lead="", limit=100):
    return _page(user, q, platform, lead, 1, limit)["rows"]


def _bookings_block(user):
    try:
        from .views_booking import booking_summary
        return booking_summary(user, 5)
    except Exception:
        logger.exception("bookings summary failed")
        return {"counts": {"upcoming": 0, "today": 0, "past": 0, "cancelled": 0, "all": 0}, "rows": []}


@login_required
def api_live(request):
    try:
        return _api_live(request)
    except Exception:
        logger.exception("api_live failed")
        return JsonResponse({"error": "server"}, status=500)


def _api_live(request):
    u = request.user
    now = timezone.localtime()
    tz = timezone.get_current_timezone()
    try:
        days = max(1, min(int(request.GET.get("days") or 7), 90))
    except (TypeError, ValueError):
        days = 7
    em = EmailMessage.objects.filter(conversation__in=_convs(u))
    ig = InstagramMessage.objects.filter(conversation__in=_convs(u))
    wa = WhatsAppMessage.objects.filter(conversation__in=_convs(u))
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    total = em.count() + ig.count() + wa.count()
    replied = em.filter(replied=True).count() + ig.filter(replied=True).count() + wa.filter(replied=True).count()
    conv_ids = list(_convs(u).values_list("id", flat=True))
    lead_by_conv = _lead_map(conv_ids)
    missing = [cid for cid in conv_ids if cid not in lead_by_conv][:150]
    if missing:
        from .classify_AI import classify_conversation
        for c in Conversation.objects.filter(id__in=missing).select_related("email_channel", "instagram_channel", "whatsapp_channel"):
            try:
                classify_conversation(c, use_ai=False)
            except Exception:
                logger.exception("lead backfill failed for conversation %s", c.id)
        lead_by_conv = _lead_map(conv_ids)
    leads = {"hot": 0, "warm": 0, "cold": 0}
    for k in lead_by_conv.values():
        leads[k] += 1
    first_start = start - timedelta(days=days - 1)
    first = first_start.date()
    series = {"labels": [], "dates": [], "email": [], "instagram": [], "whatsapp": []}
    per = {}
    for key, M in (("email", em), ("instagram", ig), ("whatsapp", wa)):
        for r in M.filter(timestamp__gte=first_start).annotate(d=TruncDate("timestamp", tzinfo=tz)).values("d").annotate(n=Count("id")):
            per[(key, r["d"])] = r["n"]
    for i in range(days):
        d = first + timedelta(days=i)
        series["labels"].append(d.strftime("%d %b"))
        series["dates"].append(d.isoformat())
        for key in ("email", "instagram", "whatsapp"):
            series[key].append(per.get((key, d), 0))

    p_em, p_ig, p_wa = em.filter(timestamp__gte=first_start), ig.filter(timestamp__gte=first_start), wa.filter(timestamp__gte=first_start)
    prev_start = first_start - timedelta(days=days)
    p_total = p_em.count() + p_ig.count() + p_wa.count()
    p_replied = p_em.filter(replied=True).count() + p_ig.filter(replied=True).count() + p_wa.filter(replied=True).count()
    prev_total = (em.filter(timestamp__gte=prev_start, timestamp__lt=first_start).count()
                  + ig.filter(timestamp__gte=prev_start, timestamp__lt=first_start).count()
                  + wa.filter(timestamp__gte=prev_start, timestamp__lt=first_start).count())
    p_leads = {"hot": 0, "warm": 0, "cold": 0}
    active = (set(p_em.values_list("conversation_id", flat=True)) | set(p_ig.values_list("conversation_id", flat=True))
              | set(p_wa.values_list("conversation_id", flat=True)))
    for cid in active:
        k = lead_by_conv.get(cid)
        if k:
            p_leads[k] += 1
    daily = [a + b + c for a, b, c in zip(series["email"], series["instagram"], series["whatsapp"])]
    peak = max(daily) if daily else 0
    period = {
        "days": days, "from": first.isoformat(), "to": start.date().isoformat(),
        "messages": p_total, "email": p_em.count(), "instagram": p_ig.count(), "whatsapp": p_wa.count(),
        "replied": p_replied, "reply_rate": round(p_replied * 100 / p_total) if p_total else 0,
        "prev_messages": prev_total, "leads": p_leads,
        "avg_per_day": round(p_total / days, 1),
        "peak_date": series["dates"][daily.index(peak)] if peak else None, "peak": peak,
    }
    return JsonResponse({
        "now": now.isoformat(),
        "stats": {
            "conversations": _convs(u).count(), "messages": total,
            "today": em.filter(timestamp__gte=start).count() + ig.filter(timestamp__gte=start).count() + wa.filter(timestamp__gte=start).count(),
            "reply_rate": round(replied * 100 / total) if total else 0,
            "channels": EmailChannel.objects.filter(user=u, active=True).count() + InstagramChannel.objects.filter(user=u, active=True).count()
                        + WhatsAppChannel.objects.filter(user=u, active=True).count(),
            "email": em.count(), "instagram": ig.count(), "whatsapp": wa.count(),
        },
        "leads": leads, "series": series, "period": period, "recent": _rows(u, limit=8),
        "followups": _followups(u), "bookings": _bookings_block(u), "channel_counts": platform_counts(u),
    })


@login_required
def api_conversations(request):
    g = request.GET
    try:
        data = _page(request.user, (g.get("q") or "").strip()[:100], g.get("platform", ""), g.get("lead", ""),
                     g.get("page") or 1, g.get("per_page") or PAGE_SIZE, needs=g.get("needs") == "1")
        data["counts"] = platform_counts(request.user)
        data["needs_you"] = needs_you_count(request.user)
        return JsonResponse(data)
    except (TypeError, ValueError):
        return JsonResponse({"error": "bad request"}, status=400)
    except Exception:
        logger.exception("api_conversations failed")
        return JsonResponse({"error": "server"}, status=500)


@login_required
@require_POST
def api_delete_conversations(request):
    ids = []
    for raw in request.POST.getlist("ids"):
        if str(raw).isdigit():
            ids.append(int(raw))
    if not ids:
        return JsonResponse({"deleted": 0, "message": "Nothing selected"}, status=400)
    deleted = 0
    for i in range(0, len(ids), 500):
        qs = _convs(request.user).filter(id__in=ids[i:i + 500])
        deleted += qs.count()
        qs.delete()
    return JsonResponse({"deleted": deleted})


@login_required
def overview(request):
    return render(request, "app/overview.html", {"page": "overview"})


@login_required
def analytics(request):
    return render(request, "app/analytics.html", {"page": "analytics"})


@login_required
def conversations(request):
    leads_page = request.GET.get("lead", "") in ("hot", "warm", "cold")
    return render(request, "app/conversations.html", {"page": "leads" if leads_page else "conversations", "leads_page": leads_page})


@login_required
def connections(request):
    from django.conf import settings

    from .utils_whatsapp import app_id as wa_app_id
    wa_ch = WhatsAppChannel.objects.filter(user=request.user).order_by("connected_at", "id").first()
    email_ch = EmailChannel.objects.filter(user=request.user).order_by("connected_at", "id").first()
    ig_ch = InstagramChannel.objects.filter(user=request.user).order_by("connected_at", "id").first()
    wa_expiring = bool(wa_ch and wa_ch.token_expires_at and not settings.WHATSAPP_ACCESS_TOKEN
                       and wa_ch.token_expires_at <= timezone.now() + timedelta(days=10))
    return render(request, "app/connections.html", {
        "page": "connections",
        "connected_count": sum(1 for c in (email_ch, ig_ch, wa_ch) if c),
        "wa_ch": wa_ch,
        "wa_expiring": wa_expiring,
        "wa_cfg": {
            "enabled": bool(wa_app_id() and settings.WHATSAPP_CONFIG_ID),
            "app_id": wa_app_id(),
            "config_id": settings.WHATSAPP_CONFIG_ID,
            "graph_version": settings.WHATSAPP_GRAPH_VERSION or settings.META_GRAPH_VERSION,
            "coexistence": settings.WHATSAPP_COEXISTENCE,
            "complete_url": reverse("whatsapp_complete"),
            "manual_url": reverse("whatsapp_manual"),
        },
        "email_ch": email_ch,
        "ig_ch": ig_ch,
    })


import csv

from django.http import Http404, HttpResponse
from django.views.decorators.http import require_POST

_log = logging.getLogger(__name__)


def _get_conv(user, conv_id):
    conv = _convs(user).select_related("email_channel", "instagram_channel", "whatsapp_channel").filter(id=conv_id).first()
    if not conv:
        raise Http404
    return conv


def _thread(conv):
    from .text_clean import plain_text
    sources = conv.message_qs().all()
    rows = list(sources.order_by("timestamp", "id"))
    agent_texts = {(m.body or "").strip() for m in rows if m.sender == "agent" and (m.body or "").strip()}
    msgs, lead = [], ""
    for m in rows:
        body, reply = (m.body or "").strip(), (m.reply_body or "").strip()
        if m.sender == "agent":
            if body:
                msgs.append({"id": f"o{m.id}", "dir": "out", "ai": True, "text": plain_text(body), "ts": m.timestamp.isoformat()})
            continue
        if body:
            msgs.append({"id": f"i{m.id}", "dir": "in", "text": body, "ts": m.timestamp.isoformat()})
            lead = m.lead_status or lead
        if reply and reply not in agent_texts:
            msgs.append({"id": f"r{m.id}", "dir": "out", "text": plain_text(reply), "ts": m.timestamp.isoformat()})
    return msgs, lead


@login_required
def thread_page(request, conv_id):
    conv = _get_conv(request.user, conv_id)
    return render(request, "app/thread.html", {"page": "conversations", "conv": conv, "name": conv.display_name})


@login_required
def api_thread(request, conv_id):
    conv = _get_conv(request.user, conv_id)
    msgs, _ = _thread(conv)
    nxt = FollowUp.objects.filter(conversation=conv, sent=False).order_by("scheduled_for").first()
    from .text_clean import plain_text
    from .views_trust import open_handovers
    fixed = {" ".join(t.split()) for t in conv.corrections.values_list("original_text", flat=True)}
    for m in msgs:
        if m.get("ai") and " ".join(m["text"].split()) in fixed:
            m["corrected"] = True
    return JsonResponse({"messages": msgs[-300:], "lead": _lead_map([conv.id]).get(conv.id, "").capitalize(),
                         "followup": {"when": nxt.scheduled_for.isoformat(), "message": plain_text(nxt.message)} if nxt else None,
                         "ai_paused": conv.ai_paused, "handovers": open_handovers(conv)})


def send_manual(conv, text):
    from django.utils import timezone as _tz

    from hameeda.channels import outbox
    from hameeda.channels.models import OutboundMessage
    payload = {}
    if conv.platform == "email":
        last = conv.messages.exclude(body="").order_by("-timestamp").first()
        subject = last.subject if last and last.subject else ""
        subject = subject if subject.lower().startswith("re:") else f"Re: {subject}".strip()
        payload = {"subject": subject or "Re: your enquiry", "in_reply_to": getattr(last, "message_id", "") or "",
                   "thread_id": getattr(last, "thread_id", "") or ""}
    elif conv.platform == "instagram":
        payload = {"human_agent": True}
    out = outbox.enqueue(conv, text, origin="manual", payload=payload, priority=9, dispatch=False,
                         dedupe_key=f"manual:{conv.pk}:{_tz.now().timestamp()}")
    result = outbox.dispatch(out.pk)
    if result != "sent":
        out = OutboundMessage.objects.get(pk=out.pk)
        raise RuntimeError(out.last_error or f"message not sent ({result})")


@login_required
@require_POST
def api_send(request, conv_id):
    from django.utils.translation import gettext as tr
    conv = _get_conv(request.user, conv_id)
    text = (request.POST.get("text") or "").strip()
    if not text:
        return JsonResponse({"success": False, "message": tr("Message is empty")}, status=400)
    try:
        send_manual(conv, text)
    except Exception as exc:
        logger.exception("Manual reply failed for conversation %s", conv_id)
        return JsonResponse({"success": False, "message": tr("Could not send the message. Check the channel connection.")}, status=502)
    return JsonResponse({"success": True})


def _agent_from_form(request):
    from .models import AgentSettings
    from .utils_ai import TONE_GUIDE
    agent, _ = AgentSettings.objects.get_or_create(user=request.user)
    p = request.POST
    if p.get("tone") in TONE_GUIDE:
        agent.tone = p["tone"]
    if p.get("response_length") in ("concise", "balanced", "detailed"):
        agent.response_length = p["response_length"]
    if (p.get("agent_name") or "").strip():
        agent.agent_name = p["agent_name"].strip()[:50]
    for field, limit in (("signature", 500), ("personality", 1000), ("custom_instructions", 2000)):
        if field in p:
            setattr(agent, field, p[field].replace("\r\n", "\n")[:limit])
    for flag in ("auto_greeting", "smart_followups", "emoji_support"):
        if "f_" + flag in p:
            setattr(agent, flag, p["f_" + flag] == "1")
    return agent


@login_required
@require_POST
def api_ai_test(request):
    from django.utils.translation import gettext as tr

    from .utils_ai import generate_ai_reply
    text = (request.POST.get("text") or "").strip()
    if not text:
        return JsonResponse({"success": False, "message": tr("Message is empty")}, status=400)
    try:
        import json
        history = []
        try:
            for m in json.loads(request.POST.get("history") or "[]")[-40:]:
                role, content = m.get("role"), str(m.get("content") or "").strip()[:2000]
                if role in ("user", "assistant") and content:
                    history.append({"role": role, "content": content})
        except (ValueError, AttributeError, TypeError):
            history = []
        history.append({"role": "user", "content": text})
        reply = generate_ai_reply(history, request.user, agent=_agent_from_form(request))
    except Exception as exc:
        _log.debug("suppressed %s", "error", exc_info=True)
        return JsonResponse({"success": False, "message": str(exc)}, status=502)
    return JsonResponse({"success": True, "reply": reply if isinstance(reply, str) else str(reply)})


@login_required
def property_template_csv(request):
    cols = ["title", "description", "price", "price_per_sqft", "property_type", "listing_type", "status", "area_sqft",
            "bedrooms", "bathrooms", "parking_spaces", "address", "city", "state", "country", "pincode", "image_url", "is_featured",
            "gallery_urls", "amenities", "frontage_ft", "floor", "contact_phone"]
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="properties-template.csv"'
    w = csv.writer(resp)
    w.writerow(cols)
    w.writerow(["3BHK Apartment", "Spacious, near metro", 7500000, 5000, "apartment", "sale", "available", 1500, 3, 2, 1,
                "Sector 5", "Mohali", "Punjab", "India", "140301", "", "false",
                "", "Lift, CCTV, Car Parking, Power Backup", "", "", ""])
    return resp