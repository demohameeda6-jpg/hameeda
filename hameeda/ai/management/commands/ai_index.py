from django.core.management.base import BaseCommand

from hameeda.ai.rag.indexer import index_owner


class Command(BaseCommand):
    help = "Embed listings for semantic search (local embedding model via the inference service)."

    def add_arguments(self, parser):
        parser.add_argument("--owner", type=int, help="only this user id")
        parser.add_argument("--force", action="store_true")

    def handle(self, owner=None, force=False, **opts):
        from app.models import Property
        owners = [owner] if owner else list(Property.objects.exclude(owner_id=None).values_list("owner_id", flat=True).distinct())
        total = 0
        for o in owners:
            n = index_owner(o, force=force)
            total += n
            self.stdout.write(f"owner {o}: {n} embedded")
        self.stdout.write(self.style.SUCCESS(f"{total} listing(s) embedded"))
