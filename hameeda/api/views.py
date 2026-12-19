from django.db.models import Max, Q
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import (
    action,
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.response import Response

from app import handover as ho
from app.models import Booking, Conversation, Handover, Property
from hameeda.core.audit import record

from .auth import (
    ApiKeyAuthentication,
    OrgRateThrottle,
    ScopedPermission,
    SessionOrgAuthentication,
    owner_user,
)
from .serializers import (
    BookingSerializer,
    ConversationSerializer,
    HandoverSerializer,
    PropertySerializer,
    SendSerializer,
    TestChatSerializer,
)

AUTH = [ApiKeyAuthentication, SessionOrgAuthentication]
PERMS = [ScopedPermission]
THROTTLE = [OrgRateThrottle]


class Base:
    authentication_classes = AUTH
    permission_classes = PERMS
    throttle_classes = THROTTLE

    def owner(self):
        return owner_user(self.request)


def conversations_of(user):
    return Conversation.objects.filter(Q(email_channel__user=user) | Q(instagram_channel__user=user) | Q(whatsapp_channel__user=user))


class PropertyViewSet(Base, viewsets.ModelViewSet):
    serializer_class = PropertySerializer
    required_scopes = {"GET": "properties:read", "POST": "properties:write", "PUT": "properties:write",
                       "PATCH": "properties:write", "DELETE": "properties:write"}
    required_permissions = {"GET": "property.view", "POST": "property.edit", "PUT": "property.edit",
                            "PATCH": "property.edit", "DELETE": "property.delete"}

    def get_queryset(self):
        qs = Property.objects.filter(owner=self.owner()).order_by("-updated_at")
        p = self.request.query_params
        for f in ("city", "property_type", "listing_type", "status"):
            if p.get(f):
                qs = qs.filter(**{f"{f}__iexact": p[f]})
        if p.get("q"):
            qs = qs.filter(Q(title__icontains=p["q"]) | Q(address__icontains=p["q"]))
        return qs

    def perform_create(self, serializer):
        from hameeda.billing.quotas import check_limit
        from hameeda.core.tenancy import org_for_user
        owner = self.owner()
        check_limit(org_for_user(owner), "properties", Property.objects.filter(owner=owner).count())
        obj = serializer.save(owner=owner)
        record("property.create", org=getattr(self.request, "org", None), actor=owner, target=obj, request=self.request)

    def perform_destroy(self, instance):
        record("property.delete", org=getattr(self.request, "org", None), actor=self.owner(), target=instance, request=self.request)
        instance.delete()


class ConversationViewSet(Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ConversationSerializer
    required_scopes = {"GET": "conversations:read", "POST": "conversations:write"}
    required_permissions = {"GET": "conversation.view", "POST": "conversation.reply"}

    def get_queryset(self):
        qs = conversations_of(self.owner()).select_related("ai_profile")
        p = self.request.query_params
        if p.get("platform"):
            qs = qs.filter(platform=p["platform"])
        if p.get("lead"):
            qs = qs.filter(ai_profile__lead_label__iexact=p["lead"])
        if p.get("paused") in ("1", "true"):
            qs = qs.filter(ai_paused=True)
        return qs.annotate(last_message_at=Coalesce(Max("wa_messages__timestamp"), Max("ig_messages__timestamp"),
                                                    Max("messages__timestamp"))).order_by("-id")

    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        conv = get_object_or_404(self.get_queryset(), pk=pk)
        rows = conv.message_qs().order_by("-timestamp", "-id")[:200]
        out = []
        for m in reversed(list(rows)):
            if m.body:
                out.append({"id": m.id, "role": "assistant" if m.sender in ("agent", "owner") else "user", "text": m.body,
                            "timestamp": m.timestamp, "by": "ai" if m.sender == "agent" else ("owner" if m.sender == "owner" else "customer")})
            if m.reply_body and m.sender == "owner":
                out.append({"id": m.id, "role": "assistant", "text": m.reply_body, "timestamp": m.timestamp, "by": "owner"})
        return Response(out)

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        from django.utils import timezone

        from hameeda.channels import outbox
        conv = get_object_or_404(self.get_queryset(), pk=pk)
        s = SendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data["pause_ai"]:
            ho.pause(conv)
        payload = {}
        if conv.platform == "email":
            last = conv.messages.exclude(sender="agent").order_by("-timestamp").first()
            subj = (getattr(last, "subject", "") or "your enquiry")
            payload = {"subject": subj if subj.lower().startswith("re:") else f"Re: {subj}",
                       "in_reply_to": getattr(last, "message_id", "") or "", "thread_id": getattr(last, "thread_id", "") or ""}
        if conv.platform == "instagram":
            payload["human_agent"] = True
        out = outbox.enqueue(conv, s.validated_data["text"], origin="manual", payload=payload,
                             dedupe_key=f"manual:{conv.pk}:{request.headers.get('Idempotency-Key') or timezone.now().timestamp()}",
                             priority=9)
        record("conversation.manual_reply", org=getattr(request, "org", None), actor=owner_user(request), target=conv, request=request)
        return Response({"outbound_id": out.pk, "status": out.status}, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get", "post"])
    def consent(self, request, pk=None):
        from hameeda.ai.consent import set_by_agent
        from hameeda.ai.models import ConsentEvent, CustomerProfile
        conv = get_object_or_404(self.get_queryset(), pk=pk)
        if request.method == "POST":
            if not isinstance(request.data.get("opted_in"), bool):
                return Response({"error": "opted_in (true/false) is required"}, status=400)
            set_by_agent(conv, request.data["opted_in"], owner_user(request))
        prof = CustomerProfile.objects.filter(conversation=conv).first()
        events = list(ConsentEvent.objects.filter(conversation=conv).order_by("-created_at")
                      .values("kind", "method", "confidence", "evidence", "created_at")[:20])
        return Response({"opted_out": bool(prof and prof.opted_out), "history": events})

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        conv = get_object_or_404(self.get_queryset(), pk=pk)
        ho.pause(conv)
        return Response({"ai_paused": True})

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        conv = get_object_or_404(self.get_queryset(), pk=pk)
        ho.resume(conv)
        return Response({"ai_paused": False})


class HandoverViewSet(Base, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = HandoverSerializer
    required_scope = "conversations:read"
    required_permissions = {"GET": "conversation.view", "POST": "conversation.handover"}

    def get_queryset(self):
        qs = Handover.objects.filter(user=self.owner()).order_by("-created_at")
        if self.request.query_params.get("open") in ("1", "true"):
            qs = qs.filter(resolved=False)
        return qs

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        h = get_object_or_404(self.get_queryset(), pk=pk)
        ho.resume(h.conversation)
        return Response({"resolved": True})


class BookingViewSet(Base, viewsets.ReadOnlyModelViewSet):
    serializer_class = BookingSerializer
    required_scope = "bookings:read"
    required_permission = "conversation.view"

    def get_queryset(self):
        qs = Booking.objects.filter(user=self.owner()).order_by("start_at")
        if self.request.query_params.get("upcoming") in ("1", "true"):
            from django.utils import timezone
            qs = qs.filter(start_at__gte=timezone.now(), status="confirmed")
        return qs


@api_view(["GET"])
@authentication_classes(AUTH)
@permission_classes(PERMS)
@throttle_classes(THROTTLE)
def usage(request):
    from hameeda.billing.quotas import usage_snapshot
    from hameeda.core.tenancy import org_for_user
    return Response(usage_snapshot(getattr(request, "org", None) or org_for_user(owner_user(request))))


@api_view(["POST"])
@authentication_classes(AUTH)
@permission_classes(PERMS)
@throttle_classes(THROTTLE)
def test_chat(request):
    from hameeda.ai.pipeline.context import AIReplyError
    from hameeda.ai.service import generate
    s = TestChatSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    try:
        r = generate(s.validated_data["history"], owner_user(request), platform=s.validated_data["platform"], dry_run=True)
    except AIReplyError as exc:
        return Response({"error": str(exc)[:300]}, status=503)
    return Response({"reply": r.text, "outcome": r.outcome, "intent": r.intent, "language": r.language,
                     "retrieved": r.retrieved_ids, "tools": r.tool_calls, "timings_ms": r.timings, "models": r.models})


@api_view(["GET"])
@authentication_classes(AUTH)
@permission_classes(PERMS)
def models_health(request):
    from hameeda.ai.router import router
    return Response(router.health_snapshot())


test_chat.cls.required_scope = "ai:test"
test_chat.cls.required_permission = "ai.configure"
usage.cls.required_scope = "usage:read"
usage.cls.required_permission = "billing.manage"
models_health.cls.required_scope = "ai:test"
models_health.cls.required_permission = "ai.configure"
