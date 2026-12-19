from django.contrib import admin

from .models import BillingEvent, Plan, Subscription, UsagePeriod


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "price_monthly_inr", "ai_replies_per_month", "max_channels", "max_properties", "is_public")


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("org", "plan", "status", "current_period_end", "provider_subscription_id")
    list_filter = ("status", "plan")
    raw_id_fields = ("org",)


@admin.register(UsagePeriod)
class UsagePeriodAdmin(admin.ModelAdmin):
    list_display = ("org", "period", "ai_replies", "cloud_cost_usd", "messages_sent")
    list_filter = ("period",)


@admin.register(BillingEvent)
class BillingEventAdmin(admin.ModelAdmin):
    list_display = ("provider", "event_id", "kind", "processed", "created_at")
    readonly_fields = ("provider", "event_id", "kind", "payload", "processed", "created_at")
