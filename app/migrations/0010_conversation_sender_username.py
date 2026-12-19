from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0009_instagrammessage'),
    ]

    operations = [
        migrations.AddField(
            model_name='conversation',
            name='sender_username',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
