from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "List / delete properties with an out-of-range price or price_per_sqft"

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="delete the bad rows")

    def handle(self, *args, **opts):
        table = "app_property"
        where = (
            "ABS(price) >= 1e13 OR price IS NULL OR typeof(price) NOT IN ('real','integer','text') "
            "OR ABS(COALESCE(price_per_sqft,0)) >= 1e8"
        )
        with connection.cursor() as cur:
            cur.execute(f"SELECT id, title, price, price_per_sqft FROM {table} WHERE {where}")  # nosec B608
            rows = cur.fetchall()
            for r in rows:
                self.stdout.write(f"id={r[0]} price={r[2]!r} price_per_sqft={r[3]!r} title={str(r[1])[:50]!r}")
            self.stdout.write(self.style.WARNING(f"{len(rows)} bad row(s) found"))
            if rows and opts["delete"]:
                cur.execute(f"DELETE FROM {table} WHERE {where}")  # nosec B608
                self.stdout.write(self.style.SUCCESS(f"Deleted {len(rows)} row(s)"))
            elif rows:
                self.stdout.write("Run again with --delete to remove them.")
