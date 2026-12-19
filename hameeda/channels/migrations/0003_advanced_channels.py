import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0040_advanced_channels"),
        ("hchannels", "0002_media_understanding"),
    ]

    operations = [
        migrations.CreateModel(
            name="CommentRule",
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
                ("media_id", models.CharField(blank=True, default="", max_length=64)),
                (
                    "match",
                    models.CharField(
                        choices=[
                            ("keywords", "Any of the keywords"),
                            ("intent", "AI decides it is a property enquiry"),
                            ("all", "Every comment"),
                        ],
                        default="intent",
                        max_length=10,
                    ),
                ),
                ("keywords", models.JSONField(blank=True, default=list)),
                ("dm_template", models.TextField(blank=True, default="")),
                ("public_replies", models.JSONField(blank=True, default=list)),
                ("use_ai_dm", models.BooleanField(default=True)),
                ("active", models.BooleanField(default=True)),
                ("priority", models.PositiveSmallIntegerField(default=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "instagram_channel",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comment_rules",
                        to="app.instagramchannel",
                    ),
                ),
            ],
            options={
                "ordering": ["priority", "id"],
            },
        ),
        migrations.CreateModel(
            name="CommentEvent",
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
                ("comment_id", models.CharField(max_length=64, unique=True)),
                ("media_id", models.CharField(blank=True, default="", max_length=64)),
                ("commenter_id", models.CharField(max_length=64)),
                (
                    "commenter_username",
                    models.CharField(blank=True, default="", max_length=100),
                ),
                ("text", models.TextField(blank=True, default="")),
                ("decision", models.CharField(default="pending", max_length=20)),
                ("intent", models.CharField(blank=True, default="", max_length=32)),
                ("dm_text", models.TextField(blank=True, default="")),
                (
                    "dm_message_id",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "public_reply_id",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("error", models.CharField(blank=True, default="", max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "instagram_channel",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comment_events",
                        to="app.instagramchannel",
                    ),
                ),
                (
                    "rule",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to="hchannels.commentrule",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="InboundLocation",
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
                ("message_id", models.BigIntegerField(blank=True, null=True)),
                ("latitude", models.FloatField()),
                ("longitude", models.FloatField()),
                ("name", models.CharField(blank=True, default="", max_length=200)),
                ("address", models.CharField(blank=True, default="", max_length=300)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "conversation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="shared_locations",
                        to="app.conversation",
                    ),
                ),
            ],
        ),
    ]
