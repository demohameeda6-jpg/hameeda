import logging

from django.utils import timezone

from .router import RoutingContext, router
from .types import AllProvidersFailed

logger = logging.getLogger(__name__)

NBA_SCHEMA = {
    "type": "object",
    "properties": {
        "actions": {
            "type": "array", "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["call_now", "send_listings", "confirm_visit", "share_documents",
                                                          "discuss_price", "send_followup", "close_deal", "wait"]},
                    "why": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["action", "why", "message"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["actions"],
    "additionalProperties": False,
}

NBA_SYSTEM = (
    "You advise a busy real-estate agent on the next best actions for ONE lead. Use only facts given. "
    "For each action give a short reason and, when useful, a ready-to-send message in the customer's language "
    "(plain text, one or two sentences, no invented prices or promises). Output JSON only."
)

RULES = {
    "closing": [("close_deal", "Customer said they are ready to proceed.", "")],
    "negotiating": [("discuss_price", "Customer is asking about price; only you can negotiate.", "")],
    "visit_scheduled": [("confirm_visit", "A visit is booked; a personal confirmation builds trust.", "")],
    "visited": [("call_now", "They visited recently; a call converts best right after a visit.", "")],
    "dormant": [("send_followup", "No reply for two weeks; a fresh relevant option can restart the chat.", "")],
}


def rule_actions(profile):
    return [{"action": a, "why": w, "message": m, "source": "rule"} for a, w, m in RULES.get(profile.stage, [])]


def suggest(conv, profile, history, use_llm: bool = True):
    actions = rule_actions(profile)
    if use_llm and profile.stage not in ("lost",):
        facts = {
            "stage": profile.stage, "lead": profile.lead_label, "score": profile.lead_score, "slots": profile.slots,
            "language": profile.language, "shared_listings": len(profile.shared_property_ids or []),
            "last_messages": [f"{m['role']}: {m['content'][:200]}" for m in history[-8:]],
        }
        user = getattr(conv.channel(), "user", None)
        try:
            data, _ = router.complete_json("nba", NBA_SYSTEM, str(facts), NBA_SCHEMA,
                                           ctx=RoutingContext(user_id=getattr(user, "pk", None), conversation_id=conv.pk),
                                           max_tokens=350, temperature=0.2)
            for a in data.get("actions", [])[:3]:
                if a.get("action") not in [x["action"] for x in actions]:
                    actions.append({"action": a["action"], "why": a.get("why", "")[:200], "message": a.get("message", "")[:500],
                                    "source": "model"})
        except (AllProvidersFailed, ValueError, KeyError):
            pass
    actions = actions[:3]
    type(profile).objects.filter(pk=profile.pk).update(next_actions=[{**a, "at": timezone.now().isoformat()} for a in actions])
    return actions
