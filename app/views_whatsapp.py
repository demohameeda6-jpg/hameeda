import json
import logging
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from .models import WhatsAppChannel
from .utils_whatsapp import (
    WhatsAppError,
    channel_token,
    exchange_code,
    find_waba_ids,
    list_phone_numbers,
    register_number,
    request_sync,
    subscribe_waba,
    unsubscribe_waba,
)

logger = logging.getLogger(__name__)


def _fail(msg, status=400):
    logger.error("WhatsApp connect failed: %s", msg)
    return JsonResponse({"success": False, "message": msg}, status=status)


@login_required
@require_POST
def whatsapp_complete(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except ValueError:
        return _fail(tr("Invalid request."))

    code = (body.get("code") or "").strip()
    waba_id = str(body.get("waba_id") or "").strip()
    wanted_pid = str(body.get("phone_number_id") or "").strip()
    asked_coex = bool(body.get("coexistence"))
    if not code:
        return _fail(tr("Meta did not return an authorization code. Please try again."))

    warnings = []
    try:
        tok = exchange_code(code)
        token = tok["access_token"]
        expires_at = timezone.now() + timedelta(seconds=int(tok["expires_in"])) if tok.get("expires_in") else None

        if not waba_id:
            ids = find_waba_ids(token)
            if not ids:
                return _fail(tr("Could not find the WhatsApp Business Account that was just connected."))
            waba_id = ids[0]

        numbers = list_phone_numbers(waba_id, token)
        phone = next((n for n in numbers if n.get("id") == wanted_pid), None) or (numbers[0] if numbers else None)
        if not phone:
            return _fail(tr("That WhatsApp account has no phone number yet. Add a number in the signup flow and try again."))
        pid = phone["id"]

        mine = WhatsAppChannel.objects.filter(user=request.user).first()
        if mine and mine.phone_number_id != pid:
            return _fail(tr("WhatsApp is already connected. Delete it first to connect a different number."))
        if WhatsAppChannel.objects.filter(phone_number_id=pid).exclude(user=request.user).exists():
            return _fail(tr("This WhatsApp number is already connected to another Hameeda account."))

        is_coex = phone.get("is_on_biz_app")
        is_coex = asked_coex if is_coex is None else bool(is_coex)

        subscribe_waba(waba_id, token)

        note = ""
        already_synced = bool(mine and mine.is_coexistence and mine.sync_note in ("sync requested", "history imported", "history not shared"))
        if is_coex:
            if not already_synced:
                for kind in ("smb_app_state_sync", "history"):
                    try:
                        request_sync(pid, token, kind)
                    except WhatsAppError as exc:
                        warnings.append(f"{kind}: {exc}")
                note = "sync requested" if not warnings else "sync issue"
        else:
            try:
                register_number(pid, token)
                note = "registered"
            except WhatsAppError as exc:
                warnings.append(f"register: {exc}")
                note = "register issue"

        defaults = {
            "waba_id": waba_id,
            "display_phone_number": phone.get("display_phone_number", ""),
            "verified_name": phone.get("verified_name", ""),
            "access_token": token,
            "token_expires_at": expires_at,
            "is_coexistence": is_coex,
            "active": True,
        }
        if note:
            defaults["sync_note"] = note
        channel, created = WhatsAppChannel.objects.update_or_create(
            user=request.user, phone_number_id=pid, defaults=defaults
        )
        logger.info("WhatsApp connected: %s waba=%s coexistence=%s created=%s warnings=%s",
                    channel.display_phone_number, waba_id, is_coex, created, warnings)

    except WhatsAppError as exc:
        return _fail(str(exc), status=502)
    except Exception as exc:
        logger.exception("WhatsApp complete crashed")
        return _fail(f"WhatsApp connection failed: {exc}", status=500)

    return JsonResponse({
        "success": True,
        "number": channel.display_phone_number,
        "coexistence": channel.is_coexistence,
        "warnings": warnings,
    })


@login_required
def delete_whatsapp_channel(request, channel_id):
    if request.method != "POST":
        return JsonResponse({"deleted": False}, status=405)
    ch = WhatsAppChannel.objects.filter(id=channel_id, user=request.user).first()
    if not ch:
        return JsonResponse({"deleted": False, "message": tr("Connection not found")}, status=404)
    try:
        unsubscribe_waba(ch.waba_id, channel_token(ch))
    except WhatsAppError as exc:
        logger.warning("Could not unsubscribe WABA %s: %s", ch.waba_id, exc)
    ch.delete()
    return JsonResponse({"deleted": True})


@login_required
@require_POST
def whatsapp_manual(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except ValueError:
        return _fail(tr("Invalid request."))
    waba_id = str(body.get("waba_id") or "").strip()
    pid = str(body.get("phone_number_id") or "").strip()
    token = (body.get("access_token") or "").strip()
    if not (waba_id.isdigit() and pid.isdigit() and token):
        return _fail(tr("Enter the WhatsApp Business Account ID, the phone number ID and the access token."))

    mine = WhatsAppChannel.objects.filter(user=request.user).first()
    if mine and mine.phone_number_id != pid:
        return _fail(tr("WhatsApp is already connected. Delete it first to connect a different number."))
    if WhatsAppChannel.objects.filter(phone_number_id=pid).exclude(user=request.user).exists():
        return _fail(tr("This WhatsApp number is already connected to another Hameeda account."))

    warnings = []
    try:
        numbers = list_phone_numbers(waba_id, token)
        phone = next((n for n in numbers if n.get("id") == pid), None)
        if not phone:
            return _fail(tr("That phone number ID was not found in this WhatsApp account (or the token has no access to it)."))
        subscribe_waba(waba_id, token)
        is_coex = bool(phone.get("is_on_biz_app"))
        if not is_coex and phone.get("status") not in ("CONNECTED",):
            try:
                register_number(pid, token)
            except WhatsAppError as exc:
                warnings.append(f"register: {exc}")
        channel, _ = WhatsAppChannel.objects.update_or_create(
            user=request.user, phone_number_id=pid,
            defaults={
                "waba_id": waba_id,
                "display_phone_number": phone.get("display_phone_number", ""),
                "verified_name": phone.get("verified_name", ""),
                "access_token": token,
                "token_expires_at": None,
                "is_coexistence": is_coex,
                "sync_note": "manual",
                "active": True,
            },
        )
        logger.info("WhatsApp connected manually: %s waba=%s", channel.display_phone_number, waba_id)
    except WhatsAppError as exc:
        return _fail(str(exc), status=502)
    except Exception as exc:
        logger.exception("WhatsApp manual connect crashed")
        return _fail(f"WhatsApp connection failed: {exc}", status=500)
    return JsonResponse({"success": True, "number": channel.display_phone_number, "warnings": warnings})
