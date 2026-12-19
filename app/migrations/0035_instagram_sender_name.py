from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0034_bookings_media"),
    ]

    operations = [
        migrations.AddField(
            model_name="conversation",
            name="sender_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
