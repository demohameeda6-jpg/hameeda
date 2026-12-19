from django.contrib import admin

from .models import ConsentEvent, Contact, CustomerProfile, ModelInvocation, TurnTrace


@admin.register(ConsentEvent)
class ConsentEventAdmin(admin.ModelAdmin):
    list_display = ("conversation", "kind", "method", "confidence", "created_at")
    list_filter = ("kind", "method")
    raw_id_fields = ("conversation",)
    readonly_fields = ("conversation", "kind", "method", "confidence", "evidence", "actor_id", "created_at")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("conversation", "stage", "lead_label", "lead_score", "language", "opted_out", "updated_at")
    list_filter = ("stage", "lead_label", "opted_out")
    raw_id_fields = ("conversation", "contact")
    actions = ["opt_back_in"]

    @admin.action(description="Opt selected customers back in (logged)")
    def opt_back_in(self, request, queryset):
        from .consent import set_by_agent
        for p in queryset.filter(opted_out=True).select_related("conversation"):
            set_by_agent(p.conversation, True, request.user)


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ("display_name", "owner_id", "stage", "lead_score", "last_seen_at")
    list_filter = ("stage",)


@admin.register(ModelInvocation)
class ModelInvocationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "task", "model_name", "locality", "outcome", "prompt_tokens", "completion_tokens", "latency_ms")
    list_filter = ("task", "model_name", "outcome", "locality")


@admin.register(TurnTrace)
class TurnTraceAdmin(admin.ModelAdmin):
    list_display = ("created_at", "conversation_id", "channel", "outcome", "intent", "language", "total_ms")
    list_filter = ("channel", "outcome", "intent")
