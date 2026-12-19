import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("app", "0037_encrypt_tokens"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TrainingExample",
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
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("intent", "Intent"),
                            ("lead", "Lead outcome"),
                            ("reply", "Reply preference"),
                        ],
                        db_index=True,
                        max_length=10,
                    ),
                ),
                (
                    "org_id",
                    models.BigIntegerField(blank=True, db_index=True, null=True),
                ),
                ("text", models.TextField(blank=True, default="")),
                ("label", models.CharField(max_length=40)),
                ("features", models.JSONField(blank=True, default=dict)),
                ("source", models.CharField(default="agent", max_length=20)),
                ("conversation_id", models.BigIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="TurnTrace",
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
                ("conversation_id", models.BigIntegerField(db_index=True)),
                ("org_id", models.BigIntegerField(blank=True, null=True)),
                ("channel", models.CharField(max_length=16)),
                (
                    "inbound_ref",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("outcome", models.CharField(max_length=24)),
                ("intent", models.CharField(blank=True, default="", max_length=32)),
                ("language", models.CharField(blank=True, default="", max_length=12)),
                ("retrieved_ids", models.JSONField(blank=True, default=list)),
                ("tool_calls", models.JSONField(blank=True, default=list)),
                ("guard_events", models.JSONField(blank=True, default=list)),
                ("stages", models.JSONField(blank=True, default=dict)),
                ("total_ms", models.FloatField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
        ),
        migrations.CreateModel(
            name="ClassifierArtifact",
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
                ("kind", models.CharField(db_index=True, max_length=20)),
                ("version", models.PositiveIntegerField()),
                ("org_id", models.BigIntegerField(blank=True, null=True)),
                (
                    "embed_model",
                    models.CharField(blank=True, default="", max_length=128),
                ),
                ("blob", models.BinaryField()),
                ("metrics", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "unique_together": {("kind", "version", "org_id")},
            },
        ),
        migrations.CreateModel(
            name="ConversationSummary",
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
                ("summary", models.TextField(blank=True, default="")),
                ("covers_until_ts", models.DateTimeField(blank=True, null=True)),
                ("covered_messages", models.PositiveIntegerField(default=0)),
                ("model_name", models.CharField(blank=True, default="", max_length=64)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "conversation",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_summary",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="CustomerProfile",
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
                ("name", models.CharField(blank=True, default="", max_length=150)),
                ("phone", models.CharField(blank=True, default="", max_length=40)),
                ("email", models.CharField(blank=True, default="", max_length=254)),
                ("language", models.CharField(blank=True, default="", max_length=12)),
                ("script", models.CharField(blank=True, default="", max_length=16)),
                ("slots", models.JSONField(blank=True, default=dict)),
                ("intents", models.JSONField(blank=True, default=dict)),
                ("sentiment", models.FloatField(default=0.0)),
                ("lead_score", models.FloatField(default=0.0)),
                ("lead_label", models.CharField(blank=True, default="", max_length=8)),
                ("lead_explanation", models.JSONField(blank=True, default=list)),
                ("opted_out", models.BooleanField(default=False)),
                ("opted_out_at", models.DateTimeField(blank=True, null=True)),
                ("shared_property_ids", models.JSONField(blank=True, default=list)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "conversation",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_profile",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="EvalRun",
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
                ("name", models.CharField(max_length=80)),
                ("dataset", models.CharField(max_length=120)),
                ("model_route", models.JSONField(default=list)),
                ("results", models.JSONField(default=dict)),
                ("passed", models.PositiveIntegerField(default=0)),
                ("failed", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="ModelInvocation",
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
                (
                    "org_id",
                    models.BigIntegerField(blank=True, db_index=True, null=True),
                ),
                ("user_id", models.BigIntegerField(blank=True, null=True)),
                (
                    "conversation_id",
                    models.BigIntegerField(blank=True, db_index=True, null=True),
                ),
                ("task", models.CharField(db_index=True, max_length=32)),
                ("model_name", models.CharField(max_length=64)),
                ("model_id", models.CharField(max_length=128)),
                ("locality", models.CharField(default="local", max_length=8)),
                ("outcome", models.CharField(default="ok", max_length=16)),
                ("error", models.CharField(blank=True, default="", max_length=255)),
                ("prompt_tokens", models.PositiveIntegerField(default=0)),
                ("completion_tokens", models.PositiveIntegerField(default=0)),
                ("latency_ms", models.FloatField(default=0)),
                (
                    "cost_usd",
                    models.DecimalField(decimal_places=6, default=0, max_digits=12),
                ),
                ("fallback_depth", models.PositiveSmallIntegerField(default=0)),
                ("request_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={
                "indexes": [
                    models.Index(fields=["org_id", "created_at"], name="inv_org_time"),
                    models.Index(
                        fields=["task", "outcome", "created_at"],
                        name="inv_task_outcome",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="PropertyEmbedding",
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
                ("model", models.CharField(max_length=128)),
                ("dim", models.PositiveSmallIntegerField()),
                ("vector", models.BinaryField()),
                ("content_hash", models.CharField(max_length=64)),
                ("document", models.TextField()),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "property",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="embedding",
                        to="app.property",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["owner_id", "model"], name="pemb_owner_model")
                ],
            },
        ),
    ]
