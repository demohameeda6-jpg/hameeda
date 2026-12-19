import hashlib
import hmac
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT = 20
MAX_TEXT = 4000


class WhatsAppError(Exception):
    pass


def graph(path: str = "") -> str:
    version = settings.WHATSAPP_GRAPH_VERSION or settings.META_GRAPH_VERSION
    return f"https://graph.facebook.com/{version}/{path.lstrip('/')}"


def app_id() -> str:
    return settings.WHATSAPP_APP_ID or settings.META_APP_ID


def app_secret() -> str:
    return settings.WHATSAPP_APP_SECRET or settings.META_APP_SECRET


def verify_token() -> str:
    return settings.WHATSAPP_VERIFY_TOKEN or settings.META_VERIFY_TOKEN


def channel_token(channel) -> str:
    return settings.WHATSAPP_ACCESS_TOKEN or channel.access_token


def registration_pin(phone_number_id: str) -> str:
    pin = (settings.WHATSAPP_REGISTRATION_PIN or "").strip()
    if pin.isdigit() and len(pin) == 6:
        return pin
    digest = hmac.new(settings.SECRET_KEY.encode(), f"wa-pin:{phone_number_id}".encode(), hashlib.sha256).hexdigest()
    return f"{int(digest[:12], 16) % 1_000_000:06d}"


def verify_signature(raw_body: bytes, header: str) -> bool:
    if not settings.META_VERIFY_SIGNATURE:
        return True
    secret = app_secret()
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def _error_text(resp) -> str:
    try:
        err = resp.json().get("error", {})
        msg = err.get("error_user_msg") or err.get("message") or resp.text[:200]
        code = err.get("code")
        return f"{msg} (code {code})" if code else msg
    except ValueError:
        return f"HTTP {resp.status_code}: {resp.text[:200]}"


def _call(method, path, token=None, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        resp = requests.request(method, graph(path), headers=headers, timeout=TIMEOUT, **kw)
    except requests.RequestException as exc:
        raise WhatsAppError(f"Network error talking to Meta: {exc}") from exc
    if resp.status_code >= 400:
        raise WhatsAppError(_error_text(resp))
    try:
        return resp.json()
    except ValueError:
        return {}


def exchange_code(code: str) -> dict:
    data = _call("GET", "oauth/access_token", params={
        "client_id": app_id(), "client_secret": app_secret(), "code": code,
    })
    if not data.get("access_token"):
        raise WhatsAppError("Meta did not return an access token for that code (codes are single-use and expire fast).")
    return data


def find_waba_ids(token: str) -> list:
    data = _call("GET", "debug_token", params={
        "input_token": token, "access_token": f"{app_id()}|{app_secret()}",
    })
    ids = []
    for scope in (data.get("data") or {}).get("granular_scopes", []):
        if scope.get("scope", "").startswith("whatsapp_business"):
            ids.extend(scope.get("target_ids") or [])
    return list(dict.fromkeys(ids))


def list_phone_numbers(waba_id: str, token: str) -> list:
    data = _call("GET", f"{waba_id}/phone_numbers", token, params={
        "fields": "id,display_phone_number,verified_name,platform_type,is_on_biz_app,status",
    })
    return data.get("data", [])


def subscribe_waba(waba_id: str, token: str) -> None:
    _call("POST", f"{waba_id}/subscribed_apps", token)


def unsubscribe_waba(waba_id: str, token: str) -> None:
    _call("DELETE", f"{waba_id}/subscribed_apps", token)


def register_number(phone_number_id: str, token: str) -> None:
    _call("POST", f"{phone_number_id}/register", token, json={
        "messaging_product": "whatsapp", "pin": registration_pin(phone_number_id),
    })


def request_sync(phone_number_id: str, token: str, sync_type: str) -> None:
    _call("POST", f"{phone_number_id}/smb_app_data", token, json={
        "messaging_product": "whatsapp", "sync_type": sync_type,
    })


def send_whatsapp_message(channel, to_wa_id: str, text: str) -> str:
    data = _call("POST", f"{channel.phone_number_id}/messages", channel_token(channel), json={
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_wa_id,
        "type": "text",
        "text": {"preview_url": True, "body": (text or "")[:MAX_TEXT]},
    })
    msgs = data.get("messages") or []
    return msgs[0].get("id", "") if msgs else ""
