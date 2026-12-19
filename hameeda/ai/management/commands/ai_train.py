from django.core.management.base import BaseCommand

from hameeda.ai.tasks import train_intent, train_lead


class Command(BaseCommand):
    help = "Train the local intent head and/or the lead-scoring model from your own data."

    def add_arguments(self, parser):
        parser.add_argument("what", choices=["intent", "lead", "all"])

    def handle(self, what, **opts):
        if what in ("intent", "all"):
            self.stdout.write(str(train_intent()))
        if what in ("lead", "all"):
            try:
                self.stdout.write(str(train_lead()))
            except ValueError as exc:
                self.stdout.write(self.style.WARNING(f"lead: {exc}"))
