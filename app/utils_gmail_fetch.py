import base64
import logging
import re
from datetime import timezone as dt_timezone
from email.header import decode_header, make_header
from email.mime.text import MIMEText
from email.utils import parseaddr
from html import unescape

from django.utils import timezone
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from .integrations import GOOGLE_TOKEN_URI, google_client_id_secret

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


class GmailAuthError(Exception):
    pass


def get_gmail_service(channel):
    client_id, client_secret = google_client_id_secret()
    expiry = channel.token_expiry
    if expiry is not None and timezone.is_aware(expiry):
        expiry = expiry.astimezone(dt_timezone.utc).replace(tzinfo=None)

    creds = Credentials(
        token=channel.access_token,
        refresh_token=channel.refresh_token,
        token_uri=GOOGLE_TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
        expiry=expiry,
    )

    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            channel.active = False
            channel.save(update_fields=["active"])
            raise GmailAuthError(f"{channel.email}: {exc}") from exc
        channel.access_token = creds.token
        channel.token_expiry = (
            timezone.make_aware(creds.expiry, dt_timezone.utc) if creds.expiry else None
        )
        channel.save(update_fields=["access_token", "token_expiry"])
        logger.info("Refreshed Gmail token for %s", channel.email)

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _decode(data: str, charset: str = "utf-8") -> str:
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    for cs in (charset, "utf-8"):
        try:
            return raw.decode(cs or "utf-8")
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _charset(part) -> str:
    for h in part.get("headers", []) or []:
        if h.get("name", "").lower() == "content-type":
            m = re.search(r"charset=\"?([\w.:-]+)", h.get("value", ""), re.IGNORECASE)
            if m:
                return m.group(1)
    return "utf-8"


def _dh(value: str) -> str:
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        return value or ""


def _walk(part, mime):
    if part.get("mimeType") == mime and part.get("body", {}).get("data"):
        yield _decode(part["body"]["data"], _charset(part))
    for sub in part.get("parts", []) or []:
        yield from _walk(sub, mime)


def extract_body(payload: dict) -> str:
    plain = next(_walk(payload, "text/plain"), "")
    if plain.strip():
        return plain.strip()
    html = next(_walk(payload, "text/html"), "")
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


RECENT_READ_SECONDS = 30 * 60
_SEEN = set()


def remember_skipped(gmail_id):
    if len(_SEEN) > 5000:
        _SEEN.clear()
    _SEEN.add(gmail_id)


def _list_ids(service, query, max_results):
    res = service.users().messages().list(userId="me", labelIds=["INBOX"], maxResults=max_results, q=query).execute()
    return [r["id"] for r in res.get("messages", [])]


def fetch_gmail_emails(channel, service=None, max_results=25):
    import time

    from .models import EmailMessage

    service = service or get_gmail_service(channel)
    unread_ids = _list_ids(service, "is:unread", max_results)
    recent_ids = _list_ids(service, f"after:{int(time.time()) - RECENT_READ_SECONDS}", max_results)

    extra = [i for i in recent_ids if i not in unread_ids and i not in _SEEN]
    if extra:
        done = set(EmailMessage.objects.filter(external_id__in=extra, replied=True).values_list("external_id", flat=True))
        extra = [i for i in extra if i not in done]
    own = (channel.email or "").lower()
    connected = channel.connected_at.timestamp() if getattr(channel, "connected_at", None) else 0

    emails = []
    for gid in unread_ids + extra:
        was_unread = gid in unread_ids
        try:
            data = service.users().messages().get(userId="me", id=gid, format="full").execute()
        except Exception:
            logger.exception("Could not read Gmail message %s", gid)
            continue

        if not was_unread:
            if int(data.get("internalDate") or 0) / 1000 < connected:
                remember_skipped(gid)
                continue
            try:
                thread = service.users().threads().get(
                    userId="me", id=data.get("threadId"), format="metadata", metadataHeaders=["From"]).execute()
                last = (thread.get("messages") or [data])[-1]
                last_from = next((h["value"] for h in last.get("payload", {}).get("headers", [])
                                  if h["name"].lower() == "from"), "")
                if last["id"] != gid or parseaddr(last_from)[1].lower() == own:
                    remember_skipped(gid)
                    continue
            except Exception:
                logger.warning("Could not check thread of read mail %s", gid, exc_info=True)

        headers = {h["name"].lower(): h["value"] for h in data.get("payload", {}).get("headers", [])}
        name, address = parseaddr(headers.get("from", ""))
        name = _dh(name)
        emails.append({
            "id": gid,
            "ts": int(data.get("internalDate") or 0),
            "was_unread": was_unread,
            "thread_id": data.get("threadId"),
            "message_id": headers.get("message-id", ""),
            "sender": address.lower(),
            "sender_name": name,
            "subject": _dh(headers.get("subject", "")) or "(no subject)",
            "body": extract_body(data.get("payload", {})),
            "auto_submitted": headers.get("auto-submitted", "no").lower() != "no"
                              or headers.get("precedence", "").lower() in ("bulk", "list", "junk")
                              or "list-unsubscribe" in headers,
        })
    return emails


def fetch_thread_history(channel, thread_id, service=None, skip_ids=(), max_messages=20):
    if not thread_id:
        return []
    service = service or get_gmail_service(channel)
    thread = service.users().threads().get(userId="me", id=thread_id, format="full").execute()
    own = (channel.email or "").lower()
    out = []
    for data in thread.get("messages", []):
        if data["id"] in skip_ids or "UNREAD" in (data.get("labelIds") or []):
            continue
        headers = {h["name"].lower(): h["value"] for h in data.get("payload", {}).get("headers", [])}
        text = extract_body(data.get("payload", {}))
        if not text:
            continue
        out.append({
            "id": data["id"],
            "from_me": parseaddr(headers.get("from", ""))[1].lower() == own,
            "text": text,
            "subject": _dh(headers.get("subject", "")),
            "ts": int(data.get("internalDate") or 0),
        })
    out.sort(key=lambda m: m["ts"])
    return out[-max_messages:]


def mark_gmail_read(channel, gmail_id, service=None):
    service = service or get_gmail_service(channel)
    service.users().messages().modify(
        userId="me", id=gmail_id, body={"removeLabelIds": ["UNREAD"]}
    ).execute()


def send_gmail_api(channel, to_email, subject, body, message_id=None, thread_id=None, service=None):
    service = service or get_gmail_service(channel)

    message = MIMEText(body, "plain", "utf-8")
    message["to"] = to_email
    message["from"] = channel.email
    message["subject"] = subject
    if message_id:
        message["In-Reply-To"] = message_id
        message["References"] = message_id

    payload = {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}
    if thread_id:
        payload["threadId"] = thread_id

    sent = service.users().messages().send(userId="me", body=payload).execute()
    logger.info("Gmail sent to %s via %s (id=%s)", to_email, channel.email, sent.get("id"))
    return sent