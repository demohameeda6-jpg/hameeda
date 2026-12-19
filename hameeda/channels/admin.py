from django.contrib import admin

from .models import (
    DeliveryEvent,
    GmailWatch,
    InboundMedia,
    OutboundMessage,
    WebhookEvent,
    WhatsAppTemplate,
)


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("id", "channel", "status", "attempts", "payload_bytes", "received_at", "processed_at")
    list_filter = ("channel", "status")
    readonly_fields = ("channel", "dedupe_key", "payload_bytes", "status", "attempts", "error", "received_at", "processed_at")
    exclude = ("payload",)
    actions = ["replay"]

    @admin.action(description="Replay selected events")
    def replay(self, request, queryset):
        from .tasks import process_webhook_event
        for ev in queryset:
            WebhookEvent.objects.filter(pk=ev.pk).update(status=WebhookEvent.RECEIVED)
            process_webhook_event.delay(ev.pk)


@admin.register(OutboundMessage)
class OutboundMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "channel", "origin", "status", "attempts", "error_code", "created_at", "sent_at", "delivered_at", "read_at")
    list_filter = ("channel", "status", "origin")
    search_fields = ("external_id", "dedupe_key")
    raw_id_fields = ("conversation",)
    exclude = ("payload",)
    actions = ["retry_now", "cancel"]

    @admin.action(description="Retry now")
    def retry_now(self, request, queryset):
        from django.utils import timezone

        from .outbox import _queue
        for out in queryset.filter(status__in=("failed", "queued")):
            OutboundMessage.objects.filter(pk=out.pk).update(status="queued", next_attempt_at=timezone.now(), attempts=0)
            _queue(out.pk)

    @admin.action(description="Cancel")
    def cancel(self, request, queryset):
        queryset.filter(status="queued").update(status="cancelled")


admin.site.register(DeliveryEvent)
admin.site.register(WhatsAppTemplate)
admin.site.register(GmailWatch)
admin.site.register(InboundMedia)
