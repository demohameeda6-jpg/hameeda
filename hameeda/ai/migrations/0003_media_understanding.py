import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0039_hash_otp"),
        ("hai", "0002_pgvector"),
    ]

    operations = [
        migrations.CreateModel(
            name="PropertyPhotoEmbedding",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("owner_id", models.BigIntegerField(db_index=True)),
                ("source", models.CharField(max_length=500)),
                ("source_hash", models.CharField(max_length=64)),
                ("model", models.CharField(max_length=128)),
                ("dim", models.PositiveSmallIntegerField()),
                ("vector", models.BinaryField()),
                ("caption", models.TextField(blank=True, default="")),
                ("tags", models.JSONField(blank=True, default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "property",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="photo_embeddings",
                        to="app.property",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["owner_id", "model"], name="pphoto_owner_model"
                    )
                ],
                "unique_together": {("property", "source_hash")},
            },
        ),
    ]
