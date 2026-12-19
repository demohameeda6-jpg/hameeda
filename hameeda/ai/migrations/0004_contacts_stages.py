import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hai", "0003_media_understanding"),
    ]

    operations = [
        migrations.CreateModel(
            name="Contact",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("owner_id", models.BigIntegerField(db_index=True)),
                (
                    "display_name",
                    models.CharField(blank=True, default="", max_length=150),
                ),
                ("merged_slots", models.JSONField(blank=True, default=dict)),
                ("stage", models.CharField(blank=True, default="new", max_length=20)),
                ("lead_score", models.FloatField(default=0.0)),
                ("first_seen_at", models.DateTimeField(auto_now_add=True)),
                ("last_seen_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddField(
            model_name="customerprofile",
            name="active_hours",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="customerprofile",
            name="next_actions",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="customerprofile",
            name="stage",
            field=models.CharField(
                choices=[
                    ("new", "New"),
                    ("discovery", "Discovering needs"),
                    ("shortlisting", "Shortlisting"),
                    ("visit_scheduled", "Visit scheduled"),
                    ("visited", "Visited"),
                    ("negotiating", "Negotiating"),
                    ("closing", "Ready to close"),
                    ("dormant", "Gone quiet"),
                    ("lost", "Lost / opted out"),
                ],
                default="new",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="customerprofile",
            name="stage_changed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="customerprofile",
            name="contact",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="profiles",
                to="hai.contact",
            ),
        ),
        migrations.CreateModel(
            name="ContactIdentity",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("owner_id", models.BigIntegerField()),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("phone", "Phone"),
                            ("email", "Email"),
                            ("instagram", "Instagram"),
                        ],
                        max_length=10,
                    ),
                ),
                ("value_hash", models.CharField(max_length=64)),
                ("hint", models.CharField(blank=True, default="", max_length=24)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="identities",
                        to="hai.contact",
                    ),
                ),
            ],
            options={
                "unique_together": {("owner_id", "kind", "value_hash")},
            },
        ),
    ]
