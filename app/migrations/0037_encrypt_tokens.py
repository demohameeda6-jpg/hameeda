import hameeda.core.fields
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0036_trust_accuracy"),
    ]

    operations = [
        migrations.AlterField(
            model_name="calendarconnection",
            name="access_token",
            field=hameeda.core.fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="calendarconnection",
            name="refresh_token",
            field=hameeda.core.fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="emailchannel",
            name="access_token",
            field=hameeda.core.fields.EncryptedTextField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="emailchannel",
            name="app_password",
            field=hameeda.core.fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="emailchannel",
            name="refresh_token",
            field=hameeda.core.fields.EncryptedTextField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="instagramchannel",
            name="access_token",
            field=hameeda.core.fields.EncryptedTextField(),
        ),
        migrations.AlterField(
            model_name="whatsappchannel",
            name="access_token",
            field=hameeda.core.fields.EncryptedTextField(),
        ),
    ]
