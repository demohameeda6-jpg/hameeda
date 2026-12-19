import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0002_alter_emailchannel_email_and_more'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='emailmessage',
            name='channel',
        ),
        migrations.AlterField(
            model_name='emailchannel',
            name='email',
            field=models.CharField(max_length=255),
        ),
        migrations.AlterField(
            model_name='emailmessage',
            name='sender',
            field=models.CharField(max_length=255),
        ),
        migrations.CreateModel(
            name='Conversation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sender', models.CharField(max_length=255)),
                ('thread_id', models.CharField(blank=True, max_length=500, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('channel', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='app.emailchannel')),
            ],
        ),
        migrations.AddField(
            model_name='emailmessage',
            name='conversation',
            field=models.ForeignKey(default='', on_delete=django.db.models.deletion.CASCADE, related_name='messages', to='app.conversation'),
            preserve_default=False,
        ),
    ]
