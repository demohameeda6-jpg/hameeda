from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0038_encrypt_existing_tokens"),
    ]

    operations = [
        migrations.AlterField(
            model_name="emailotp",
            name="otp",
            field=models.CharField(max_length=64),
        ),
    ]
