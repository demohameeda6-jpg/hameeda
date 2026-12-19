import logging

from .pipeline.context import AIReplyError, ReplyResult, TurnContext
from .pipeline.runner import pipeline

logger = logging.getLogger(__name__)


def _agent_for(user):
    from app.models import AgentSettings
    agent = AgentSettings.objects.filter(user=user).first()
    if agent is None:
        raise AIReplyError(f"No AgentSettings for user {user.pk}")
    return agent


def generate(history, user, platform=None, customer_name=None, agent=None, conversation=None, dry_run=False) -> ReplyResult:
    agent = agent or _agent_for(user)
    t = TurnContext(user=user, agent=agent, platform=platform, raw_history=list(history or []),
                    conversation=conversation, customer_name=customer_name, dry_run=dry_run)
    return pipeline.run(t)


def generate_text(history, user, platform=None, customer_name=None, agent=None, conversation=None) -> str:
    result = generate(history, user, platform, customer_name, agent, conversation, dry_run=conversation is None)
    if result.skip or not result.text:
        raise AIReplyError(f"no reply ({result.outcome})")
    return result.text


def classify_conversation(conv, use_ai: bool = True):
    from app.classify_AI import build_history

    from .memory import profile as prof
    from .nlu.lead_score import build_features, lead_model
    qs = conv.message_qs()
    history = build_history(qs)
    if not history:
        return None
    p = prof.get(conv)
    feats = build_features(conv, history, p)
    score = lead_model.score(feats)
    type(p).objects.filter(pk=p.pk).update(lead_score=score.probability, lead_label=score.label,
                                           lead_explanation=[list(c) for c in score.contributions])
    target = qs.exclude(sender__in=("agent", "owner")).exclude(body="").order_by("-timestamp", "-id").first()
    if target:
        qs.model.objects.filter(id=target.id).update(lead_status=score.label)
    return score.label


def alert_summary(conv, reason: str) -> str:
    from app.agent_alerts import _buyer_texts

    from .prompts.tasks import ALERT_SUMMARY_SYSTEM
    from .router import RoutingContext, router
    from .types import AllProvidersFailed
    texts = _buyer_texts(conv)
    if not texts:
        return ""
    user = getattr(conv.channel(), "user", None)
    ctx = RoutingContext(user_id=getattr(user, "pk", None), conversation_id=conv.pk)
    try:
        text, _ = router.complete_text("alert_summary", ALERT_SUMMARY_SYSTEM,
                                       f"Reason: {reason}\nCustomer messages:\n" + "\n".join(texts[-20:]), ctx=ctx,
                                       max_tokens=120, temperature=0.1)
    except AllProvidersFailed:
        return ""
    return " ".join(text.split())[:400]
