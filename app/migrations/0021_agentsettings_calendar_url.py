from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0020_alter_availabilityslot_unique_together_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='agentsettings',
            name='calendar_url',
            field=models.URLField(blank=True, null=True),
        ),
    ]
