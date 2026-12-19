from django.db import migrations


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as c:
        c.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        if not c.fetchone():
            return
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        c.execute("ALTER TABLE hai_propertyembedding ADD COLUMN IF NOT EXISTS emb vector(1024)")
        c.execute("CREATE INDEX IF NOT EXISTS pemb_hnsw ON hai_propertyembedding USING hnsw (emb vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
        c.execute("CREATE INDEX IF NOT EXISTS app_property_fts ON app_property USING gin (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(address,'') || ' ' || coalesce(city,'') || ' ' || coalesce(description,'')))")


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as c:
        c.execute("DROP INDEX IF EXISTS pemb_hnsw")
        c.execute("DROP INDEX IF EXISTS app_property_fts")
        c.execute("ALTER TABLE hai_propertyembedding DROP COLUMN IF EXISTS emb")


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("hai", "0001_initial"), ("app", "0038_encrypt_existing_tokens")]
    operations = [migrations.RunPython(forwards, backwards)]
