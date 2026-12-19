import io
import logging

from celery import shared_task
from django.db import transaction

from hameeda.core.observability import metrics

logger = logging.getLogger(__name__)


@shared_task(name="hai.index_property", queue="ai_batch", acks_late=True, autoretry_for=(Exception,), retry_backoff=10,
             retry_kwargs={"max_retries": 3})
def index_property(property_id: int):
    from app.models import Property

    from .rag.indexer import index_properties
    p = Property.objects.filter(pk=property_id).first()
    if p is None:
        return "missing"
    n = index_properties([p])
    from django.core.cache import cache
    cache.delete(f"known_cities:{p.owner_id}")
    return f"indexed:{n}"


@shared_task(name="hai.index_listing_photos", queue="ai_batch", acks_late=True, time_limit=900, soft_time_limit=880)
def index_listing_photos(property_id: int):
    from app.models import Property

    from .media import index_listing_photos as run
    p = Property.objects.filter(pk=property_id).prefetch_related("images").first()
    if p is None:
        return "missing"
    return run(p)


@shared_task(name="hai.after_bulk_import", queue="ai_batch", time_limit=6 * 3600, soft_time_limit=6 * 3600 - 60)
def after_bulk_import(owner_id: int, property_ids: list):
    from django.conf import settings
    from django.core.cache import cache

    from app.models import Property

    from .rag.indexer import index_properties
    ids = [int(i) for i in property_ids][:200000]
    embedded = 0
    for i in range(0, len(ids), 500):
        chunk = list(Property.objects.filter(owner_id=owner_id, pk__in=ids[i:i + 500]))
        embedded += index_properties(chunk)
    cache.delete(f"known_cities:{owner_id}")
    for pid in ids[:getattr(settings, "BULK_PHOTO_INDEX_MAX", 2000)]:
        index_listing_photos.apply_async(args=[pid], countdown=2)
    alerts = 0
    if len(ids) <= getattr(settings, "BULK_IMPORT_ALERT_MAX_ROWS", 50):
        from hameeda.engage.tasks import listing_alerts
        for pid in ids:
            listing_alerts.apply_async(args=[pid], countdown=300)
            alerts += 1
    return {"embedded": embedded, "photo_jobs": min(len(ids), getattr(settings, "BULK_PHOTO_INDEX_MAX", 2000)), "alert_jobs": alerts}


@shared_task(name="hai.reindex_owner", queue="ai_batch", time_limit=3600, soft_time_limit=3500)
def reindex_owner(owner_id: int, force: bool = False):
    from .rag.indexer import index_owner
    return index_owner(owner_id, force=force)


@shared_task(name="hai.reindex_all", queue="ai_batch", time_limit=6 * 3600)
def reindex_all(force: bool = False):
    from app.models import Property
    owners = Property.objects.exclude(owner_id=None).values_list("owner_id", flat=True).distinct()
    for o in owners:
        reindex_owner.delay(o, force)
    return len(owners)


@shared_task(name="hai.after_turn", queue="ai_batch", acks_late=True, ignore_result=True)
def after_turn(conversation_id: int):
    from app.classify_AI import build_history
    from app.models import Conversation

    from .memory import summarizer
    from .service import classify_conversation
    conv = Conversation.objects.filter(pk=conversation_id).first()
    if conv is None:
        return "missing"
    try:
        classify_conversation(conv)
    except Exception:
        logger.exception("lead scoring failed for %s", conversation_id)
    try:
        from .memory import profile as prof
        from .nba import suggest
        p = prof.get(conv)
        if p.stage in ("closing", "negotiating", "visited", "visit_scheduled", "dormant") or conv.ai_paused:
            suggest(conv, p, build_history(conv.message_qs(), limit=20))
    except Exception:
        logger.exception("next best action failed for %s", conversation_id)
    try:
        if summarizer.needs_summary(conv):
            summarizer.summarize(conv, build_history(conv.message_qs(), limit=200))
    except Exception:
        logger.exception("summary failed for %s", conversation_id)
    metrics.tasks.labels("after_turn", "ok").inc()
    return "ok"


def _store_artifact(kind, model, metrics_, embed_model=""):
    import joblib

    from .models import ClassifierArtifact
    buf = io.BytesIO()
    joblib.dump(model, buf)
    with transaction.atomic():
        last = ClassifierArtifact.objects.filter(kind=kind, org_id__isnull=True).order_by("-version").first()
        version = (last.version + 1) if last else 1
        ClassifierArtifact.objects.filter(kind=kind, org_id__isnull=True).update(is_active=False)
        art = ClassifierArtifact.objects.create(kind=kind, version=version, embed_model=embed_model, blob=buf.getvalue(),
                                                metrics=metrics_, is_active=True)
    return art


@shared_task(name="hai.train_intent", queue="ai_batch", time_limit=3600)
def train_intent(min_examples: int = 50):
    from .inference_client import inference
    from .models import TrainingExample
    from .nlu.intent import INTENTS, train_head
    rows = list(TrainingExample.objects.filter(kind="intent", label__in=INTENTS).values_list("text", "label")[:50000])
    if len(rows) < min_examples:
        return f"skipped: {len(rows)} examples"
    model, m = train_head(rows)
    if m.get("cv_accuracy") is not None and m["cv_accuracy"] < 0.6:
        return f"rejected: accuracy {m['cv_accuracy']:.3f}"
    art = _store_artifact("intent", model, m, inference.embed_model)
    return f"intent v{art.version} {m}"


@shared_task(name="hai.train_lead", queue="ai_batch", time_limit=3600)
def train_lead():
    from app.classify_AI import build_history
    from app.models import Booking, Conversation, Handover

    from .memory import profile as prof
    from .nlu.lead_score import build_features, train
    convs = Conversation.objects.order_by("-id")[:20000]
    rows = []
    for conv in convs.iterator(chunk_size=200):
        history = build_history(conv.message_qs(), limit=60)
        if len([m for m in history if m["role"] == "user"]) < 2:
            continue
        positive = (Booking.objects.filter(conversation=conv, status="completed").exists()
                    or Handover.objects.filter(conversation=conv, reason="ready").exists())
        rows.append((build_features(conv, history, prof.get(conv)), positive))
    model, m = train(rows)
    if m["auc"] < 0.65:
        return f"rejected: auc {m['auc']}"
    art = _store_artifact("lead", model, m)
    return f"lead v{art.version} {m}"


@shared_task(name="hai.purge_telemetry", queue="maintenance")
def purge_telemetry(days: int = 90):
    from datetime import timedelta

    from django.utils import timezone

    from .models import ModelInvocation, TurnTrace
    cutoff = timezone.now() - timedelta(days=days)
    a, _ = ModelInvocation.objects.filter(created_at__lt=cutoff).delete()
    b, _ = TurnTrace.objects.filter(created_at__lt=cutoff).delete()
    return {"invocations": a, "traces": b}


@shared_task(name="hai.warmup", queue="ai_batch")
def warmup():
    from .router import router
    return router.health_snapshot()
