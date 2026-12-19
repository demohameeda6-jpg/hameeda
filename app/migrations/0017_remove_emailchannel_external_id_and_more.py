from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0016_emailchannel_external_id'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='emailchannel',
            name='external_id',
        ),
        migrations.AddField(
            model_name='emailmessage',
            name='external_id',
            field=models.CharField(blank=True, max_length=255, null=True, unique=True),
        ),
    ]
