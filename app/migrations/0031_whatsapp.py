import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("app", "0030_alter_property_price"),
    ]

    operations = [
        migrations.CreateModel(
            name="WhatsAppChannel",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("waba_id", models.CharField(max_length=50)),
                ("phone_number_id", models.CharField(max_length=50, unique=True)),
                ("display_phone_number", models.CharField(blank=True, default="", max_length=40)),
                ("verified_name", models.CharField(blank=True, default="", max_length=255)),
                ("business_id", models.CharField(blank=True, default="", max_length=50)),
                ("access_token", models.TextField()),
                ("token_expires_at", models.DateTimeField(blank=True, null=True)),
                ("is_coexistence", models.BooleanField(default=False)),
                ("sync_note", models.CharField(blank=True, default="", max_length=255)),
                ("active", models.BooleanField(default=True)),
                ("connected_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name="conversation",
            name="whatsapp_channel",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="app.whatsappchannel"),
        ),
        migrations.AlterField(
            model_name="conversation",
            name="platform",
            field=models.CharField(choices=[("email", "Email"), ("instagram", "Instagram"), ("whatsapp", "WhatsApp")], max_length=20),
        ),
        migrations.AlterField(
            model_name="followup",
            name="platform",
            field=models.CharField(choices=[("email", "Email"), ("instagram", "Instagram"), ("whatsapp", "WhatsApp")], max_length=20),
        ),
        migrations.CreateModel(
            name="WhatsAppMessage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sender", models.CharField(max_length=255)),
                ("body", models.TextField()),
                ("timestamp", models.DateTimeField(auto_now_add=True)),
                ("replied", models.BooleanField(default=False)),
                ("reply_body", models.TextField(blank=True, null=True)),
                ("lead_status", models.CharField(blank=True, max_length=10, null=True)),
                ("external_id", models.CharField(blank=True, max_length=255, null=True, unique=True)),
                ("conversation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="wa_messages", to="app.conversation")),
            ],
        ),
    ]
