import logging

from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from hameeda.core.fields import EncryptedTextField


class EmailChannel(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    email = models.CharField(max_length=255)

    imap_host = models.CharField(max_length=255, default="imap.gmail.com")
    imap_port = models.IntegerField(default=993)
    smtp_host = models.CharField(max_length=255, default="smtp.gmail.com")
    smtp_port = models.IntegerField(default=465)

    app_password = EncryptedTextField(blank=True, default="")
    active = models.BooleanField(default=True)

    connected_at = models.DateTimeField(default=timezone.now)

    provider = models.CharField(max_length=20, default="smtp")

    access_token = EncryptedTextField(null=True, blank=True)
    refresh_token = EncryptedTextField(null=True, blank=True)
    token_expiry = models.DateTimeField(null=True, blank=True)


    def __str__(self):
        return f"{self.email} ({self.user.username})"


class InstagramChannel(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    ig_user_id = models.CharField(max_length=50)
    page_id = models.CharField(max_length=50)

    access_token = EncryptedTextField()
    username = models.CharField(max_length=100)

    active = models.BooleanField(default=True)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Instagram @{self.username}"


class WhatsAppChannel(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    waba_id = models.CharField(max_length=50)
    phone_number_id = models.CharField(max_length=50, unique=True)
    display_phone_number = models.CharField(max_length=40, blank=True, default="")
    verified_name = models.CharField(max_length=255, blank=True, default="")
    business_id = models.CharField(max_length=50, blank=True, default="")

    access_token = EncryptedTextField()
    token_expires_at = models.DateTimeField(null=True, blank=True)

    is_coexistence = models.BooleanField(default=False)
    sync_note = models.CharField(max_length=255, blank=True, default="")

    active = models.BooleanField(default=True)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"WhatsApp {self.display_phone_number or self.phone_number_id}"


class Conversation(models.Model):
    PLATFORM_CHOICES = (
        ("email", "Email"),
        ("instagram", "Instagram"),
        ("whatsapp", "WhatsApp"),
    )

    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)

    email_channel = models.ForeignKey(
        EmailChannel, on_delete=models.CASCADE, null=True, blank=True
    )

    instagram_channel = models.ForeignKey(
        InstagramChannel, on_delete=models.CASCADE, null=True, blank=True
    )

    whatsapp_channel = models.ForeignKey(
        WhatsAppChannel, on_delete=models.CASCADE, null=True, blank=True
    )

    sender = models.CharField(max_length=255)
    sender_username = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )
    sender_name = models.CharField(max_length=255, blank=True, default="")
    external_thread_id = models.CharField(max_length=255, null=True, blank=True)

    ai_paused = models.BooleanField(default=False)
    ai_paused_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_name(self):
        user = (self.sender_username or "").strip()
        if self.platform == "instagram":
            name = (self.sender_name or "").strip()
            if name and user and name.lower() != user.lower():
                return f"{name} ({user})"
            return name or user or f"Instagram User ({self.sender[-6:]})"
        return user or self.sender

    def message_qs(self):
        if self.platform == "email":
            return self.messages
        if self.platform == "whatsapp":
            return self.wa_messages
        return self.ig_messages

    def channel(self):
        if self.platform == "email":
            return self.email_channel
        if self.platform == "whatsapp":
            return self.whatsapp_channel
        return self.instagram_channel

class EmailMessage(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.CharField(max_length=255)
    subject = models.CharField(max_length=500, blank=True, null=True)
    body = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    replied = models.BooleanField(default=False)
    reply_body = models.TextField(blank=True, null=True)
    lead_status = models.CharField(max_length=10, blank=True, null=True)
    external_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    message_id = models.TextField(null=True, blank=True)
    thread_id = models.CharField(max_length=255, null=True, blank=True)
    def __str__(self):
        return f"{self.sender} - {self.subject}"


class AgentSettings(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    agent_name = models.CharField(max_length=100, default="Your Property Assistant")
    tone = models.CharField(max_length=50, default="friendly")
    signature = models.TextField(default="Warm regards,\nYour Property Assistant")
    calendar_url = models.URLField(blank=True, null=True) 
    personality = models.TextField(blank=True, default="")
    response_length = models.CharField(max_length=20, default="concise")
    auto_greeting = models.BooleanField(default=False)
    smart_followups = models.BooleanField(default=True)
    emoji_support = models.BooleanField(default=True)
    multilingual = models.BooleanField(default=True)
    custom_instructions = models.TextField(blank=True, default="")

    office_name = models.CharField(max_length=100, blank=True, default="")
    alert_email = models.CharField(max_length=254, blank=True, default="")
    alert_whatsapp = models.CharField(max_length=40, blank=True, default="")
    daily_summary = models.BooleanField(default=True)
    weekly_listing_check = models.BooleanField(default=True)
    last_daily_summary_on = models.DateField(null=True, blank=True)
    last_listing_check_on = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username}'s AI Settings"

class EmailOTP(models.Model):
    email = models.EmailField(unique=True)
    otp = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class InstagramMessage(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="ig_messages"
    )
    sender = models.CharField(max_length=255)
    body = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    replied = models.BooleanField(default=False)
    reply_body = models.TextField(blank=True, null=True)
    lead_status = models.CharField(max_length=10, blank=True, null=True)
    external_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    def __str__(self):
        return f"{self.sender} - {self.body[:50]}"


class WhatsAppMessage(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="wa_messages"
    )
    sender = models.CharField(max_length=255)
    body = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    replied = models.BooleanField(default=False)
    reply_body = models.TextField(blank=True, null=True)
    lead_status = models.CharField(max_length=10, blank=True, null=True)
    external_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    def __str__(self):
        return f"{self.sender} - {(self.body or self.reply_body or '')[:50]}"


class FollowUp(models.Model):
    PLATFORM_CHOICES = (
        ("email", "Email"),
        ("instagram", "Instagram"),
        ("whatsapp", "WhatsApp"),
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="followups"
    )

    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)
    scheduled_for = models.DateTimeField()
    message = models.TextField()

    sent = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Follow-up for {self.conversation.id} at {self.scheduled_for}"


import uuid

from django.contrib.auth.models import User
from django.db import models


class Property(models.Model):

    PROPERTY_TYPE_CHOICES = [
        ('apartment', 'Apartment'),
        ('house', 'House'),
        ('villa', 'Villa'),
        ('plot', 'Plot'),
        ('commercial', 'Commercial'),
    ]

    LISTING_TYPE_CHOICES = [
        ('sale', 'Sale'),
        ('rent', 'Rent'),
    ]

    STATUS_CHOICES = [
        ('available', 'Available'),
        ('sold', 'Sold'),
        ('rented', 'Rented'),
    ]

    owner = models.ForeignKey(User, on_delete=models.CASCADE, null=True, related_name="properties")

    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)

    title = models.CharField(max_length=255)
    description = models.TextField()

    price = models.DecimalField(max_digits=15, decimal_places=2)
    price_per_sqft = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    property_type = models.CharField(max_length=20, choices=PROPERTY_TYPE_CHOICES)
    listing_type = models.CharField(max_length=10, choices=LISTING_TYPE_CHOICES)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='available')

    area_sqft = models.PositiveIntegerField()
    bedrooms = models.PositiveIntegerField(null=True, blank=True)
    bathrooms = models.PositiveIntegerField(null=True, blank=True)
    parking_spaces = models.PositiveIntegerField(default=0)

    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    country = models.CharField(max_length=100, default='India')
    pincode = models.CharField(max_length=10)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    image_url = models.URLField(null=True, blank=True)  
    gallery_urls = models.TextField(blank=True, default="")

    amenities = models.TextField(blank=True, default="")
    frontage_ft = models.DecimalField(max_digits=7, decimal_places=1, null=True, blank=True)
    floor = models.CharField(max_length=20, blank=True, default="")
    contact_phone = models.CharField(max_length=40, blank=True, default="")
    view_count = models.PositiveIntegerField(default=0)

    is_featured = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["owner", "status", "city"], name="prop_owner_status_city"),
            models.Index(fields=["owner", "status", "price"], name="prop_owner_status_price"),
            models.Index(fields=["owner", "status", "property_type"], name="prop_owner_status_type"),
        ]

    def __str__(self):
        return f"{self.title} ({self.owner.username})"

    def photo_urls(self):
        urls = []
        extra = [u.strip() for u in (self.gallery_urls or "").splitlines()]
        for u in [self.image_url] + [i.image.url for i in self.images.all()] + extra:
            if u and u not in urls:
                urls.append(u)
        return urls

    def cover_url(self):
        if self.image_url:
            return self.image_url
        first = next(iter(self.images.all()), None)
        return first.image.url if first else ""
        
        


class PropertyEnquiry(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="enquiries")
    name = models.CharField(max_length=120)
    whatsapp = models.CharField(max_length=30)
    email = models.EmailField(blank=True, default="")
    message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} -> {self.property.title}"


from django.db import models

PROPERTY_TYPE_CHOICES = [
    ('flat', 'Flat'),
    ('kothi', 'Kothi'),
    ('plot', 'Plot'),
]

BHK_CHOICES = [
    ('1BHK', '1 BHK'),
    ('2BHK', '2 BHK'),
    ('3BHK', '3 BHK'),
    ('4BHK', '4 BHK'),
]

class PropertyListing(models.Model):
    owner = models.ForeignKey("auth.User", on_delete=models.CASCADE, null=True, blank=True, related_name="intake_listings", db_index=True)
    property_type = models.CharField(max_length=10, choices=PROPERTY_TYPE_CHOICES)
    size           = models.DecimalField('Size (sqyd)', max_digits=10, decimal_places=2, null=True, blank=True)
    dimension_l    = models.DecimalField('Dimension Length (ft)', max_digits=10, decimal_places=2, null=True, blank=True)
    dimension_w    = models.DecimalField('Dimension Width (ft)', max_digits=10, decimal_places=2, null=True, blank=True)
    location       = models.CharField('Location (Google Maps URL or description)', max_length=500, blank=True)
    address        = models.TextField('Address', blank=True)
    reference      = models.CharField('Reference', max_length=255, blank=True)
    expected_rate  = models.DecimalField('Expected Rate (₹)', max_digits=15, decimal_places=2, null=True, blank=True)
    listing_date   = models.DateField('Listing Date', null=True, blank=True)
    area_built_up  = models.DecimalField('Area Built Up (sqft)', max_digits=10, decimal_places=2, null=True, blank=True)

    super_area     = models.DecimalField('Super Area (sqft)', max_digits=10, decimal_places=2, null=True, blank=True)
    carpet_area    = models.DecimalField('Carpet Area (sqft)', max_digits=10, decimal_places=2, null=True, blank=True)
    bhk_type       = models.CharField('BHK Configuration', max_length=10, choices=BHK_CHOICES, blank=True)
    builder        = models.CharField('Builder Name', max_length=255, blank=True)
    rate_per_sqft  = models.DecimalField('Rate per Sq.ft (₹)', max_digits=10, decimal_places=2, null=True, blank=True)

    created_at     = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        label = self.get_property_type_display()
        loc = self.address or self.location or '—'
        return f"{label} | {loc[:50]}"

    class Meta:
        ordering = ['-created_at']


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    country = models.CharField(max_length=3, default="in")
    language = models.CharField(max_length=5, default="en")
    language_chosen = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.user.username}: {self.country}/{self.language}"

from django.urls import reverse
from django.utils.text import slugify


def profile_photo_path(instance, filename):
    from .uploads import safe_upload_name
    return f"profiles/{instance.user_id}/{safe_upload_name(filename)}"


def property_image_path(instance, filename):
    from .uploads import safe_upload_name
    return f"properties/{instance.property.owner_id or 0}/{safe_upload_name(filename)}"


class AgentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="agent_profile")
    slug = models.SlugField(max_length=80, unique=True)
    display_name = models.CharField(max_length=100, blank=True, default="")
    agency = models.CharField(max_length=120, blank=True, default="")
    photo_url = models.URLField(max_length=500, blank=True, default="")
    photo = models.FileField(upload_to=profile_photo_path, blank=True, default="")
    bio = models.TextField(blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="")
    areas = models.CharField(max_length=300, blank=True, default="")
    languages = models.CharField(max_length=200, blank=True, default="")
    experience_years = models.PositiveSmallIntegerField(null=True, blank=True)
    phone = models.CharField(max_length=40, blank=True, default="")
    is_public = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.display_name or self.user.username} ({self.slug})"

    @property
    def photo_src(self):
        if self.photo:
            return self.photo.url
        return self.photo_url or ""

    @property
    def state_slug(self):
        return slugify(self.state) or "india"

    @property
    def city_slug(self):
        return slugify(self.city) or "all"

    def get_absolute_url(self):
        return reverse("agent_profile", args=[self.state_slug, self.city_slug, self.slug])


class AgentReview(models.Model):
    agent = models.ForeignKey(AgentProfile, on_delete=models.CASCADE, related_name="reviews")
    name = models.CharField(max_length=120)
    rating = models.PositiveSmallIntegerField(default=5)
    text = models.TextField(blank=True, default="")
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} -> {self.agent.slug} ({self.rating}★)"


def _unique_agent_slug(base):
    base = slugify(base)[:60] or "agent"
    slug, i = base, 2
    while AgentProfile.objects.filter(slug=slug).exists():
        slug = f"{base}-{i}"
        i += 1
    return slug


def ensure_agent_profile(user):
    try:
        return user.agent_profile
    except AgentProfile.DoesNotExist:
        pass
    name = ((user.first_name or "").strip() or user.username or "Agent")
    props = Property.objects.filter(owner=user)
    last = props.order_by("-created_at").first()
    cities = []
    for c in props.values_list("city", flat=True):
        if c and c not in cities:
            cities.append(c)
    return AgentProfile.objects.create(
        user=user,
        slug=_unique_agent_slug(name),
        display_name=name,
        agency=(user.last_name or "").strip(),
        city=last.city if last else "",
        state=last.state if last else "",
        areas=", ".join(cities[:6]),
    )


from django.db.models.signals import post_save

_log = logging.getLogger(__name__)


@receiver(post_save, sender=Property)
def _profile_for_new_listing(sender, instance, created, **kwargs):
    if created and instance.owner_id:
        try:
            ensure_agent_profile(instance.owner)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass


class PropertyImage(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="images")
    image = models.FileField(upload_to=property_image_path)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.property_id}: {self.image.name}"


@receiver(post_delete, sender=PropertyImage)
def _remove_property_image_file(sender, instance, **kwargs):
    try:
        if instance.image:
            instance.image.delete(save=False)
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        pass


class Booking(models.Model):
    STATUS_CHOICES = (
        ("confirmed", "Confirmed"),
        ("cancelled", "Cancelled"),
        ("completed", "Completed"),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="bookings")
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="bookings")
    platform = models.CharField(max_length=20, blank=True, default="")

    customer_name = models.CharField(max_length=150, blank=True, default="")
    customer_phone = models.CharField(max_length=40, blank=True, default="")
    customer_email = models.CharField(max_length=254, blank=True, default="")

    listing = models.ForeignKey(Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="bookings")
    property_title = models.CharField(max_length=255, blank=True, default="")

    start_at = models.DateTimeField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    notes = models.TextField(blank=True, default="")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="confirmed")
    source = models.CharField(max_length=10, default="ai")

    google_event_id = models.CharField(max_length=255, blank=True, default="")
    google_event_link = models.URLField(max_length=500, blank=True, default="")
    calendar_error = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_at"]
        indexes = [models.Index(fields=["user", "status", "start_at"], name="booking_user_status_start")]

    def __str__(self):
        return f"{self.customer_name or 'Customer'} @ {self.start_at:%Y-%m-%d %H:%M}"

    @property
    def end_at(self):
        from datetime import timedelta
        return self.start_at + timedelta(minutes=self.duration_minutes or 30)


class CalendarConnection(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="calendar_connection")
    google_account = models.CharField(max_length=255, blank=True, default="")
    calendar_id = models.CharField(max_length=255, default="primary")
    access_token = EncryptedTextField(blank=True, default="")
    refresh_token = EncryptedTextField(blank=True, default="")
    token_expiry = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} -> {self.google_account or self.calendar_id}"


class Handover(models.Model):
    REASON_CHOICES = (
        ("human", "Asked for the agent"),
        ("negotiation", "Negotiation / discount"),
        ("cant_answer", "Hameeda could not answer"),
        ("upset", "Sounds upset or confused"),
        ("ready", "Ready to buy"),
        ("visit_booked", "Visit booked"),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="handovers")
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="handovers")
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    summary = models.TextField(blank=True, default="")
    trigger_text = models.TextField(blank=True, default="")
    paused_ai = models.BooleanField(default=False)
    alert_sent_at = models.DateTimeField(null=True, blank=True)
    alert_channels = models.CharField(max_length=60, blank=True, default="")
    alert_error = models.CharField(max_length=255, blank=True, default="")
    resolved = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "resolved", "created_at"], name="handover_user_open")]

    def __str__(self):
        return f"{self.get_reason_display()} - conversation {self.conversation_id}"


class ReplyCorrection(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reply_corrections")
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="corrections")
    original_text = models.TextField()
    corrected_text = models.TextField(blank=True, default="")
    rule = models.TextField(blank=True, default="")
    sent_to_buyer = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Correction {self.pk} ({self.user.username})"
