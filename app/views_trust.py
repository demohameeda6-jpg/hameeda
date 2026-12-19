import logging
import uuid

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from . import handover as ho
from .agent_alerts import STALE_DAYS, stale_listings
from .models import Handover, Property, ReplyCorrection
from .text_clean import plain_text
from .views_app import _get_conv, send_manual

logger = logging.getLogger(__name__)


def open_handovers(conv):
    return [{"id": h.id, "reason": h.reason, "label": ho.REASON_LABELS.get(h.reason, h.get_reason_display()),
             "summary": h.summary or "", "when": h.created_at.isoformat(), "paused": h.paused_ai,
             "alerted": bool(h.alert_sent_at), "channels": h.alert_channels}
            for h in Handover.objects.filter(conversation=conv, resolved=False).order_by("-created_at")[:5]]


@login_required
@require_POST
def api_conversation_ai(request, conv_id):
    conv = _get_conv(request.user, conv_id)
    action = request.POST.get("action", "")
    if action == "pause":
        ho.pause(conv)
    elif action == "resume":
        ho.resume(conv)
    elif action == "resolve":
        Handover.objects.filter(conversation=conv, resolved=False).update(resolved=True, resolved_at=timezone.now())
    else:
        return JsonResponse({"success": False, "message": "unknown action"}, status=400)
    conv.refresh_from_db(fields=["ai_paused", "ai_paused_at"])
    return JsonResponse({"success": True, "ai_paused": conv.ai_paused, "handovers": open_handovers(conv)})


def _hameeda_text(conv, msg_id):
    if not (msg_id or "").startswith("o") or not msg_id[1:].isdigit():
        return None
    row = conv.message_qs().filter(id=int(msg_id[1:]), sender="agent").first()
    return plain_text(row.body) if row and (row.body or "").strip() else None


@login_required
@require_POST
def api_correct_reply(request, conv_id):
    conv = _get_conv(request.user, conv_id)
    original = _hameeda_text(conv, request.POST.get("msg_id", ""))
    if not original:
        return JsonResponse({"success": False, "message": tr("Only Hameeda's replies can be corrected.")}, status=400)
    corrected = (request.POST.get("corrected") or "").replace("\r\n", "\n").strip()[:2000]
    rule = (request.POST.get("rule") or "").replace("\r\n", "\n").strip()[:500]
    if not corrected and not rule:
        return JsonResponse({"success": False, "message": tr("Write the correct answer or what Hameeda should not say.")}, status=400)
    send = request.POST.get("send") == "1" and bool(corrected)
    if send:
        try:
            send_manual(conv, corrected)
        except Exception:
            logger.exception("Sending the corrected reply failed for conversation %s", conv.id)
            return JsonResponse({"success": False, "message": tr("Could not send the message. Check the channel connection.")}, status=502)
    c = ReplyCorrection.objects.create(user=request.user, conversation=conv, original_text=original[:4000],
                                       corrected_text=corrected, rule=rule, sent_to_buyer=send)
    return JsonResponse({"success": True, "id": c.id, "sent": send})


@login_required
def corrections_page(request):
    rows = ReplyCorrection.objects.filter(user=request.user).select_related("conversation")[:300]
    return render(request, "app/corrections.html", {"page": "conversations", "rows": rows})


@login_required
@require_POST
def api_correction_action(request, correction_id):
    c = ReplyCorrection.objects.filter(user=request.user, id=correction_id).first()
    if not c:
        return JsonResponse({"success": False}, status=404)
    action = request.POST.get("action", "")
    if action == "delete":
        c.delete()
    elif action in ("on", "off"):
        c.active = action == "on"
        c.save(update_fields=["active"])
    else:
        return JsonResponse({"success": False}, status=400)
    return JsonResponse({"success": True})


@login_required
def listing_review(request):
    rows = list(stale_listings(request.user)[:500])
    now = timezone.now()
    for p in rows:
        p.days_old = (now - p.updated_at).days
    return render(request, "app/listing_review.html", {"page": "listing_review", "rows": rows, "stale_days": STALE_DAYS})


@login_required
@require_POST
def api_listing_review(request):
    action = request.POST.get("action", "")
    if action not in ("available", "sold", "rented"):
        return JsonResponse({"success": False}, status=400)
    if request.POST.get("all") == "1":
        qs = stale_listings(request.user)
    else:
        ids = []
        for raw in request.POST.getlist("ids")[:500]:
            try:
                ids.append(uuid.UUID(str(raw)))
            except ValueError:
                continue
        qs = Property.objects.filter(owner=request.user, uuid__in=ids)
    n = qs.update(status=action, updated_at=timezone.now())
    return JsonResponse({"success": True, "updated": n, "left": stale_listings(request.user).count()})
