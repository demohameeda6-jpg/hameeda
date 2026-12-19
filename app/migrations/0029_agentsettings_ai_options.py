from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("app", "0028_merge_0025_userprofile_0027_alter_property_price")]

    operations = [
        migrations.AddField(model_name="agentsettings", name="personality", field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="agentsettings", name="response_length", field=models.CharField(default="concise", max_length=20)),
        migrations.AddField(model_name="agentsettings", name="auto_greeting", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="agentsettings", name="smart_followups", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="agentsettings", name="emoji_support", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="agentsettings", name="multilingual", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="agentsettings", name="custom_instructions", field=models.TextField(blank=True, default="")),
    ]
