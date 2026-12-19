import hashlib
import hmac
import json
import logging
from datetime import datetime
from datetime import timezone as dt_tz

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from hameeda.core.audit import record
from hameeda.core.http import ResilientClient

from .models import BillingEvent, Plan, Subscription

logger = logging.getLogger(__name__)

STATUS_MAP = {
    "subscription.activated": Subscription.ACTIVE,
    "subscription.charged": Subscription.ACTIVE,
    "subscription.resumed": Subscription.ACTIVE,
    "subscription.pending": Subscription.PAST_DUE,
    "subscription.halted": Subscription.HALTED,
    "subscription.cancelled": Subscription.CANCELLED,
    "subscription.completed": Subscription.CANCELLED,
}


def client():
    import base64
    auth = base64.b64encode(f"{settings.RAZORPAY_KEY_ID}:{settings.RAZORPAY_KEY_SECRET}".encode()).decode()
    return ResilientClient("razorpay", "https://api.razorpay.com/v1", default_headers={"Authorization": f"Basic {auth}"})


def create_subscription(org, plan: Plan, total_count: int = 120):
    data = client().json("POST", "subscriptions", json={
        "plan_id": plan.razorpay_plan_id, "total_count": total_count, "customer_notify": 1,
        "notes": {"org": str(org.uuid)},
    }, idempotent=False)
    sub, _ = Subscription.objects.update_or_create(org=org, defaults={
        "plan": plan, "provider": "razorpay", "provider_subscription_id": data["id"], "status": Subscription.TRIAL})
    record("billing.subscription_created", org=org, target=sub, plan=plan.code)
    return data


def verify(body: bytes, signature: str) -> bool:
    secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@csrf_exempt
@require_POST
def webhook(request):
    body = request.body
    if not verify(body, request.headers.get("X-Razorpay-Signature", "")):
        return HttpResponse(status=400)
    event_id = request.headers.get("X-Razorpay-Event-Id", "") or hashlib.sha256(body).hexdigest()
    try:
        payload = json.loads(body.decode("utf-8"))
    except ValueError:
        return HttpResponse(status=400)
    try:
        with transaction.atomic():
            ev = BillingEvent.objects.create(provider="razorpay", event_id=event_id[:80], kind=payload.get("event", "")[:60], payload=payload)
            _apply(payload)
            BillingEvent.objects.filter(pk=ev.pk).update(processed=True)
    except IntegrityError:
        return HttpResponse(status=200)
    except Exception:
        logger.exception("razorpay webhook failed")
        return HttpResponse(status=500)
    return HttpResponse(status=200)


def _apply(payload):
    kind = payload.get("event", "")
    entity = ((payload.get("payload") or {}).get("subscription") or {}).get("entity") or {}
    if not entity.get("id") or kind not in STATUS_MAP:
        return
    sub = Subscription.objects.select_related("org").filter(provider_subscription_id=entity["id"]).first()
    if sub is None:
        return
    sub.status = STATUS_MAP[kind]
    for src, dst in (("current_start", "current_period_start"), ("current_end", "current_period_end")):
        if entity.get(src):
            setattr(sub, dst, datetime.fromtimestamp(int(entity[src]), tz=dt_tz.utc))
    if entity.get("customer_id"):
        sub.provider_customer_id = entity["customer_id"]
    sub.save()
    cache.delete(f"plan_limits:{sub.org_id}")
    record(f"billing.{kind}", org=sub.org, target=sub, actor_kind="system", status=sub.status)
