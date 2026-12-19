from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0029_agentsettings_ai_options'),
    ]

    operations = [
        migrations.AlterField(
            model_name='property',
            name='price',
            field=models.DecimalField(decimal_places=2, max_digits=15),
        ),
    ]
