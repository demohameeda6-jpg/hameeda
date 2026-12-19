from django.core.management.base import BaseCommand

from app.followups import run_due_followups


class Command(BaseCommand):
    help = "Send due AI follow-ups now (celery beat does this automatically every minute)"

    def handle(self, *args, **kwargs):
        sent, failed, skipped = run_due_followups()
        self.stdout.write(f"sent={sent} failed={failed} skipped={skipped}")
