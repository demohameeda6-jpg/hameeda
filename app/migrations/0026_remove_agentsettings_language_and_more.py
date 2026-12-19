from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0025_agentsettings_region_language'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='agentsettings',
            name='language',
        ),
        migrations.RemoveField(
            model_name='agentsettings',
            name='region',
        ),
    ]
