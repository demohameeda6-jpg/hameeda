from django.contrib import admin

from .models import Cadence, CadenceStep, Enrollment, ListingAlert, Touch


class StepInline(admin.TabularInline):
    model = CadenceStep
    extra = 0


@admin.register(Cadence)
class CadenceAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "active", "is_default", "created_at")
    inlines = [StepInline]
    raw_id_fields = ("owner",)


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("conversation", "cadence", "step_index", "status", "stop_reason", "next_at", "last_sent_at")
    list_filter = ("status", "stop_reason")
    raw_id_fields = ("conversation",)


@admin.register(Touch)
class TouchAdmin(admin.ModelAdmin):
    list_display = ("conversation", "kind", "step_order", "mode", "skipped_reason", "replied", "created_at")
    list_filter = ("mode", "replied")
    raw_id_fields = ("conversation", "enrollment", "outbound")


@admin.register(ListingAlert)
class ListingAlertAdmin(admin.ModelAdmin):
    list_display = ("conversation", "property", "score", "mode", "status", "created_at")
    raw_id_fields = ("conversation", "property", "outbound")
