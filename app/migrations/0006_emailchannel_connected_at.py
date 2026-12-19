import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0005_emailotp'),
    ]

    operations = [
        migrations.AddField(
            model_name='emailchannel',
            name='connected_at',
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
