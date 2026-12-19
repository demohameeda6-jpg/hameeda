import logging
import re
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from .inference_client import inference

logger = logging.getLogger(__name__)

OPT_OUT_PATTERNS = [
    r"^\s*(stop|stop all|stopall|unsubscribe|unsub|opt[\s-]?out|cancel|end|quit|remove me|band karo|bas karo)\W*\s*$",
    r"\b(stop|quit|cease)\s+(messaging|texting|sending|contacting|calling|spamming|bothering)\b",
    r"\b(don'?t|do not|dont|never)\s+(message|text|msg|contact|call|email|mail|ping|whatsapp|dm|send)\b[^.?!]{0,25}\b(me|us|again|anymore|any more)\b",
    r"\b(don'?t|do not|dont)\s+(want|need)\s+(any\s+)?(more\s+)?(messages|texts|msgs|updates|emails|notifications|offers)\b",
    r"\bno\s+(more\s+)?(messages|texts|msgs|updates|emails|spam)\b(\s+please)?",
    r"\b(remove|delete|take)\s+(me|my number|my email|my contact)\b[^.?!]{0,20}\b(from|off)\b[^.?!]{0,15}\b(list|lists|database|contacts|group)\b",
    r"\b(unsubscribe|opt me out|take me off)\b",
    r"\bnot interested\b[^.?!]{0,20}\b(stop|don'?t|do not)\b",
    r"\b(mujhe|mujhko|hame|hamein|humein|hume)\s+(dobara\s+|phir\s+se\s+|fir\s+se\s+|aur\s+|ab\s+|koi\s+)?(message|msg|messages|sms|call)\s+(mat|na|nahi|mt)\s+(karo|karna|kijiye|bhejo|bhejna|kro|kare|karein)\b",
    r"\b(message|msg|messages)\s+(bhejna\s+)?(band|bandh)\s+(karo|kar do|kijiye)\b",
    r"\b(mat|na)\s+(bhejo|bhejna|karo message)\b",
    r"मैसेज\s*(मत|ना)\s*(भेजो|भेजें|करो)|संदेश\s*(मत|ना)\s*(भेजें|भेजो)|बंद\s*करो",
    r"ਮੈਸੇਜ\s*(ਨਾ|ਮਤ)\s*(ਭੇਜੋ|ਕਰੋ)|ਬੰਦ\s*ਕਰੋ",
    r"(توقف|أوقف|اوقف|الغاء الاشتراك|إلغاء الاشتراك|لا\s*ترسل|لا\s*تراسلني|احذف\s*رقمي)",
    r"(مجھے\s*میسج\s*(مت|نہ)\s*کریں|بند\s*کرو)",
]
OPT_IN_PATTERNS = [
    r"^\s*(start|unstop|resume|subscribe|opt[\s-]?in|yes,? (send|message) me|haan bhejo|shuru karo)\W*\s*$",
    r"\b(you can|please)\s+(message|text|contact|send)\s+(me|updates)\s+(again|now)\b",
    r"\b(resume|restart|start)\s+(the\s+)?(messages|updates|alerts)\b",
    r"(ابدأ|اشترك)",
    r"(फिर से|दोबारा)\s*(मैसेज|अपडेट)\s*(भेजो|भेजें)",
]
PROPERTY_HINT = re.compile(r"\b(bhk|flat|plot|villa|house|kothi|rent|sale|buy|price|visit|sector|property|apartment|budget)\b", re.IGNORECASE)
OPT_OUT_RX = [re.compile(p, re.IGNORECASE) for p in OPT_OUT_PATTERNS]
OPT_IN_RX = [re.compile(p, re.IGNORECASE) for p in OPT_IN_PATTERNS]
HYPOTHESIS = "The writer does not want to receive any more messages from this business."
NLI_THRESHOLD = 0.88
INTENT_THRESHOLD = 0.92

REPLIES_OUT = {
    "hi": "ठीक है, अब हम आपको कोई और मैसेज नहीं भेजेंगे। अगर फिर से अपडेट चाहिए तो START लिख दीजिए।",
    "pa": "ਠੀਕ ਹੈ, ਹੁਣ ਅਸੀਂ ਤੁਹਾਨੂੰ ਹੋਰ ਸੁਨੇਹੇ ਨਹੀਂ ਭੇਜਾਂਗੇ। ਅੱਪਡੇਟ ਦੁਬਾਰਾ ਚਾਹੀਦੇ ਹੋਣ ਤਾਂ START ਲਿਖੋ।",
    "ar": "حسنًا، لن نرسل لك أي رسائل أخرى. إذا أردت التحديثات مرة أخرى، اكتب START.",
    "ur": "ٹھیک ہے، اب ہم آپ کو مزید پیغامات نہیں بھیجیں گے۔ دوبارہ اپڈیٹس کے لیے START لکھیں۔",
    "en": "Understood, we won't send you any more messages. If you ever want updates again, just reply START.",
}
REPLIES_IN = {
    "hi": "आपका स्वागत है! आपको फिर से अपडेट मिलेंगे। बताइए, कैसी प्रॉपर्टी ढूंढ रहे हैं?",
    "ar": "أهلًا بعودتك! ستصلك التحديثات مجددًا. ما نوع العقار الذي تبحث عنه؟",
    "en": "Welcome back! You'll get updates again. What kind of property are you looking for?",
}


@dataclass
class Decision:
    kind: str
    confidence: float
    method: str
    evidence: str = ""

    @property
    def is_opt_out(self):
        return self.kind == "opt_out"

    @property
    def is_opt_in(self):
        return self.kind == "opt_in"


NONE = Decision("none", 0.0, "none")


def _words(text):
    return len(re.findall(r"\w+", text or ""))


def detect(text: str, intent=None) -> Decision:
    t = (text or "").strip()
    if not t or len(t) > 600:
        return NONE
    for rx in OPT_IN_RX:
        if rx.search(t):
            return Decision("opt_in", 0.99, "rule", rx.pattern[:80])
    for rx in OPT_OUT_RX:
        m = rx.search(t)
        if m:
            if PROPERTY_HINT.search(t) and _words(t) > 12 and not re.search(r"(?i)unsubscribe|opt.?out|remove me", t):
                break
            return Decision("opt_out", 0.99, "rule", m.group(0)[:120])
    if _words(t) > 25 or PROPERTY_HINT.search(t):
        return NONE
    scores = inference.nli([(t, HYPOTHESIS)])
    if scores:
        ent = float(scores[0].get("entailment", 0.0))
        if ent >= NLI_THRESHOLD:
            return Decision("opt_out", round(ent, 3), "nli", t[:200])
        return NONE
    label = getattr(intent, "label", "")
    conf = float(getattr(intent, "confidence", 0.0) or 0.0)
    if label == "opt_out" and conf >= INTENT_THRESHOLD and getattr(intent, "source", "") != "prototype":
        return Decision("opt_out", round(conf, 3), "intent", t[:200])
    return NONE


def is_opted_out(conv) -> bool:
    from .models import CustomerProfile
    return CustomerProfile.objects.filter(conversation=conv, opted_out=True).exists()


def apply(conv, decision: Decision, actor_id=None):
    from .models import ConsentEvent, CustomerProfile
    if decision.kind not in ("opt_out", "opt_in"):
        return False
    with transaction.atomic():
        profile, _ = CustomerProfile.objects.select_for_update().get_or_create(conversation=conv)
        target = decision.kind == "opt_out"
        if profile.opted_out == target:
            return False
        profile.opted_out = target
        profile.opted_out_at = timezone.now() if target else None
        profile.save(update_fields=["opted_out", "opted_out_at", "updated_at"])
        ConsentEvent.objects.create(conversation=conv, kind=decision.kind, method=decision.method, confidence=decision.confidence,
                                    evidence=decision.evidence[:500], actor_id=actor_id)
    if target:
        from app.followups import cancel_pending
        from hameeda.channels.models import OutboundMessage
        from hameeda.engage.engine import stop
        cancel_pending(conv)
        stop(conv, "opted_out")
        OutboundMessage.objects.filter(conversation=conv, status=OutboundMessage.QUEUED, origin__in=("followup", "ai")).update(status=OutboundMessage.CANCELLED, last_error="customer opted out")
    try:
        from hameeda.core.audit import record
        record(f"consent.{decision.kind}", actor_kind="agent" if actor_id else "customer", target=conv, method=decision.method,
               confidence=decision.confidence)
    except Exception:
        logger.warning("consent audit failed", exc_info=True)
    logger.info("conversation %s %s via %s (%.2f)", conv.pk, decision.kind, decision.method, decision.confidence)
    return True


def set_by_agent(conv, opted_in: bool, actor):
    return apply(conv, Decision("opt_in" if opted_in else "opt_out", 1.0, "agent", "changed by agent"), actor_id=actor.pk)


def reply_for(kind: str, lang: str) -> str:
    table = REPLIES_OUT if kind == "opt_out" else REPLIES_IN
    return table.get((lang or "en").split("-")[0], table["en"])
