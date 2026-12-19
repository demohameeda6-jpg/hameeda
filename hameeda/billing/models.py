from django.db import models
from django.utils import timezone

from hameeda.core.models import Organization


class Plan(models.Model):
    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    price_monthly_inr = models.PositiveIntegerField(default=0)
    price_monthly_aed = models.PositiveIntegerField(default=0)
    ai_replies_per_month = models.PositiveIntegerField(default=300)
    cloud_tokens_per_month = models.PositiveIntegerField(default=0)
    max_channels = models.PositiveSmallIntegerField(default=1)
    max_properties = models.PositiveIntegerField(default=50)
    max_seats = models.PositiveSmallIntegerField(default=1)
    features = models.JSONField(default=dict, blank=True)
    razorpay_plan_id = models.CharField(max_length=64, blank=True, default="")
    is_public = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort"]

    def __str__(self):
        return self.name


class Subscription(models.Model):
    TRIAL, ACTIVE, PAST_DUE, CANCELLED, HALTED = "trialing", "active", "past_due", "cancelled", "halted"
    STATUS = tuple((s, s) for s in (TRIAL, ACTIVE, PAST_DUE, CANCELLED, HALTED))

    org = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=STATUS, default=TRIAL)
    current_period_start = models.DateTimeField(default=timezone.now)
    current_period_end = models.DateTimeField(null=True, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    provider = models.CharField(max_length=16, default="razorpay")
    provider_subscription_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    provider_customer_id = models.CharField(max_length=64, blank=True, default="")
    cancel_at_period_end = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_usable(self):
        if self.status in (self.ACTIVE, self.PAST_DUE):
            return True
        if self.status == self.TRIAL:
            return not self.trial_ends_at or self.trial_ends_at > timezone.now()
        return False


class UsagePeriod(models.Model):
    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="usage")
    period = models.CharField(max_length=7)
    ai_replies = models.PositiveIntegerField(default=0)
    local_prompt_tokens = models.BigIntegerField(default=0)
    local_completion_tokens = models.BigIntegerField(default=0)
    cloud_prompt_tokens = models.BigIntegerField(default=0)
    cloud_completion_tokens = models.BigIntegerField(default=0)
    cloud_cost_usd = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    messages_sent = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("org", "period")


class BillingEvent(models.Model):
    provider = models.CharField(max_length=16)
    event_id = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=60)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
