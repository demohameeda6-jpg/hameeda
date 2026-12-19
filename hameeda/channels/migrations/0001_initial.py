import django.db.models.deletion
import django.utils.timezone
import hameeda.core.fields
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("app", "0037_encrypt_tokens"),
    ]

    operations = [
        migrations.CreateModel(
            name="GmailWatch",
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
                ("history_id", models.CharField(blank=True, default="", max_length=40)),
                ("expiration", models.DateTimeField(blank=True, null=True)),
                ("topic", models.CharField(blank=True, default="", max_length=255)),
                ("last_sync_at", models.DateTimeField(blank=True, null=True)),
                (
                    "last_error",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "email_channel",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gmail_watch",
                        to="app.emailchannel",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="InboundMedia",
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
                    "channel",
                    models.CharField(
                        choices=[
                            ("whatsapp", "WhatsApp"),
                            ("instagram", "Instagram"),
                            ("email", "Email"),
                        ],
                        max_length=16,
                    ),
                ),
                ("external_id", models.CharField(max_length=255, unique=True)),
                ("mime_type", models.CharField(max_length=100)),
                ("size_bytes", models.PositiveIntegerField(default=0)),
                ("sha256", models.CharField(blank=True, default="", max_length=64)),
                ("file", models.FileField(blank=True, upload_to="inbound/%Y/%m/")),
                ("caption", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="media",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="OutboundMessage",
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
                    "uuid",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                (
                    "channel",
                    models.CharField(
                        choices=[
                            ("whatsapp", "WhatsApp"),
                            ("instagram", "Instagram"),
                            ("email", "Email"),
                        ],
                        db_index=True,
                        max_length=16,
                    ),
                ),
                ("account_ref", models.CharField(max_length=64)),
                ("recipient", models.CharField(max_length=255)),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("text", "text"),
                            ("template", "template"),
                            ("interactive", "interactive"),
                            ("media", "media"),
                            ("email", "email"),
                        ],
                        default="text",
                        max_length=12,
                    ),
                ),
                (
                    "origin",
                    models.CharField(
                        choices=[
                            ("ai", "AI reply"),
                            ("followup", "Follow-up"),
                            ("manual", "Manual"),
                            ("alert", "Agent alert"),
                            ("system", "System"),
                        ],
                        default="ai",
                        max_length=10,
                    ),
                ),
                ("payload", hameeda.core.fields.EncryptedJSONField()),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "queued"),
                            ("sending", "sending"),
                            ("sent", "sent"),
                            ("delivered", "delivered"),
                            ("read", "read"),
                            ("failed", "failed"),
                            ("cancelled", "cancelled"),
                            ("expired", "expired"),
                        ],
                        db_index=True,
                        default="queued",
                        max_length=10,
                    ),
                ),
                ("priority", models.PositiveSmallIntegerField(default=5)),
                ("dedupe_key", models.CharField(max_length=160, unique=True)),
                (
                    "external_id",
                    models.CharField(
                        blank=True, db_index=True, default="", max_length=255
                    ),
                ),
                (
                    "legacy_model",
                    models.CharField(blank=True, default="", max_length=40),
                ),
                ("legacy_id", models.BigIntegerField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("max_attempts", models.PositiveSmallIntegerField(default=6)),
                (
                    "next_attempt_at",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.now
                    ),
                ),
                ("last_error", models.TextField(blank=True, default="")),
                ("error_code", models.CharField(blank=True, default="", max_length=40)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("delivered_at", models.DateTimeField(blank=True, null=True)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="outbound",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="DeliveryEvent",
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
                    "channel",
                    models.CharField(
                        choices=[
                            ("whatsapp", "WhatsApp"),
                            ("instagram", "Instagram"),
                            ("email", "Email"),
                        ],
                        max_length=16,
                    ),
                ),
                ("external_id", models.CharField(db_index=True, max_length=255)),
                ("status", models.CharField(max_length=16)),
                ("error_code", models.CharField(blank=True, default="", max_length=40)),
                (
                    "error_title",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "occurred_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "outbound",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="events",
                        to="hchannels.outboundmessage",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="WebhookEvent",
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
                    "channel",
                    models.CharField(
                        choices=[
                            ("whatsapp", "WhatsApp"),
                            ("instagram", "Instagram"),
                            ("email", "Email"),
                        ],
                        max_length=16,
                    ),
                ),
                ("dedupe_key", models.CharField(max_length=128, unique=True)),
                ("payload", hameeda.core.fields.EncryptedJSONField()),
                ("payload_bytes", models.PositiveIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("received", "received"),
                            ("processing", "processing"),
                            ("done", "done"),
                            ("failed", "failed"),
                            ("ignored", "ignored"),
                        ],
                        db_index=True,
                        default="received",
                        max_length=12,
                    ),
                ),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("error", models.TextField(blank=True, default="")),
                (
                    "received_at",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.now
                    ),
                ),
                ("processed_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["status", "received_at"], name="whe_status_time"
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="WhatsAppTemplate",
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
                ("name", models.CharField(max_length=512)),
                ("language", models.CharField(max_length=16)),
                ("category", models.CharField(blank=True, default="", max_length=32)),
                ("status", models.CharField(default="APPROVED", max_length=24)),
                ("components", models.JSONField(blank=True, default=list)),
                ("purpose", models.CharField(blank=True, default="", max_length=24)),
                ("synced_at", models.DateTimeField(auto_now=True)),
                (
                    "channel",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="templates",
                        to="app.whatsappchannel",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="outboundmessage",
            index=models.Index(fields=["status", "next_attempt_at"], name="out_due"),
        ),
        migrations.AddIndex(
            model_name="outboundmessage",
            index=models.Index(
                fields=["channel", "account_ref", "status"], name="out_account_status"
            ),
        ),
        migrations.AlterUniqueTogether(
            name="deliveryevent",
            unique_together={("channel", "external_id", "status")},
        ),
        migrations.AlterUniqueTogether(
            name="whatsapptemplate",
            unique_together={("channel", "name", "language")},
        ),
    ]
