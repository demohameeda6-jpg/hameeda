import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0011_followup'),
    ]

    operations = [
        migrations.RenameField(
            model_name='followup',
            old_name='ai_message',
            new_name='message',
        ),
        migrations.RemoveField(
            model_name='followup',
            name='ai_reason',
        ),
        migrations.AlterField(
            model_name='followup',
            name='conversation',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='followups', to='app.conversation'),
        ),
    ]
