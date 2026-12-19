import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("hcore", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="BillingEvent",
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
                ("provider", models.CharField(max_length=16)),
                ("event_id", models.CharField(max_length=80, unique=True)),
                ("kind", models.CharField(max_length=60)),
                ("payload", models.JSONField(default=dict)),
                ("processed", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="Plan",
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
                ("code", models.SlugField(max_length=40, unique=True)),
                ("name", models.CharField(max_length=80)),
                ("price_monthly_inr", models.PositiveIntegerField(default=0)),
                ("price_monthly_aed", models.PositiveIntegerField(default=0)),
                ("ai_replies_per_month", models.PositiveIntegerField(default=300)),
                ("cloud_tokens_per_month", models.PositiveIntegerField(default=0)),
                ("max_channels", models.PositiveSmallIntegerField(default=1)),
                ("max_properties", models.PositiveIntegerField(default=50)),
                ("max_seats", models.PositiveSmallIntegerField(default=1)),
                ("features", models.JSONField(blank=True, default=dict)),
                (
                    "razorpay_plan_id",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("is_public", models.BooleanField(default=True)),
                ("sort", models.PositiveSmallIntegerField(default=0)),
            ],
            options={
                "ordering": ["sort"],
            },
        ),
        migrations.CreateModel(
            name="Subscription",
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
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("trialing", "trialing"),
                            ("active", "active"),
                            ("past_due", "past_due"),
                            ("cancelled", "cancelled"),
                            ("halted", "halted"),
                        ],
                        default="trialing",
                        max_length=10,
                    ),
                ),
                (
                    "current_period_start",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
                ("current_period_end", models.DateTimeField(blank=True, null=True)),
                ("trial_ends_at", models.DateTimeField(blank=True, null=True)),
                ("provider", models.CharField(default="razorpay", max_length=16)),
                (
                    "provider_subscription_id",
                    models.CharField(
                        blank=True, db_index=True, default="", max_length=64
                    ),
                ),
                (
                    "provider_customer_id",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("cancel_at_period_end", models.BooleanField(default=False)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "org",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="subscription",
                        to="hcore.organization",
                    ),
                ),
                (
                    "plan",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT, to="hbilling.plan"
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="UsagePeriod",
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
                ("period", models.CharField(max_length=7)),
                ("ai_replies", models.PositiveIntegerField(default=0)),
                ("local_prompt_tokens", models.BigIntegerField(default=0)),
                ("local_completion_tokens", models.BigIntegerField(default=0)),
                ("cloud_prompt_tokens", models.BigIntegerField(default=0)),
                ("cloud_completion_tokens", models.BigIntegerField(default=0)),
                (
                    "cloud_cost_usd",
                    models.DecimalField(decimal_places=4, default=0, max_digits=12),
                ),
                ("messages_sent", models.PositiveIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "org",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="usage",
                        to="hcore.organization",
                    ),
                ),
            ],
            options={
                "unique_together": {("org", "period")},
            },
        ),
    ]
