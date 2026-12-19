import logging

from django.db import transaction

from hameeda.core.observability import metrics

from .. import debounce, store
from . import gmail
from .headers import should_reply

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


def _conversation(channel, sender, name=""):
    from app.models import Conversation
    conv = (Conversation.objects.filter(platform="email", email_channel=channel, sender=sender).first()
            or Conversation.objects.filter(platform="email", email_channel=channel, sender__iendswith=f"<{sender}>").first())
    if conv:
        return conv
    conv, _ = store.get_or_create_conversation("email", channel, sender, name)
    return conv


def ingest(channel, mails, service=None):
    from app.followups import cancel_pending
    from app.models import EmailMessage
    from app.tasks import _seed_from_gmail_thread
    from app.utils_gmail_fetch import mark_gmail_read, remember_skipped
    mails = sorted(mails, key=lambda m: m.get("ts", 0))
    valid = []
    for mail in mails:
        if not (mail["body"] or "").strip() and not mail["subject"].startswith("(no subject)"):
            mail["body"] = mail["subject"]
        if not should_reply(mail["sender"], mail["subject"], mail["body"], channel.email, mail.get("auto_submitted")):
            remember_skipped(mail["id"])
            try:
                mark_gmail_read(channel, mail["id"], service)
            except Exception:
                _log.debug("suppressed %s", "error", exc_info=True)
                pass
            metrics.webhooks.labels("email", "mail", "skipped").inc()
            continue
        valid.append(mail)
    newest = {(m["sender"], m["thread_id"]): m["id"] for m in valid}
    queued = 0
    for mail in valid:
        absorbed = newest[(mail["sender"], mail["thread_id"])] != mail["id"]
        conv = _conversation(channel, mail["sender"], mail.get("sender_name", ""))
        if mail.get("thread_id") and not conv.messages.exists() and service is not None:
            _seed_from_gmail_thread(channel, conv, mail, service)
        with transaction.atomic():
            row, created = EmailMessage.objects.get_or_create(
                external_id=mail["id"],
                defaults={"conversation": conv, "sender": "customer", "subject": mail["subject"][:500], "body": mail["body"],
                          "message_id": mail.get("message_id", ""), "thread_id": mail.get("thread_id"), "replied": absorbed},
            )
        try:
            mark_gmail_read(channel, mail["id"], service)
        except Exception:
            logger.debug("mark read failed", exc_info=True)
        if not created or absorbed or row.replied:
            continue
        from hameeda.engage.engine import stop as stop_cadence
        stop_cadence(conv, "customer_replied")
        cancel_pending(conv)
        debounce.schedule(conv.pk, row.pk, "email")
        queued += 1
        metrics.webhooks.labels("email", "mail", "ok").inc()
    return queued


def sync_channel(channel):
    from app.utils_gmail_fetch import fetch_gmail_emails, get_gmail_service
    service = get_gmail_service(channel)
    watch = getattr(channel, "gmail_watch", None)
    if watch is not None and watch.history_id:
        ids, latest = gmail.new_message_ids(channel, watch.history_id)
        if ids is None:
            logger.info("Gmail history expired for channel %s, full resync", channel.pk)
        elif not ids:
            gmail.mark_synced(channel, latest)
            return 0
    mails = fetch_gmail_emails(channel, service=service)
    n = ingest(channel, mails, service)
    if watch is not None:
        profile = service.users().getProfile(userId="me").execute()
        gmail.mark_synced(channel, str(profile.get("historyId", watch.history_id)))
    return n
