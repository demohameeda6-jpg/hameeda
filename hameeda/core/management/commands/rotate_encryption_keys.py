from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from hameeda.core import crypto
from hameeda.core.fields import EncryptedJSONField, EncryptedTextField


class Command(BaseCommand):
    help = "Re-encrypt encrypted columns with the primary key (FIELD_ENCRYPTION_KEYS[0]) and encrypt legacy plaintext."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=500)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, batch, dry_run, **opts):
        total = 0
        qn = connection.ops.quote_name
        for model in apps.get_models():
            fields = [f for f in model._meta.concrete_fields if isinstance(f, (EncryptedTextField, EncryptedJSONField))]
            if not fields:
                continue
            pk_col = model._meta.pk.column
            cols = ", ".join(qn(f.column) for f in fields)
            sql = f"SELECT {qn(pk_col)}, {cols} FROM {qn(model._meta.db_table)} WHERE {qn(pk_col)} > %s ORDER BY {qn(pk_col)} LIMIT %s"  # nosec B608
            last, changed = 0, 0
            while True:
                with connection.cursor() as cur:
                    cur.execute(sql, [last, batch])
                    rows = cur.fetchall()
                if not rows:
                    break
                last = rows[-1][0]
                with transaction.atomic():
                    for row in rows:
                        dirty = [f.attname for f, stored in zip(fields, row[1:]) if stored and crypto.needs_rotation(stored)]
                        if dirty:
                            changed += 1
                            if not dry_run:
                                model._base_manager.get(pk=row[0]).save(update_fields=dirty)
            total += changed
            self.stdout.write(f"{model._meta.label}: {changed} row(s) {'would be ' if dry_run else ''}re-encrypted")
        self.stdout.write(self.style.SUCCESS(f"done, {total} row(s)"))
