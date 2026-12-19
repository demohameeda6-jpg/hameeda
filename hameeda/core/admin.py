from django.contrib import admin

from .models import ApiKey, AuditLog, FeatureFlag, Membership, Organization


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    raw_id_fields = ("user", "invited_by")


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "owner", "country", "is_active", "created_at")
    list_filter = ("is_active", "country")
    search_fields = ("name", "slug", "owner__username", "owner__email")
    raw_id_fields = ("owner",)
    inlines = [MembershipInline]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "org", "actor", "action", "target_type", "target_id", "ip")
    list_filter = ("action",)
    search_fields = ("action", "target_id", "request_id")
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "org", "prefix", "last_used_at", "expires_at", "revoked_at")
    readonly_fields = ("prefix", "secret_hash", "last_used_at", "last_used_ip")


@admin.register(FeatureFlag)
class FeatureFlagAdmin(admin.ModelAdmin):
    list_display = ("key", "enabled", "rollout_percent", "updated_at")
    filter_horizontal = ("allow_orgs",)
