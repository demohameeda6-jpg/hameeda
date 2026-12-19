import logging
from datetime import datetime
from datetime import timezone as dt_tz

from celery import shared_task
from django.db import transaction

from . import handover as ho
from .classify_AI import build_history, classify_conversation
from .followups import cancel_pending, schedule_followup
from .models import Conversation, EmailMessage
from .text_clean import strip_quoted_reply
from .utils_ai import AIReplyError, generate_ai_reply
from .utils_gmail_fetch import (
    fetch_gmail_emails,
    fetch_thread_history,
    get_gmail_service,
    mark_gmail_read,
    remember_skipped,
    send_gmail_api,
)

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 40

BLOCKED_SENDER_WORDS = (
    "no-reply", "noreply", "no_reply", "donotreply", "do-not-reply", "do_not_reply",
    "mailer-daemon", "postmaster", "bounce", "automated", "notification",
)
BLOCKED_DOMAINS = (
    "@amazon.", "@flipkart.", "@bigrock.", "@google.", "@facebook.",
    "@instagram.", "@zoho.", "@mailchimp.",
)
BLOCKED_SUBJECTS = (
    "delivery status notification", "mail delivery failed", "undelivered mail",
    "auto reply", "automatic reply", "out of office",
)


def should_reply(sender, subject, body, own_email="", auto_submitted=False):
    sender = (sender or "").lower()
    if not sender or "@" not in sender:
        return False
    if own_email and sender == own_email.lower():
        return False
    if auto_submitted:
        return False
    if any(w in sender for w in BLOCKED_SENDER_WORDS) or any(d in sender for d in BLOCKED_DOMAINS):
        return False
    if subject and any(w in subject.lower() for w in BLOCKED_SUBJECTS):
        return False
    text = (body or "").strip() or ("" if (subject or "").startswith("(no subject)") else (subject or "").strip())
    return len(text) >= 2


def _history(messages_qs):
    return build_history(messages_qs, HISTORY_LIMIT)


def _get_conversation(channel, sender):
    conv = (
        Conversation.objects.filter(platform="email", email_channel=channel, sender=sender).first()
        or Conversation.objects.filter(
            platform="email", email_channel=channel, sender__iendswith=f"<{sender}>"
        ).first()
    )
    return conv or Conversation.objects.create(platform="email", email_channel=channel, sender=sender)


def _seed_from_gmail_thread(channel, conv, mail, service):
    try:
        old = fetch_thread_history(channel, mail["thread_id"], service, skip_ids={mail["id"]})
    except Exception:
        logger.warning("[%s] could not load earlier mails of thread %s", channel.email, mail.get("thread_id"), exc_info=True)
        return
    saved = 0
    for m in old:
        if EmailMessage.objects.filter(external_id=m["id"]).exists():
            continue
        text = strip_quoted_reply(m["text"])
        subject = (m.get("subject") or "")[:500]
        if m["from_me"]:
            row = EmailMessage.objects.create(conversation=conv, sender=channel.email, subject=subject,
                                              body="", reply_body=text, replied=True, external_id=m["id"])
        else:
            row = EmailMessage.objects.create(conversation=conv, sender="customer", subject=subject,
                                              body=text, replied=True, external_id=m["id"])
        if m["ts"]:
            EmailMessage.objects.filter(id=row.id).update(timestamp=datetime.fromtimestamp(m["ts"] / 1000, tz=dt_tz.utc))
        saved += 1
    if saved:
        logger.info("[%s] loaded %d earlier mail(s) of thread %s into conversation %s", channel.email, saved, mail["thread_id"], conv.id)


def _newer_customer_message(conv, platform, incoming):
    if platform == "instagram":
        qs = conv.ig_messages.filter(id__gt=incoming.id).exclude(sender="agent").exclude(body="")
    else:
        qs = conv.wa_messages.filter(id__gt=incoming.id).exclude(sender__in=("agent", "owner")).exclude(body="")
    return qs.exists()


def _safe_classify(conv):
    try:
        logger.info("Lead for conversation %s: %s", conv.id, classify_conversation(conv))
    except Exception:
        logger.exception("Lead classification failed for conversation %s", conv.id)


def _quiet_because_paused(conv, incoming):
    if not ho.ai_paused_for(conv, incoming):
        return False
    text = (incoming.body or "").strip()
    if ho.is_human_request(text):
        ho.open_handover(conv, "human", trigger=text)
    logger.info("Conversation %s is handed over to the agent, Hameeda stays quiet", conv.id)
    return True


def _plan_followup(conv, platform, history_qs):
    if Conversation.objects.filter(id=conv.id, ai_paused=True).exists():
        return
    schedule_followup(conv, platform, _history(history_qs))


def _process_gmail_channel(channel):
    service = get_gmail_service(channel)
    mails = fetch_gmail_emails(channel, service=service)
    if mails:
        logger.info("[%s] %d unread message(s)", channel.email, len(mails))

    mails.sort(key=lambda m: m.get("ts", 0))
    valid = []
    for mail in mails:
        if not (mail["body"] or "").strip() and not mail["subject"].startswith("(no subject)"):
            mail["body"] = mail["subject"]
        if not should_reply(mail["sender"], mail["subject"], mail["body"], channel.email, mail["auto_submitted"]):
            logger.info("[%s] skipping %s (bot/empty/own mail) from %r", channel.email, mail["id"], mail["sender"])
            remember_skipped(mail["id"])
            mark_gmail_read(channel, mail["id"], service)
            continue
        valid.append(mail)
    newest_in_thread = {(m["sender"], m["thread_id"]): m["id"] for m in valid}

    for mail in valid:
        gid, sender, subject = mail["id"], mail["sender"], mail["subject"]
        absorbed = newest_in_thread[(sender, mail["thread_id"])] != gid

        conv = _get_conversation(channel, sender)
        if not conv.sender_username and mail.get("sender_name"):
            conv.sender_username = mail["sender_name"][:255]
            conv.save(update_fields=["sender_username"])
        if mail["thread_id"] and not conv.messages.exists():
            _seed_from_gmail_thread(channel, conv, mail, service)
        incoming, created = EmailMessage.objects.get_or_create(
            external_id=gid,
            defaults={
                "conversation": conv,
                "sender": "customer",
                "subject": subject,
                "body": mail["body"],
                "message_id": mail["message_id"],
                "thread_id": mail["thread_id"],
                "replied": absorbed,
            },
        )
        if absorbed:
            if not incoming.replied:
                EmailMessage.objects.filter(id=incoming.id).update(replied=True)
            mark_gmail_read(channel, gid, service)
            continue
        if incoming.replied:
            mark_gmail_read(channel, gid, service)
            continue
        if created:
            cancel_pending(conv)
        if _quiet_because_paused(conv, incoming):
            EmailMessage.objects.filter(id=incoming.id).update(replied=True)
            mark_gmail_read(channel, gid, service)
            _safe_classify(conv)
            continue

        try:
            reply = generate_ai_reply(_history(conv.messages), channel.user, platform="email", customer_name=conv.sender_username, conversation=conv)
        except AIReplyError as exc:
            logger.error("[%s] AI failed for %s, will retry next poll: %s", channel.email, gid, exc)
            continue

        reply_subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        try:
            send_gmail_api(
                channel, sender, reply_subject, reply,
                message_id=mail["message_id"], thread_id=mail["thread_id"], service=service,
            )
        except Exception:
            logger.exception("[%s] send failed for %s, will retry next poll", channel.email, gid)
            continue

        with transaction.atomic():
            EmailMessage.objects.create(
                conversation=conv, sender="agent", subject=reply_subject, body=reply, replied=True
            )
            incoming.replied = True
            incoming.reply_body = reply
            incoming.save(update_fields=["replied", "reply_body"])
        try:
            mark_gmail_read(channel, gid, service)
        except Exception:
            logger.warning("[%s] could not mark %s as read (already recorded as replied)", channel.email, gid)

        _safe_classify(conv)
        _plan_followup(conv, "email", conv.messages)


@shared_task(name="app.tasks.process_gmail_channels")
def process_gmail_channels():
    from hameeda.channels.tasks import gmail_poll_all
    return gmail_poll_all()


@shared_task(bind=True)
def process_instagram_message(self, conv_id, new_msg_id):
    from hameeda.channels.tasks import reply_turn
    reply_turn.delay(conv_id, new_msg_id)
    return "delegated"


@shared_task(bind=True)
def process_whatsapp_message(self, conv_id, new_msg_id):
    from hameeda.channels.tasks import reply_turn
    reply_turn.delay(conv_id, new_msg_id)
    return "delegated"


from . import tasks_whatsapp