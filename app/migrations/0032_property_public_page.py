from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0031_whatsapp"),
    ]

    operations = [
        migrations.AddField(
            model_name="property",
            name="gallery_urls",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="property",
            name="amenities",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="property",
            name="frontage_ft",
            field=models.DecimalField(blank=True, decimal_places=1, max_digits=7, null=True),
        ),
        migrations.AddField(
            model_name="property",
            name="floor",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="property",
            name="contact_phone",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="property",
            name="view_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.CreateModel(
            name="PropertyEnquiry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("whatsapp", models.CharField(max_length=30)),
                ("email", models.EmailField(blank=True, default="", max_length=254)),
                ("message", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="enquiries", to="app.property")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]