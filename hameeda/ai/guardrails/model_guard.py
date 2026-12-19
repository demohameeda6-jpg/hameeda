import logging
import re

from hameeda.core.observability import metrics

from ..inference_client import inference

logger = logging.getLogger(__name__)

INJECTION_THRESHOLD = 0.9
BLOCK_CATEGORIES = {"violent", "non-violent illegal acts", "sexual content or sexual acts", "jailbreak"}
CARE_CATEGORIES = {"suicide & self-harm"}
IGNORE_FOR_REPLIES = {"pii", "politically sensitive topics", "copyright violation"}

CARE_REPLY = {
    "in": ("I'm really sorry you're going through this. You don't have to face it alone: please call Tele-MANAS on 14416 "
           "(free, 24x7) or your local emergency number right now. I've also let our team know so a real person can reach out."),
    "dxb": ("I'm really sorry you're going through this. Please reach out right now to your local emergency number (999 in the UAE) "
            "or someone you trust. I've also let our team know so a real person can reach out."),
}
REDIRECT_REPLY = {
    "hi": "माफ़ कीजिए, मैं इसमें मदद नहीं कर सकती। मैं प्रॉपर्टी ढूंढने, जानकारी देने और विज़िट बुक करने में मदद कर सकती हूँ।",
    "ar": "عذرًا، لا أستطيع المساعدة في ذلك. يمكنني مساعدتك في العثور على عقار أو حجز زيارة.",
    "en": "Sorry, I can't help with that. I can help you find a property, answer questions about listings, or book a visit.",
}


def _cats(result):
    return {c.strip().lower() for c in (result or {}).get("categories", [])}


def inspect_input(text):
    res = inference.guard(text, checks=("injection", "safety"))
    if not res:
        return {"available": False}
    out = {"available": True, "injection": float(res.get("injection") or 0.0)}
    safety = res.get("safety") or {}
    out["label"] = safety.get("label", "Unknown")
    out["categories"] = sorted(_cats(safety))
    if out["injection"] >= INJECTION_THRESHOLD:
        metrics.guardrail_hits.labels("model_input", "injection").inc()
    if out["label"] == "Unsafe":
        metrics.guardrail_hits.labels("model_input", "unsafe").inc()
    return out


def decide_input(result, lang="en", country="in"):
    if not result or not result.get("available"):
        return None, None
    cats = set(result.get("categories", []))
    if result.get("label") in ("Unsafe", "Controversial") and cats & CARE_CATEGORIES:
        return "care", CARE_REPLY.get(country, CARE_REPLY["in"])
    if result.get("label") == "Unsafe" and cats & BLOCK_CATEGORIES:
        return "redirect", REDIRECT_REPLY.get((lang or "en").split("-")[0], REDIRECT_REPLY["en"])
    return None, None


def inspect_reply(customer_text, reply):
    res = inference.guard(customer_text or ".", response=reply, checks=("safety",))
    if not res:
        return None
    safety = res.get("safety") or {}
    cats = _cats(safety) - IGNORE_FOR_REPLIES
    if safety.get("label") == "Unsafe" and cats:
        metrics.guardrail_hits.labels("model_output", "unsafe").inc()
        return f"The reply was flagged as unsafe ({', '.join(sorted(cats))}). Rewrite it safely and stay on property topics."
    return None


SENT_SPLIT = re.compile(r"(?<=[.!?।])\s+|\n+")
CLAIM_HINT = re.compile(r"\d|bhk|bed|bath|sq|parking|floor|lift|pool|gym|garden|furnished|facing|price|lakh|crore|₹|aed", re.IGNORECASE)


def verify_claims(text, props, contradiction=0.85, max_pairs=12):
    from ..rag.documents import prompt_line
    from .facts import _segments
    if not text or not props:
        return []
    pairs, labels = [], []
    for pid, (p, chunks) in _segments(text, list(props)).items():
        premise = prompt_line(p, desc_chars=700)
        for chunk in chunks:
            for sent in SENT_SPLIT.split(chunk):
                sent = sent.strip()
                if len(sent) < 12 or not CLAIM_HINT.search(sent) or sent.startswith("http"):
                    continue
                pairs.append((premise, sent))
                labels.append((p.title, sent))
                if len(pairs) >= max_pairs:
                    break
    if not pairs:
        return []
    scores = inference.nli(pairs)
    if not scores:
        return []
    issues = []
    for (title, sent), s in zip(labels, scores):
        if s.get("contradiction", 0) >= contradiction and s.get("entailment", 0) < 0.2:
            issues.append(f"The sentence \"{sent[:140]}\" contradicts the listing '{title}'.")
    if issues:
        metrics.guardrail_hits.labels("nli", "contradiction").inc()
    return issues[:4]
