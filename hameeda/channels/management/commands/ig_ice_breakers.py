from django.core.management.base import BaseCommand, CommandError

from app.models import InstagramChannel
from hameeda.channels.instagram.adapter import adapter

DEFAULTS = [
    {"question": "Show me properties for sale", "payload": "I want to buy a property. What do you have?"},
    {"question": "Looking for a flat on rent", "payload": "I am looking for a flat on rent."},
    {"question": "Book a site visit", "payload": "I would like to book a site visit."},
    {"question": "Talk to the agent", "payload": "hmd:agent:"},
]


class Command(BaseCommand):
    help = "Set Instagram ice breakers (the tap-to-start questions shown to new DMs) for one or all connected accounts."

    def add_arguments(self, parser):
        parser.add_argument("--account", help="Instagram username; default all active accounts")
        parser.add_argument("--question", action="append", default=[], help='"Question text|message sent when tapped" (max 4)')

    def handle(self, account=None, question=(), **opts):
        qs = InstagramChannel.objects.filter(active=True)
        if account:
            qs = qs.filter(username__iexact=account.lstrip("@"))
        if not qs.exists():
            raise CommandError("no matching active Instagram account")
        questions = DEFAULTS
        if question:
            questions = []
            for q in question[:4]:
                text, _, payload = q.partition("|")
                if not text.strip():
                    raise CommandError(f"bad --question {q!r}")
                questions.append({"question": text.strip(), "payload": (payload or text).strip()})
        for ch in qs:
            res = adapter.set_ice_breakers(ch, questions)
            self.stdout.write(self.style.SUCCESS(f"@{ch.username}: {res}"))
