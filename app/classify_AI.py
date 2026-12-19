import logging
import re
from datetime import timedelta

from .text_clean import strip_quoted_reply
from .utils_ai import generate_ai_reply

logger = logging.getLogger(__name__)
HISTORY_LIMIT = 40


GAP_NOTE_AFTER = timedelta(hours=6)
DIGEST_MAX = 12
DIGEST_CHARS = 140


def _gap_text(delta):
    hours = delta.total_seconds() / 3600
    if hours < 48:
        return f"{int(hours)} hours"
    return f"{int(hours // 24)} days"


def build_history(messages_qs, limit=HISTORY_LIMIT):
    total = messages_qs.count()
    ordered = messages_qs.order_by("-timestamp", "-id")
    rows = list(ordered[:limit])[::-1]

    def is_email(m):
        return hasattr(m, "subject")

    out, prev_ts, last_subject = [], None, None
    for m in rows:
        body = (m.body or "").strip()
        reply = (m.reply_body or "").strip()
        if m.sender == "agent":
            if not body:
                continue
            role, text = "assistant", body
        elif body:
            role = "user"
            text = strip_quoted_reply(body) if is_email(m) else body
            if is_email(m):
                subj = (getattr(m, "subject", "") or "").strip()
                if subj and not re.match(r"(?i)^\s*(re|fwd?|aw)\s*:", subj) and subj.lower() != last_subject:
                    text = f"(Email subject: {subj})\n{text}"
                    last_subject = subj.lower()
            if prev_ts and m.timestamp and m.timestamp - prev_ts >= GAP_NOTE_AFTER:
                text = f"[Customer wrote again after {_gap_text(m.timestamp - prev_ts)}]\n{text}"
        elif reply:
            role, text = "assistant", reply
        else:
            continue
        prev_ts = m.timestamp or prev_ts
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + text
        else:
            out.append({"role": role, "content": text})

    if total > len(rows):
        older = []
        for m in ordered[len(rows): len(rows) + 80]:
            if m.sender != "agent" and (m.body or "").strip():
                t = strip_quoted_reply(m.body) if is_email(m) else m.body.strip()
                t = " ".join(t.split())
                older.append(t[:DIGEST_CHARS] + ("..." if len(t) > DIGEST_CHARS else ""))
            if len(older) >= DIGEST_MAX:
                break
        if older:
            note = ("[Earlier in this conversation (older messages not shown). The customer had said: "
                    + " | ".join(reversed(older)) + "]")
            if out and out[0]["role"] == "user":
                out[0]["content"] = note + "\n" + out[0]["content"]
            else:
                out.insert(0, {"role": "user", "content": note})
    return out


def classify_lead(conversation_history, user):
    if not conversation_history:
        return None
    from hameeda.ai.prompts.tasks import LEAD_JUDGE_SCHEMA, LEAD_JUDGE_SYSTEM
    from hameeda.ai.router import RoutingContext, router
    from hameeda.ai.types import AllProvidersFailed
    text = "\n".join(f"{m['role']}: {str(m['content'])[:500]}" for m in conversation_history[-30:])
    try:
        data, _ = router.complete_json("classify", LEAD_JUDGE_SYSTEM, f"Conversation:\n{text}", LEAD_JUDGE_SCHEMA,
                                       ctx=RoutingContext(user_id=getattr(user, "pk", None)), max_tokens=80)
    except (AllProvidersFailed, ValueError) as exc:
        logger.warning("AI lead analysis error: %s", exc)
        return None
    label = str(data.get("label", "")).capitalize()
    return label if label in ("Hot", "Warm", "Cold") else None


def analyze_lead_status(conversation_history, user):
    return classify_lead(conversation_history, user) or "Cold"


HOT_WORDS = ("price", "cost", "budget", "visit", "book", "schedule", "appointment", "available", "availability",
             "interested", "when can", "call me", "call", "number", "buy", "loan", "token", "advance", "negotiat",
             "final", "ready", "urgent", "asap", "today", "tomorrow", "this week", "emi", "registry", "possession")
COLD_WORDS = ("not interested", "no thanks", "no thank", "stop", "unsubscribe", "don't message", "do not message",
              "wrong number", "spam", "remove me")
WARM_WORDS = ("bhk", "flat", "villa", "plot", "house", "apartment", "property", "rent", "sale", "location",
              "sector", "details", "info", "photos", "size", "sqft", "looking", "need", "want", "?")


def heuristic_lead(history):
    mine = " ".join(m["content"].lower() for m in history if m["role"] == "user")
    if not mine.strip():
        return "Cold"
    if any(w in mine for w in COLD_WORDS):
        return "Cold"
    if any(w in mine for w in HOT_WORDS):
        return "Hot"
    n_user = sum(1 for m in history if m["role"] == "user")
    if n_user >= 2 or any(w in mine for w in WARM_WORDS):
        return "Warm"
    return "Cold"


def classify_conversation(conv, use_ai=True):
    try:
        from hameeda.ai.service import classify_conversation as scored
        label = scored(conv)
        if label:
            return label
    except Exception:
        logger.exception("lead scorer failed for conversation %s, using keywords", conv.pk)
    qs = conv.message_qs()
    history = build_history(qs)
    if not history:
        return None
    label = heuristic_lead(history)
    target = qs.exclude(sender="agent").exclude(body="").order_by("-timestamp", "-id").first()
    if target:
        qs.model.objects.filter(id=target.id).update(lead_status=label)
    return label
