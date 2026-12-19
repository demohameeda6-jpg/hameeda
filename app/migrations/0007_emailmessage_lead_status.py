from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0006_emailchannel_connected_at'),
    ]

    operations = [
        migrations.AddField(
            model_name='emailmessage',
            name='lead_status',
            field=models.CharField(blank=True, max_length=10, null=True),
        ),
    ]
