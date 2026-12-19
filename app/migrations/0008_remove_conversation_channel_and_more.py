import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0007_emailmessage_lead_status'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveField(
            model_name='conversation',
            name='channel',
        ),
        migrations.RemoveField(
            model_name='conversation',
            name='thread_id',
        ),
        migrations.AddField(
            model_name='conversation',
            name='email_channel',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='app.emailchannel'),
        ),
        migrations.AddField(
            model_name='conversation',
            name='external_thread_id',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name='conversation',
            name='platform',
            field=models.CharField(choices=[('email', 'Email'), ('instagram', 'Instagram')], default='email', max_length=20),
            preserve_default=False,
        ),
        migrations.CreateModel(
            name='InstagramChannel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ig_user_id', models.CharField(max_length=50)),
                ('page_id', models.CharField(max_length=50)),
                ('access_token', models.TextField()),
                ('username', models.CharField(max_length=100)),
                ('active', models.BooleanField(default=True)),
                ('connected_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name='conversation',
            name='instagram_channel',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='app.instagramchannel'),
        ),
    ]
