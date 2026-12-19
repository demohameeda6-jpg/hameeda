from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("app", "0024_property_search_indexes")]

    operations = [
        migrations.AddField(
            model_name="agentsettings",
            name="region",
            field=models.CharField(
                choices=[("in", "India"), ("dxb", "Dubai")],
                default="in",
                max_length=8,
            ),
        ),
        migrations.AddField(
            model_name="agentsettings",
            name="language",
            field=models.CharField(
                choices=[("en", "English"), ("hi", "Hindi"), ("pa", "Punjabi"), ("ar", "Arabic")],
                default="en",
                max_length=8,
            ),
        ),
    ]
