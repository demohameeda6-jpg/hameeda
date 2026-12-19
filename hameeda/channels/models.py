import uuid

from django.db import models
from django.utils import timezone

from hameeda.core.fields import EncryptedJSONField

CHANNELS = (("whatsapp", "WhatsApp"), ("instagram", "Instagram"), ("email", "Email"))


class WebhookEvent(models.Model):
    RECEIVED, PROCESSING, DONE, FAILED, IGNORED = "received", "processing", "done", "failed", "ignored"
    STATUS = ((RECEIVED, RECEIVED), (PROCESSING, PROCESSING), (DONE, DONE), (FAILED, FAILED), (IGNORED, IGNORED))

    channel = models.CharField(max_length=16, choices=CHANNELS)
    dedupe_key = models.CharField(max_length=128, unique=True)
    payload = EncryptedJSONField()
    payload_bytes = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=STATUS, default=RECEIVED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    received_at = models.DateTimeField(default=timezone.now, db_index=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "received_at"], name="whe_status_time")]


class OutboundMessage(models.Model):
    QUEUED, SENDING, SENT, DELIVERED, READ, FAILED, CANCELLED, EXPIRED = (
        "queued", "sending", "sent", "delivered", "read", "failed", "cancelled", "expired")
    STATUS = tuple((s, s) for s in (QUEUED, SENDING, SENT, DELIVERED, READ, FAILED, CANCELLED, EXPIRED))
    KINDS = (("text", "text"), ("template", "template"), ("interactive", "interactive"), ("media", "media"), ("email", "email"))
    ORIGINS = (("ai", "AI reply"), ("followup", "Follow-up"), ("manual", "Manual"), ("alert", "Agent alert"), ("system", "System"))

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    channel = models.CharField(max_length=16, choices=CHANNELS, db_index=True)
    account_ref = models.CharField(max_length=64)
    conversation = models.ForeignKey("app.Conversation", on_delete=models.SET_NULL, null=True, blank=True, related_name="outbound")
    recipient = models.CharField(max_length=255)
    kind = models.CharField(max_length=12, choices=KINDS, default="text")
    origin = models.CharField(max_length=10, choices=ORIGINS, default="ai")
    payload = EncryptedJSONField()
    status = models.CharField(max_length=10, choices=STATUS, default=QUEUED, db_index=True)
    priority = models.PositiveSmallIntegerField(default=5)
    dedupe_key = models.CharField(max_length=160, unique=True)
    external_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    legacy_model = models.CharField(max_length=40, blank=True, default="")
    legacy_id = models.BigIntegerField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=6)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.TextField(blank=True, default="")
    error_code = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="out_due"),
            models.Index(fields=["channel", "account_ref", "status"], name="out_account_status"),
        ]

    def __str__(self):
        return f"{self.channel}:{self.recipient} [{self.status}]"

    @property
    def is_terminal(self):
        return self.status in (self.SENT, self.DELIVERED, self.READ, self.FAILED, self.CANCELLED, self.EXPIRED)


class DeliveryEvent(models.Model):
    outbound = models.ForeignKey(OutboundMessage, on_delete=models.CASCADE, null=True, blank=True, related_name="events")
    channel = models.CharField(max_length=16, choices=CHANNELS)
    external_id = models.CharField(max_length=255, db_index=True)
    status = models.CharField(max_length=16)
    error_code = models.CharField(max_length=40, blank=True, default="")
    error_title = models.CharField(max_length=255, blank=True, default="")
    occurred_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("channel", "external_id", "status")


class WhatsAppTemplate(models.Model):
    channel = models.ForeignKey("app.WhatsAppChannel", on_delete=models.CASCADE, related_name="templates")
    name = models.CharField(max_length=512)
    language = models.CharField(max_length=16)
    category = models.CharField(max_length=32, blank=True, default="")
    status = models.CharField(max_length=24, default="APPROVED")
    components = models.JSONField(default=list, blank=True)
    purpose = models.CharField(max_length=24, blank=True, default="")
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("channel", "name", "language")


class GmailWatch(models.Model):
    email_channel = models.OneToOneField("app.EmailChannel", on_delete=models.CASCADE, related_name="gmail_watch")
    history_id = models.CharField(max_length=40, blank=True, default="")
    expiration = models.DateTimeField(null=True, blank=True)
    topic = models.CharField(max_length=255, blank=True, default="")
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=255, blank=True, default="")

    @property
    def active(self):
        return bool(self.expiration and self.expiration > timezone.now())


class InboundMedia(models.Model):
    KINDS = (("audio", "Voice note / audio"), ("image", "Photo"), ("video", "Video"), ("document", "Document"), ("other", "Other"))

    channel = models.CharField(max_length=16, choices=CHANNELS)
    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="media")
    message_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    external_id = models.CharField(max_length=255, unique=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="other")
    mime_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    file = models.FileField(upload_to="inbound/%Y/%m/", blank=True)
    caption = models.TextField(blank=True, default="")
    transcript = models.TextField(blank=True, default="")
    transcript_language = models.CharField(max_length=12, blank=True, default="")
    transcript_confidence = models.FloatField(default=0.0)
    duration_s = models.FloatField(default=0.0)
    description = models.TextField(blank=True, default="")
    visible_text = models.TextField(blank=True, default="")
    matched_property_ids = models.JSONField(default=list, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def kind_from_mime(self):
        m = (self.mime_type or "").split("/")[0]
        return {"audio": "audio", "image": "image", "video": "video"}.get(m, "document" if self.mime_type == "application/pdf" else "other")


class InboundLocation(models.Model):
    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="shared_locations")
    message_id = models.BigIntegerField(null=True, blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    name = models.CharField(max_length=200, blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class CommentRule(models.Model):
    MATCH = (("keywords", "Any of the keywords"), ("intent", "AI decides it is a property enquiry"), ("all", "Every comment"))
    instagram_channel = models.ForeignKey("app.InstagramChannel", on_delete=models.CASCADE, related_name="comment_rules")
    name = models.CharField(max_length=80)
    media_id = models.CharField(max_length=64, blank=True, default="")
    match = models.CharField(max_length=10, choices=MATCH, default="intent")
    keywords = models.JSONField(default=list, blank=True)
    dm_template = models.TextField(blank=True, default="")
    public_replies = models.JSONField(default=list, blank=True)
    use_ai_dm = models.BooleanField(default=True)
    active = models.BooleanField(default=True)
    priority = models.PositiveSmallIntegerField(default=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["priority", "id"]


class CommentEvent(models.Model):
    instagram_channel = models.ForeignKey("app.InstagramChannel", on_delete=models.CASCADE, related_name="comment_events")
    comment_id = models.CharField(max_length=64, unique=True)
    media_id = models.CharField(max_length=64, blank=True, default="")
    commenter_id = models.CharField(max_length=64)
    commenter_username = models.CharField(max_length=100, blank=True, default="")
    text = models.TextField(blank=True, default="")
    rule = models.ForeignKey(CommentRule, on_delete=models.SET_NULL, null=True, blank=True)
    decision = models.CharField(max_length=20, default="pending")
    intent = models.CharField(max_length=32, blank=True, default="")
    dm_text = models.TextField(blank=True, default="")
    dm_message_id = models.CharField(max_length=255, blank=True, default="")
    public_reply_id = models.CharField(max_length=64, blank=True, default="")
    error = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
