import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from hameeda.core.observability import metrics

from . import timing
from .models import Cadence, CadenceStep, Enrollment, Touch

logger = logging.getLogger(__name__)

DEFAULT_STEPS = (
    {"order": 1, "delay_hours": 26, "goal": "nudge", "policy": "template_ok"},
    {"order": 2, "delay_hours": 96, "goal": "value", "policy": "template_ok"},
    {"order": 3, "delay_hours": 240, "goal": "last_chance", "policy": "template_ok"},
)
NO_ENROLL_STAGES = {"lost", "closing", "negotiating", "visit_scheduled"}
STOP_STAGES = {"lost", "closing", "negotiating"}


def default_cadence(owner):
    cad = Cadence.objects.filter(owner=owner, active=True, is_default=True).first()
    if cad:
        return cad
    with transaction.atomic():
        cad, created = Cadence.objects.get_or_create(owner=owner, is_default=True, defaults={"name": "Re-engage quiet leads"})
        if created:
            CadenceStep.objects.bulk_create([CadenceStep(cadence=cad, **s) for s in DEFAULT_STEPS])
    return cad


def _last_inbound(conv):
    return (conv.message_qs().exclude(sender__in=("agent", "owner")).exclude(body="")
            .order_by("-timestamp").values_list("timestamp", flat=True).first())


def _profile(conv):
    from hameeda.ai.models import CustomerProfile
    return CustomerProfile.objects.filter(conversation=conv).first()


def stop(conv, reason: str):
    n = Enrollment.objects.filter(conversation=conv, status=Enrollment.ACTIVE).update(status=Enrollment.STOPPED, stop_reason=reason[:60])
    if n and reason == "customer_replied":
        Touch.objects.filter(conversation=conv, replied=False, created_at__gte=timezone.now() - timedelta(days=30)).update(replied=True)
    return n


def enroll(conv):
    owner = getattr(conv.channel(), "user", None)
    if owner is None:
        return None
    profile = _profile(conv)
    if conv.ai_paused or (profile and (profile.opted_out or profile.stage in NO_ENROLL_STAGES)):
        stop(conv, "not_eligible")
        return None
    anchor = _last_inbound(conv)
    if anchor is None:
        return None
    cad = default_cadence(owner)
    first = cad.steps.order_by("order").first()
    if first is None:
        return None
    stop(conv, "re_enrolled")
    nxt = timing.place(anchor + timedelta(hours=first.delay_hours), profile, snap=first.delay_hours >= 20)
    return Enrollment.objects.create(conversation=conv, cadence=cad, step_index=0, anchor_at=anchor, next_at=nxt)


def _stop_reason(enr, conv, profile):
    if conv.ai_paused:
        return "agent_handling"
    if profile and profile.opted_out:
        return "opted_out"
    if profile and profile.stage in STOP_STAGES:
        return f"stage_{profile.stage}"
    last = _last_inbound(conv)
    if last and last > enr.anchor_at:
        return "customer_replied"
    from app.models import Booking
    if Booking.objects.filter(conversation=conv, status="confirmed", start_at__gte=timezone.now()).exists():
        return "visit_booked"
    channel = conv.channel()
    if channel is None or not channel.active:
        return "channel_inactive"
    return ""


def new_listings_for(conv, profile, since, limit=2):
    from app.models import Property

    from .alerts import match_score
    owner = conv.channel().user
    qs = Property.objects.filter(owner=owner, status="available", created_at__gte=since).order_by("-created_at")[:200]
    shared = set((profile.shared_property_ids if profile else []) or [])
    scored = [(match_score((profile.slots if profile else {}) or {}, p), p) for p in qs if p.pk not in shared]
    scored = [x for x in scored if x[0] >= 0.6]
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored[:limit]]


def deliver(conv, text, mode_policy, purpose, dedupe, origin="followup", template_values=(), profile=None):
    from hameeda.channels import outbox
    from hameeda.channels.registry import adapter
    ad = adapter(conv.platform)
    window_open = ad.can_send_freeform(conv)
    if conv.platform == "email" or window_open:
        payload = {}
        if conv.platform == "email":
            last = conv.messages.exclude(sender="agent").order_by("-timestamp").first()
            subj = getattr(last, "subject", "") or "Following up"
            payload = {"subject": subj if subj.lower().startswith("re:") else f"Re: {subj}",
                       "in_reply_to": getattr(last, "message_id", "") or "", "thread_id": getattr(last, "thread_id", "") or ""}
        out = outbox.enqueue(conv, text, origin=origin, payload=payload, dedupe_key=dedupe, priority=4, expires_in=timedelta(hours=3))
        return out, "freeform", ""
    if conv.platform == "whatsapp" and mode_policy == "template_ok":
        from hameeda.channels.whatsapp.templates import body_params, pick
        lang = ((getattr(profile, "language", "") or "en").split("-")[0])
        tpl = pick(conv.whatsapp_channel, purpose, lang)
        if tpl is None:
            return None, "skipped", f"no approved '{purpose}' template"
        name = (getattr(profile, "name", "") or conv.sender_username or "there").split(" ")[0]
        values = list(template_values) or [name, text[:900]]
        out = outbox.enqueue(conv, None, origin=origin, kind="template", dedupe_key=dedupe, priority=4,
                             payload={"template": tpl.name, "language": tpl.language, "components": body_params(tpl, values),
                                      "display_text": text or f"[template {tpl.name}]"})
        return out, "template", ""
    return None, "skipped", "messaging window closed"


def run_step(enr: Enrollment):
    conv = enr.conversation
    profile = _profile(conv)
    reason = _stop_reason(enr, conv, profile)
    if reason:
        Enrollment.objects.filter(pk=enr.pk).update(status=Enrollment.STOPPED, stop_reason=reason)
        return f"stopped:{reason}"
    now = timezone.now()
    if timing.is_quiet(now):
        Enrollment.objects.filter(pk=enr.pk).update(next_at=timing.place(now, profile))
        return "deferred_quiet_hours"
    steps = list(enr.cadence.steps.order_by("order")) if enr.cadence else []
    if enr.step_index >= len(steps):
        Enrollment.objects.filter(pk=enr.pk).update(status=Enrollment.COMPLETED, next_at=None)
        return "completed"
    step = steps[enr.step_index]
    from app.classify_AI import build_history

    from .compose import compose
    history = build_history(conv.message_qs(), limit=30)
    fresh = new_listings_for(conv, profile, enr.last_sent_at or enr.anchor_at) if step.goal in ("value", "nudge") else []
    text = compose(conv, step.goal, history, fresh, step.instructions, profile=profile)
    if not text:
        out, mode, skipped = None, "skipped", "composer unavailable or failed checks"
    else:
        out, mode, skipped = deliver(conv, text, step.policy, step.template_purpose, f"cadence:{enr.pk}:{step.order}", profile=profile)
    Touch.objects.create(enrollment=enr, conversation=conv, step_order=step.order, mode=mode, text=text or "", outbound=out,
                         skipped_reason=skipped)
    metrics.tasks.labels("cadence_step", mode).inc()
    if out is not None and fresh:
        from hameeda.ai.memory import profile as prof
        prof.update(conv, shared_ids=[p.pk for p in fresh])
    nxt_index = enr.step_index + 1
    if nxt_index >= len(steps):
        Enrollment.objects.filter(pk=enr.pk).update(step_index=nxt_index, status=Enrollment.COMPLETED, next_at=None,
                                                     last_sent_at=now if out else enr.last_sent_at)
        return f"sent_last:{mode}"
    nxt = steps[nxt_index]
    when = timing.place(enr.anchor_at + timedelta(hours=nxt.delay_hours), profile, snap=True)
    if when <= now:
        when = timing.place(now + timedelta(hours=6), profile, snap=True)
    Enrollment.objects.filter(pk=enr.pk).update(step_index=nxt_index, next_at=when, last_sent_at=now if out else enr.last_sent_at)
    return f"sent:{mode}"


def run_due(limit=500):
    due = list(Enrollment.objects.filter(status=Enrollment.ACTIVE, next_at__lte=timezone.now())
               .select_related("conversation", "cadence").order_by("next_at")[:limit])
    results = {}
    for enr in due:
        try:
            r = run_step(enr)
        except Exception:
            logger.exception("cadence step failed for enrollment %s", enr.pk)
            Enrollment.objects.filter(pk=enr.pk).update(next_at=timezone.now() + timedelta(minutes=30))
            r = "error"
        results[r.split(":")[0]] = results.get(r.split(":")[0], 0) + 1
    return results
