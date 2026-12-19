import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("app", "0040_advanced_channels"),
        ("hchannels", "0003_advanced_channels"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Cadence",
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
                ("active", models.BooleanField(default=True)),
                ("is_default", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "owner",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cadences",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="Enrollment",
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
                ("step_index", models.PositiveSmallIntegerField(default=0)),
                ("next_at", models.DateTimeField(blank=True, db_index=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("active", "active"),
                            ("stopped", "stopped"),
                            ("completed", "completed"),
                        ],
                        db_index=True,
                        default="active",
                        max_length=10,
                    ),
                ),
                (
                    "stop_reason",
                    models.CharField(blank=True, default="", max_length=60),
                ),
                ("anchor_at", models.DateTimeField()),
                ("last_sent_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "cadence",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to="hengage.cadence",
                    ),
                ),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="enrollments",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="ListingAlert",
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
                ("score", models.FloatField(default=0.0)),
                ("mode", models.CharField(default="freeform", max_length=12)),
                ("status", models.CharField(default="queued", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="listing_alerts",
                        to="app.conversation",
                    ),
                ),
                (
                    "outbound",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to="hchannels.outboundmessage",
                    ),
                ),
                (
                    "property",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="alerts",
                        to="app.property",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="Touch",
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
                ("kind", models.CharField(default="cadence", max_length=16)),
                ("step_order", models.PositiveSmallIntegerField(default=0)),
                ("mode", models.CharField(default="freeform", max_length=12)),
                ("text", models.TextField(blank=True, default="")),
                (
                    "skipped_reason",
                    models.CharField(blank=True, default="", max_length=80),
                ),
                ("replied", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="touches",
                        to="app.conversation",
                    ),
                ),
                (
                    "enrollment",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="touches",
                        to="hengage.enrollment",
                    ),
                ),
                (
                    "outbound",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to="hchannels.outboundmessage",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="CadenceStep",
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
                ("order", models.PositiveSmallIntegerField()),
                ("delay_hours", models.PositiveIntegerField()),
                (
                    "goal",
                    models.CharField(
                        choices=[
                            ("nudge", "Gentle nudge"),
                            ("value", "Share something new"),
                            ("last_chance", "Last check-in"),
                        ],
                        default="nudge",
                        max_length=12,
                    ),
                ),
                (
                    "policy",
                    models.CharField(
                        choices=[
                            ("window_only", "Only inside the free 24h window"),
                            (
                                "template_ok",
                                "Use an approved template when the window is closed",
                            ),
                        ],
                        default="template_ok",
                        max_length=12,
                    ),
                ),
                (
                    "template_purpose",
                    models.CharField(default="followup", max_length=24),
                ),
                ("instructions", models.TextField(blank=True, default="")),
                (
                    "cadence",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="steps",
                        to="hengage.cadence",
                    ),
                ),
            ],
            options={
                "ordering": ["order"],
                "unique_together": {("cadence", "order")},
            },
        ),
        migrations.AddIndex(
            model_name="enrollment",
            index=models.Index(fields=["status", "next_at"], name="enroll_due"),
        ),
        migrations.AlterUniqueTogether(
            name="listingalert",
            unique_together={("conversation", "property")},
        ),
    ]
