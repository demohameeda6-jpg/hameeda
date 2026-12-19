from django.contrib import admin

from .models import (
    AgentSettings,
    Conversation,
    EmailChannel,
    EmailMessage,
    EmailOTP,
    FollowUp,
    InstagramChannel,
    InstagramMessage,
    Property,
    PropertyEnquiry,
    WhatsAppChannel,
    WhatsAppMessage,
)

admin.site.register(InstagramMessage)

@admin.register(EmailChannel)
class EmailChannelAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "email",
        "user",
        "active",
        "connected_at",
    )
    list_filter = ("active", "connected_at")
    search_fields = ("email", "user__username")
    readonly_fields = ("connected_at",)


@admin.register(InstagramChannel)
class InstagramChannelAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "username",
        "user",
        "active",
        "connected_at",
    )
    list_filter = ("active", "connected_at")
    search_fields = ("username", "ig_user_id", "page_id", "user__username")
    readonly_fields = ("connected_at",)


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "platform",
        "sender",
        "email_channel",
        "instagram_channel",
        "created_at",
    )
    list_filter = ("platform", "created_at")
    search_fields = ("sender", "external_thread_id")
    readonly_fields = ("created_at",)


@admin.register(EmailMessage)
class EmailMessageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "conversation",
        "sender",
        "short_body",
        "replied",
        "lead_status",
        "timestamp",
    )
    list_filter = ("replied", "lead_status", "timestamp")
    search_fields = ("sender", "subject", "body")
    readonly_fields = ("timestamp",)

    def short_body(self, obj):
        return obj.body[:50] + "..." if len(obj.body) > 50 else obj.body

    short_body.short_description = "Message Preview"


@admin.register(AgentSettings)
class AgentSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "agent_name",
        "tone",
    )
    search_fields = ("user__username", "agent_name")


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "otp",
        "created_at",
    )
    search_fields = ("email",)
    readonly_fields = ("created_at",)


@admin.register(FollowUp)
class FollowUpAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "conversation",
        "platform",
        "scheduled_for",
        "sent",
    )
    list_filter = ("platform", "sent", "scheduled_for")
    search_fields = ("conversation__sender", "message")
    readonly_fields = ("created_at",)  

from django.contrib import admin


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'owner',
        'city',
        'state',
        'price',
        'property_type',
        'listing_type',
        'status',
        'is_featured',
        'created_at',
    )

    search_fields = (
        'title',
        'city',
        'state',
        'owner__username',
        'pincode',
    )

    list_filter = (
        'property_type',
        'listing_type',
        'status',
        'is_featured',
        'city',
        'state',
    )

    readonly_fields = ('uuid', 'view_count', 'created_at', 'updated_at')

    fieldsets = (
        ('Basic Info', {
            'fields': ('title', 'description', 'owner', 'uuid')
        }),
        ('Price Info', {
            'fields': ('price', 'price_per_sqft', 'property_type', 'listing_type', 'status', 'is_featured')
        }),
        ('Size & Rooms', {
            'fields': ('area_sqft', 'bedrooms', 'bathrooms', 'parking_spaces')
        }),
        ('Location', {
            'fields': ('address', 'city', 'state', 'country', 'pincode')
        }),
        ('Media', {
            'fields': ('image_url', 'gallery_urls')
        }),
        ('Public page', {
            'fields': ('amenities', 'frontage_ft', 'floor', 'contact_phone', 'view_count')
        }),
        ('Meta', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    ordering = ('-created_at',)

    def image_url_link(self, obj):
        if obj.image_url:
            return f'<a href="{obj.image_url}" target="_blank">View Image</a>'
        return "-"
    image_url_link.allow_tags = True
    image_url_link.short_description = "Image"
    

admin.site.register(WhatsAppMessage)


@admin.register(WhatsAppChannel)
class WhatsAppChannelAdmin(admin.ModelAdmin):
    list_display = ("id", "display_phone_number", "verified_name", "user", "is_coexistence", "active", "token_expires_at", "connected_at")
    list_filter = ("active", "is_coexistence")
    search_fields = ("display_phone_number", "phone_number_id", "waba_id", "user__username")
    readonly_fields = ("connected_at",)


@admin.register(PropertyEnquiry)
class PropertyEnquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "whatsapp", "property", "created_at")
    search_fields = ("name", "whatsapp", "email", "property__title")
    list_filter = ("created_at",)
    readonly_fields = ("created_at",)

from .models import Handover, ReplyCorrection


@admin.register(Handover)
class HandoverAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "conversation", "reason", "paused_ai", "alert_channels", "resolved", "created_at")
    list_filter = ("reason", "resolved", "paused_ai")
    search_fields = ("summary", "trigger_text", "user__username")


@admin.register(ReplyCorrection)
class ReplyCorrectionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "conversation", "active", "sent_to_buyer", "created_at")
    list_filter = ("active",)
    search_fields = ("original_text", "corrected_text", "rule")
