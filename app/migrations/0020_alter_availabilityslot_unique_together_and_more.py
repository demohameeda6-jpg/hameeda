from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0019_availabilityslot_appointment'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='availabilityslot',
            unique_together=None,
        ),
        migrations.RemoveField(
            model_name='availabilityslot',
            name='agent',
        ),
        migrations.DeleteModel(
            name='Appointment',
        ),
        migrations.DeleteModel(
            name='AvailabilitySlot',
        ),
    ]
