from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0017_remove_emailchannel_external_id_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='emailmessage',
            name='message_id',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='emailmessage',
            name='thread_id',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
