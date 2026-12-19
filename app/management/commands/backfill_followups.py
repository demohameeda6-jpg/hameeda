from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from app.classify_AI import build_history
from app.followups import (
    IG_SAFETY,
    IG_WINDOW,
    MAX_ATTEMPTS,
    MIN_DELAY,
    last_customer_message,
    schedule_followup,
)
from app.models import Conversation, FollowUp


def _we_spoke_last(conv):
    qs = conv.message_qs()
    last = qs.order_by("-timestamp", "-id").first()
    if not last:
        return False
    return last.sender == "agent" or bool(last.replied and last.reply_body)


class Command(BaseCommand):
    help = "Create follow-ups for old conversations that need one but have none"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="show what would be scheduled, save nothing")
        parser.add_argument("--platform", choices=["email", "instagram", "whatsapp"], help="only this platform")
        parser.add_argument("--days", type=int, default=14, help="only chats whose customer's last message is this recent (default 14)")
        parser.add_argument("--limit", type=int, default=50, help="max AI calls per run (default 50)")
        parser.add_argument("--conversation", type=int, help="only this conversation id")

    def handle(self, *args, **o):
        now = timezone.now()
        qs = Conversation.objects.select_related("email_channel", "instagram_channel", "whatsapp_channel").order_by("-id")
        if o["platform"]:
            qs = qs.filter(platform=o["platform"])
        if o["conversation"]:
            qs = qs.filter(id=o["conversation"])

        stats = {"checked": 0, "created": 0, "none_needed": 0, "skipped": 0}
        calls = 0
        for conv in qs.iterator():
            if calls >= o["limit"]:
                self.stdout.write(f"Reached --limit {o['limit']}; run again for more.")
                break
            ch = conv.channel()
            if not ch or not ch.active:
                continue
            last_in = last_customer_message(conv, conv.platform)
            if not last_in or last_in.timestamp < now - timedelta(days=o["days"]):
                continue
            stats["checked"] += 1

            if not _we_spoke_last(conv):
                stats["skipped"] += 1; continue
            if FollowUp.objects.filter(conversation=conv, sent=False, attempts__lt=MAX_ATTEMPTS).exists():
                stats["skipped"] += 1; continue
            if FollowUp.objects.filter(conversation=conv, created_at__gt=last_in.timestamp).exists():
                stats["skipped"] += 1; continue
            if conv.platform in ("instagram", "whatsapp") and now > last_in.timestamp + IG_WINDOW - IG_SAFETY - MIN_DELAY:
                self.stdout.write(f"#{conv.id} {conv.display_name}: 24h window closed, cannot message")
                stats["skipped"] += 1; continue

            history = build_history(conv.message_qs(), 20)
            calls += 1
            with transaction.atomic():
                fu = schedule_followup(conv, conv.platform, history)
                if o["dry_run"]:
                    transaction.set_rollback(True)
            name = conv.display_name
            if fu:
                stats["created"] += 1
                when = timezone.localtime(fu.scheduled_for).strftime("%d %b %H:%M")
                self.stdout.write(f"#{conv.id} {name}: follow-up {when} -> {fu.message}")
            else:
                stats["none_needed"] += 1
                self.stdout.write(f"#{conv.id} {name}: no follow-up needed")

        tag = " (dry run, nothing saved)" if o["dry_run"] else ""
        self.stdout.write(self.style.SUCCESS(
            f"checked={stats['checked']} created={stats['created']} none_needed={stats['none_needed']} skipped={stats['skipped']}{tag}"))