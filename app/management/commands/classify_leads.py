from django.core.management.base import BaseCommand

from app.classify_AI import classify_conversation
from app.models import Conversation


class Command(BaseCommand):
    help = ("Give old conversations a Hot/Warm/Cold label (new ones are labelled automatically). "
            "By default only conversations with no label yet; use --all to redo every one.")

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="re-classify every conversation")

    def handle(self, *args, **opts):
        done = skipped = failed = 0
        for conv in Conversation.objects.select_related("email_channel__user", "instagram_channel__user", "whatsapp_channel__user").order_by("id"):
            qs = conv.message_qs()
            if not opts["all"] and qs.exclude(lead_status__isnull=True).exclude(lead_status="").exists():
                skipped += 1
                continue
            label = classify_conversation(conv)
            if label:
                done += 1
                self.stdout.write(f"conversation {conv.id}: {label}")
            else:
                failed += 1
                self.stdout.write(f"conversation {conv.id}: could not classify (no messages / AI error)")
        self.stdout.write(self.style.SUCCESS(f"classified={done} already-labelled={skipped} failed={failed}"))