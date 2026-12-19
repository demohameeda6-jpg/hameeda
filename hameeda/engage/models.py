from django.conf import settings
from django.db import models


class Cadence(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cadences")
    name = models.CharField(max_length=80)
    active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class CadenceStep(models.Model):
    GOALS = (("nudge", "Gentle nudge"), ("value", "Share something new"), ("last_chance", "Last check-in"))
    POLICIES = (("window_only", "Only inside the free 24h window"), ("template_ok", "Use an approved template when the window is closed"))

    cadence = models.ForeignKey(Cadence, on_delete=models.CASCADE, related_name="steps")
    order = models.PositiveSmallIntegerField()
    delay_hours = models.PositiveIntegerField()
    goal = models.CharField(max_length=12, choices=GOALS, default="nudge")
    policy = models.CharField(max_length=12, choices=POLICIES, default="template_ok")
    template_purpose = models.CharField(max_length=24, default="followup")
    instructions = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["order"]
        unique_together = ("cadence", "order")


class Enrollment(models.Model):
    ACTIVE, STOPPED, COMPLETED = "active", "stopped", "completed"
    STATUS = ((ACTIVE, ACTIVE), (STOPPED, STOPPED), (COMPLETED, COMPLETED))

    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="enrollments")
    cadence = models.ForeignKey(Cadence, on_delete=models.SET_NULL, null=True, blank=True)
    step_index = models.PositiveSmallIntegerField(default=0)
    next_at = models.DateTimeField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=STATUS, default=ACTIVE, db_index=True)
    stop_reason = models.CharField(max_length=60, blank=True, default="")
    anchor_at = models.DateTimeField()
    last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["status", "next_at"], name="enroll_due")]


class Touch(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, null=True, blank=True, related_name="touches")
    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="touches")
    kind = models.CharField(max_length=16, default="cadence")
    step_order = models.PositiveSmallIntegerField(default=0)
    mode = models.CharField(max_length=12, default="freeform")
    text = models.TextField(blank=True, default="")
    outbound = models.ForeignKey("hchannels.OutboundMessage", on_delete=models.SET_NULL, null=True, blank=True)
    skipped_reason = models.CharField(max_length=80, blank=True, default="")
    replied = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class ListingAlert(models.Model):
    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="listing_alerts")
    property = models.ForeignKey("app.Property", on_delete=models.CASCADE, related_name="alerts")
    score = models.FloatField(default=0.0)
    mode = models.CharField(max_length=12, default="freeform")
    outbound = models.ForeignKey("hchannels.OutboundMessage", on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=12, default="queued")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = ("conversation", "property")
