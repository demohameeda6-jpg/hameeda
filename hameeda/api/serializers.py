from rest_framework import serializers

from app.models import Booking, Conversation, Handover, Property


class PropertySerializer(serializers.ModelSerializer):
    link = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = ("id", "uuid", "title", "description", "price", "price_per_sqft", "property_type", "listing_type", "status",
                  "area_sqft", "bedrooms", "bathrooms", "parking_spaces", "address", "city", "state", "country", "pincode",
                  "image_url", "gallery_urls", "amenities", "floor", "is_featured", "created_at", "updated_at", "link")
        read_only_fields = ("id", "uuid", "created_at", "updated_at", "link")

    def get_link(self, obj):
        from hameeda.ai.rag.documents import public_link
        return public_link(obj)

    def validate_price(self, v):
        if v is None or v <= 0:
            raise serializers.ValidationError("price must be positive")
        return v

    def validate_image_url(self, v):
        if v:
            from hameeda.core.validators import validate_public_url
            try:
                validate_public_url(v)
            except Exception as exc:
                raise serializers.ValidationError(str(exc))
        return v


class ConversationSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    lead = serializers.SerializerMethodField()
    last_message_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Conversation
        fields = ("id", "platform", "sender", "display_name", "ai_paused", "ai_paused_at", "created_at", "lead", "last_message_at")

    def get_lead(self, obj):
        p = getattr(obj, "ai_profile", None)
        if p is None:
            return None
        return {"label": p.lead_label, "score": p.lead_score, "language": p.language, "slots": p.slots,
                "opted_out": p.opted_out, "why": p.lead_explanation}


class MessageSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    role = serializers.CharField()
    text = serializers.CharField()
    timestamp = serializers.DateTimeField()


class SendSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=4000)
    pause_ai = serializers.BooleanField(default=True)


class HandoverSerializer(serializers.ModelSerializer):
    class Meta:
        model = Handover
        fields = ("id", "conversation", "reason", "summary", "paused_ai", "resolved", "resolved_at", "created_at")


class BookingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Booking
        fields = ("id", "conversation", "platform", "customer_name", "customer_phone", "customer_email", "listing",
                  "property_title", "start_at", "duration_minutes", "notes", "status", "source", "google_event_link", "created_at")
        read_only_fields = ("id", "google_event_link", "created_at", "source")


class TestChatSerializer(serializers.Serializer):
    history = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=60)
    platform = serializers.ChoiceField(choices=("whatsapp", "instagram", "email"), default="whatsapp")

    def validate_history(self, value):
        for m in value:
            if m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
                raise serializers.ValidationError("each item needs role user|assistant and content")
            if len(m["content"]) > 4000:
                raise serializers.ValidationError("message too long")
        if value[-1]["role"] != "user":
            raise serializers.ValidationError("last message must be from the user")
        return value
