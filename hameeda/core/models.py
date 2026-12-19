import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Organization(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=80, unique=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_orgs")
    country = models.CharField(max_length=3, default="in")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    data_region = models.CharField(max_length=16, default="ap-south-1")
    is_active = models.BooleanField(default=True)
    suspended_reason = models.CharField(max_length=255, blank=True, default="")
    ai_settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["is_active"], name="org_active")]

    def __str__(self):
        return self.name

    @staticmethod
    def unique_slug(base: str) -> str:
        root = slugify(base)[:60] or "org"
        slug, i = root, 2
        while Organization.objects.filter(slug=slug).exists():
            slug = f"{root}-{i}"
            i += 1
        return slug


class Membership(models.Model):
    OWNER, ADMIN, AGENT, VIEWER = "owner", "admin", "agent", "viewer"
    ROLE_CHOICES = ((OWNER, "Owner"), (ADMIN, "Admin"), (AGENT, "Agent"), (VIEWER, "Viewer"))

    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=AGENT)
    is_active = models.BooleanField(default=True)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("org", "user")
        indexes = [models.Index(fields=["user", "is_active"], name="membership_user_active")]

    def __str__(self):
        return f"{self.user_id}@{self.org_id}:{self.role}"


class AuditLog(models.Model):
    org = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    actor_kind = models.CharField(max_length=12, default="user")
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=60, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default="")
    request_id = models.CharField(max_length=64, blank=True, default="")
    meta = models.JSONField(default=dict, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True, default="")
    hash = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["org", "created_at"], name="audit_org_time")]

    def __str__(self):
        return f"{self.action} by {self.actor_id} at {self.created_at:%Y-%m-%d %H:%M}"


class ApiKey(models.Model):
    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="api_keys")
    name = models.CharField(max_length=80)
    prefix = models.CharField(max_length=16, unique=True)
    secret_hash = models.CharField(max_length=200)
    scopes = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_used_ip = models.GenericIPAddressField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.prefix}…)"

    @property
    def is_valid(self):
        if self.revoked_at:
            return False
        return not (self.expires_at and self.expires_at <= timezone.now())

    def has_scope(self, scope: str) -> bool:
        scopes = set(self.scopes or [])
        if "*" in scopes or scope in scopes:
            return True
        family = scope.split(":", 1)[0]
        return f"{family}:*" in scopes


class IdempotencyRecord(models.Model):
    key = models.CharField(max_length=200, unique=True)
    scope = models.CharField(max_length=60, db_index=True)
    status = models.CharField(max_length=12, default="started")
    response = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)


class FeatureFlag(models.Model):
    key = models.CharField(max_length=80, unique=True)
    enabled = models.BooleanField(default=False)
    rollout_percent = models.PositiveSmallIntegerField(default=0)
    allow_orgs = models.ManyToManyField(Organization, blank=True, related_name="+")
    description = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.key
