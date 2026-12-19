import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0035_instagram_sender_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="agentsettings",
            name="alert_email",
            field=models.CharField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="alert_whatsapp",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="daily_summary",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="last_daily_summary_on",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="last_listing_check_on",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="office_name",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="weekly_listing_check",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="conversation",
            name="ai_paused",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="conversation",
            name="ai_paused_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="ReplyCorrection",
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
                ("original_text", models.TextField()),
                ("corrected_text", models.TextField(blank=True, default="")),
                ("rule", models.TextField(blank=True, default="")),
                ("sent_to_buyer", models.BooleanField(default=False)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="corrections",
                        to="app.conversation",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="reply_corrections",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="Handover",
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
                    "reason",
                    models.CharField(
                        choices=[
                            ("human", "Asked for the agent"),
                            ("negotiation", "Negotiation / discount"),
                            ("cant_answer", "Hameeda could not answer"),
                            ("upset", "Sounds upset or confused"),
                            ("ready", "Ready to buy"),
                            ("visit_booked", "Visit booked"),
                        ],
                        max_length=20,
                    ),
                ),
                ("summary", models.TextField(blank=True, default="")),
                ("trigger_text", models.TextField(blank=True, default="")),
                ("paused_ai", models.BooleanField(default=False)),
                ("alert_sent_at", models.DateTimeField(blank=True, null=True)),
                (
                    "alert_channels",
                    models.CharField(blank=True, default="", max_length=60),
                ),
                (
                    "alert_error",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("resolved", models.BooleanField(default=False)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="handovers",
                        to="app.conversation",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="handovers",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(
                        fields=["user", "resolved", "created_at"],
                        name="handover_user_open",
                    )
                ],
            },
        ),
    ]
