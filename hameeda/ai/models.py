import hashlib

from django.conf import settings
from django.db import models


class ModelInvocation(models.Model):
    org_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    user_id = models.BigIntegerField(null=True, blank=True)
    conversation_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    task = models.CharField(max_length=32, db_index=True)
    model_name = models.CharField(max_length=64)
    model_id = models.CharField(max_length=128)
    locality = models.CharField(max_length=8, default="local")
    outcome = models.CharField(max_length=16, default="ok")
    error = models.CharField(max_length=255, blank=True, default="")
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.FloatField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    fallback_depth = models.PositiveSmallIntegerField(default=0)
    request_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["org_id", "created_at"], name="inv_org_time"),
                   models.Index(fields=["task", "outcome", "created_at"], name="inv_task_outcome")]


class Contact(models.Model):
    owner_id = models.BigIntegerField(db_index=True)
    display_name = models.CharField(max_length=150, blank=True, default="")
    merged_slots = models.JSONField(default=dict, blank=True)
    stage = models.CharField(max_length=20, blank=True, default="new")
    lead_score = models.FloatField(default=0.0)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.display_name or f"contact {self.pk}"


class ContactIdentity(models.Model):
    KINDS = (("phone", "Phone"), ("email", "Email"), ("instagram", "Instagram"))
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="identities")
    owner_id = models.BigIntegerField()
    kind = models.CharField(max_length=10, choices=KINDS)
    value_hash = models.CharField(max_length=64)
    hint = models.CharField(max_length=24, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("owner_id", "kind", "value_hash")


class CustomerProfile(models.Model):
    STAGES = (("new", "New"), ("discovery", "Discovering needs"), ("shortlisting", "Shortlisting"), ("visit_scheduled", "Visit scheduled"),
              ("visited", "Visited"), ("negotiating", "Negotiating"), ("closing", "Ready to close"), ("dormant", "Gone quiet"),
              ("lost", "Lost / opted out"))
    conversation = models.OneToOneField("app.Conversation", on_delete=models.CASCADE, related_name="ai_profile")
    contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True, related_name="profiles")
    stage = models.CharField(max_length=20, choices=STAGES, default="new")
    stage_changed_at = models.DateTimeField(null=True, blank=True)
    next_actions = models.JSONField(default=list, blank=True)
    active_hours = models.JSONField(default=dict, blank=True)
    name = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    language = models.CharField(max_length=12, blank=True, default="")
    script = models.CharField(max_length=16, blank=True, default="")
    slots = models.JSONField(default=dict, blank=True)
    intents = models.JSONField(default=dict, blank=True)
    sentiment = models.FloatField(default=0.0)
    lead_score = models.FloatField(default=0.0)
    lead_label = models.CharField(max_length=8, blank=True, default="")
    lead_explanation = models.JSONField(default=list, blank=True)
    opted_out = models.BooleanField(default=False)
    opted_out_at = models.DateTimeField(null=True, blank=True)
    shared_property_ids = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"profile of conversation {self.conversation_id}"


class ConversationSummary(models.Model):
    conversation = models.OneToOneField("app.Conversation", on_delete=models.CASCADE, related_name="ai_summary")
    summary = models.TextField(blank=True, default="")
    covers_until_ts = models.DateTimeField(null=True, blank=True)
    covered_messages = models.PositiveIntegerField(default=0)
    model_name = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class PropertyEmbedding(models.Model):
    property = models.OneToOneField("app.Property", on_delete=models.CASCADE, related_name="embedding")
    owner_id = models.BigIntegerField(db_index=True)
    model = models.CharField(max_length=128)
    dim = models.PositiveSmallIntegerField()
    vector = models.BinaryField()
    content_hash = models.CharField(max_length=64)
    document = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["owner_id", "model"], name="pemb_owner_model")]

    @staticmethod
    def hash_of(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


class TrainingExample(models.Model):
    KIND_CHOICES = (("intent", "Intent"), ("lead", "Lead outcome"), ("reply", "Reply preference"))
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, db_index=True)
    org_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    text = models.TextField(blank=True, default="")
    label = models.CharField(max_length=40)
    features = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=20, default="agent")
    conversation_id = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ClassifierArtifact(models.Model):
    kind = models.CharField(max_length=20, db_index=True)
    version = models.PositiveIntegerField()
    org_id = models.BigIntegerField(null=True, blank=True)
    embed_model = models.CharField(max_length=128, blank=True, default="")
    blob = models.BinaryField()
    metrics = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("kind", "version", "org_id")


class TurnTrace(models.Model):
    conversation_id = models.BigIntegerField(db_index=True)
    org_id = models.BigIntegerField(null=True, blank=True)
    channel = models.CharField(max_length=16)
    inbound_ref = models.CharField(max_length=64, blank=True, default="")
    outcome = models.CharField(max_length=24)
    intent = models.CharField(max_length=32, blank=True, default="")
    language = models.CharField(max_length=12, blank=True, default="")
    retrieved_ids = models.JSONField(default=list, blank=True)
    tool_calls = models.JSONField(default=list, blank=True)
    guard_events = models.JSONField(default=list, blank=True)
    stages = models.JSONField(default=dict, blank=True)
    total_ms = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class EvalRun(models.Model):
    name = models.CharField(max_length=80)
    dataset = models.CharField(max_length=120)
    model_route = models.JSONField(default=list)
    results = models.JSONField(default=dict)
    passed = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PropertyPhotoEmbedding(models.Model):
    property = models.ForeignKey("app.Property", on_delete=models.CASCADE, related_name="photo_embeddings")
    owner_id = models.BigIntegerField(db_index=True)
    source = models.CharField(max_length=500)
    source_hash = models.CharField(max_length=64)
    model = models.CharField(max_length=128)
    dim = models.PositiveSmallIntegerField()
    vector = models.BinaryField()
    caption = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("property", "source_hash")
        indexes = [models.Index(fields=["owner_id", "model"], name="pphoto_owner_model")]


class ConsentEvent(models.Model):
    KINDS = (("opt_out", "Opted out"), ("opt_in", "Opted back in"))
    METHODS = (("rule", "Explicit phrase"), ("nli", "Language model"), ("intent", "Intent model"), ("agent", "Agent action"),
               ("api", "API"), ("system", "System"))
    conversation = models.ForeignKey("app.Conversation", on_delete=models.CASCADE, related_name="consent_events")
    kind = models.CharField(max_length=8, choices=KINDS)
    method = models.CharField(max_length=8, choices=METHODS)
    confidence = models.FloatField(default=1.0)
    evidence = models.TextField(blank=True, default="")
    actor_id = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
