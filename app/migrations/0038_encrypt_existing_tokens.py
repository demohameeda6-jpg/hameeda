from django.db import migrations

TARGETS = {
    "EmailChannel": ("app_password", "access_token", "refresh_token"),
    "InstagramChannel": ("access_token",),
    "WhatsAppChannel": ("access_token",),
    "CalendarConnection": ("access_token", "refresh_token"),
}


def encrypt_existing(apps, schema_editor):
    from hameeda.core import crypto
    conn = schema_editor.connection
    qn = conn.ops.quote_name
    for model_name, fields in TARGETS.items():
        Model = apps.get_model("app", model_name)
        table = Model._meta.db_table
        cols = ", ".join(qn(f) for f in fields)
        with conn.cursor() as cur:
            cur.execute(f"SELECT id, {cols} FROM {qn(table)}")
            rows = cur.fetchall()
        for row in rows:
            updates = {}
            for name, value in zip(fields, row[1:]):
                if value and not crypto.is_encrypted(value):
                    updates[name] = crypto.encrypt(value)
            if updates:
                sets = ", ".join(f"{qn(k)} = %s" for k in updates)
                with conn.cursor() as cur:
                    cur.execute(f"UPDATE {qn(table)} SET {sets} WHERE id = %s", [*updates.values(), row[0]])


class Migration(migrations.Migration):
    dependencies = [("app", "0037_encrypt_tokens")]
    operations = [migrations.RunPython(encrypt_existing, migrations.RunPython.noop)]
