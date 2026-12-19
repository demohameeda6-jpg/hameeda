from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0015_emailchannel_access_token_emailchannel_provider_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='emailchannel',
            name='external_id',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
