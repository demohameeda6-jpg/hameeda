from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hchannels", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="inboundmedia",
            name="description",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="duration_s",
            field=models.FloatField(default=0.0),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="error",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="kind",
            field=models.CharField(
                choices=[
                    ("audio", "Voice note / audio"),
                    ("image", "Photo"),
                    ("video", "Video"),
                    ("document", "Document"),
                    ("other", "Other"),
                ],
                default="other",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="matched_property_ids",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="message_id",
            field=models.BigIntegerField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="processed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="transcript",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="transcript_confidence",
            field=models.FloatField(default=0.0),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="transcript_language",
            field=models.CharField(blank=True, default="", max_length=12),
        ),
        migrations.AddField(
            model_name="inboundmedia",
            name="visible_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="inboundmedia",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, db_index=True),
        ),
    ]
