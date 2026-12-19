import logging
from datetime import datetime
from datetime import timezone as dt_tz

from django.conf import settings
from django.utils import timezone

from ..models import GmailWatch

logger = logging.getLogger(__name__)


def service_for(channel):
    from app.utils_gmail_fetch import get_gmail_service
    return get_gmail_service(channel)


def topic():
    return getattr(settings, "GMAIL_PUBSUB_TOPIC", "")


def start_watch(channel):
    if not topic():
        return None
    svc = service_for(channel)
    resp = svc.users().watch(userId="me", body={"topicName": topic(), "labelIds": ["INBOX"], "labelFilterBehavior": "include"}).execute()
    exp = datetime.fromtimestamp(int(resp["expiration"]) / 1000, tz=dt_tz.utc)
    w, _ = GmailWatch.objects.update_or_create(email_channel=channel, defaults={
        "history_id": str(resp.get("historyId", "")), "expiration": exp, "topic": topic(), "last_error": ""})
    logger.info("Gmail watch started for channel %s until %s", channel.pk, exp)
    return w


def stop_watch(channel):
    try:
        service_for(channel).users().stop(userId="me").execute()
    except Exception:
        logger.debug("gmail stop failed", exc_info=True)
    GmailWatch.objects.filter(email_channel=channel).update(expiration=None)


def new_message_ids(channel, start_history_id: str):
    svc = service_for(channel)
    ids, page, latest = [], None, start_history_id
    while True:
        try:
            resp = svc.users().history().list(userId="me", startHistoryId=start_history_id, historyTypes=["messageAdded"],
                                              labelId="INBOX", pageToken=page, maxResults=200).execute()
        except Exception as exc:
            if "404" in str(exc) or "notFound" in str(exc):
                return None, None
            raise
        for h in resp.get("history", []):
            for added in h.get("messagesAdded", []):
                msg = added.get("message") or {}
                if "INBOX" in (msg.get("labelIds") or []) and "SENT" not in (msg.get("labelIds") or []):
                    ids.append(msg["id"])
        latest = resp.get("historyId", latest)
        page = resp.get("nextPageToken")
        if not page:
            break
    return list(dict.fromkeys(ids)), str(latest)


def mark_synced(channel, history_id):
    GmailWatch.objects.filter(email_channel=channel).update(history_id=history_id, last_sync_at=timezone.now(), last_error="")


def verify_push_jwt(auth_header: str) -> bool:
    audience = getattr(settings, "GMAIL_PUSH_AUDIENCE", "")
    sa_email = getattr(settings, "GMAIL_PUSH_SERVICE_ACCOUNT", "")
    if not audience:
        return bool(settings.DEBUG)
    if not auth_header.startswith("Bearer "):
        return False
    try:
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token
        claims = id_token.verify_oauth2_token(auth_header[7:], g_requests.Request(), audience=audience)
    except Exception:
        logger.warning("Gmail push JWT rejected", exc_info=True)
        return False
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        return False
    if sa_email and claims.get("email") != sa_email:
        return False
    return bool(claims.get("email_verified", True))
