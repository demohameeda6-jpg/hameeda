from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0014_property_owner_property_uuid'),
    ]

    operations = [
        migrations.AddField(
            model_name='emailchannel',
            name='access_token',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='emailchannel',
            name='provider',
            field=models.CharField(default='smtp', max_length=20),
        ),
        migrations.AddField(
            model_name='emailchannel',
            name='refresh_token',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='emailchannel',
            name='token_expiry',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
