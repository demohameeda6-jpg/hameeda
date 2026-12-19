import json
import logging
import re
from datetime import timedelta

from django.utils import timezone

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

REASONS = ("human", "negotiation", "cant_answer", "upset", "ready", "visit_booked")
PAUSE_REASONS = {"human", "negotiation", "upset"}
DEDUPE = {"human": timedelta(minutes=10)}
DEFAULT_DEDUPE = timedelta(hours=6)

REASON_LABELS = {
    "human": "Buyer asked to talk to you",
    "negotiation": "Buyer wants to negotiate",
    "cant_answer": "Hameeda could not answer",
    "upset": "Buyer sounds upset or confused",
    "ready": "Buyer is ready to buy",
    "visit_booked": "Visit booked",
}

HANDOVER_RE = re.compile(r"\[\[\s*HANDOVER\b(.*?)\]\]", re.DOTALL | re.IGNORECASE)
HANDOVER_DANGLING_RE = re.compile(r"\[\[\s*HANDOVER\b.*$", re.DOTALL | re.IGNORECASE)


def _rx(*parts):
    return re.compile("|".join(parts), re.IGNORECASE)


HUMAN_RE = _rx(
    r"\b(talk|speak|chat|connect|discuss)\w*\b[^.?!\n]{0,30}\b(agent|human|real person|person|someone|owner|broker|dealer|manager|sir|madam|ma'am)\b",
    r"\b(want|need|get|give)\b[^.?!\n]{0,15}\b(an? )?(agent|human|real person)\b",
    r"\b(real|actual) (person|human)\b", r"\bhuman (please|pls)\b", r"\bnot (a |an )?(bot|robot|ai)\b",
    r"\b(call|phone|ring) me\b", r"\bplease call\b", r"\bcan (he|she|someone|the agent) call\b",
    r"\b(agent|owner|sir|madam|broker|kisi) se baat\b", r"\bbaat karw?a\b", r"\binsaan se\b",
)
NEGOTIATION_RE = _rx(
    r"\bdiscount", r"\bnegotia", r"\bbargain", r"\b(best|final|lowest|last|least|bottom) (price|rate|offer|deal)\b",
    r"\b(reduce|lower|bring down|come down)\b[^.?!\n]{0,20}\b(price|rate|it|amount)\b", r"\bany scope\b",
    r"\btoo (expensive|costly)\b", r"\b(price|rate) (is )?(too )?high\b", r"\bcan you do\b[^.?!\n]{0,15}\b(lakh|lac|cr|crore|k)\b",
    r"\b(kam|kuch kam|thoda kam)\b[^.?!\n]{0,12}\b(karo|kar do|ho sakta|hoga|ho jayega)\b", r"\b(rate|price|daam) kam\b", r"\bmol bhav\b",
)
UPSET_RE = _rx(
    r"\b(worst|useless|pathetic|stupid|idiot|rubbish|nonsense|ridiculous|horrible|terrible)\b", r"\b(fraud|scam|cheat)",
    r"\bwast(e|ing) (of )?(my )?time\b", r"\bnot (at all )?helpful\b", r"\byou('re| are) not (listening|understanding|getting it)\b",
    r"\b(frustrat|annoy|irritat|disappoint|fed up)", r"\b(angry|upset)\b", r"\bbakwas\b", r"\bbekar\b", r"\bpagal\b",
    r"\bconfus", r"\b(i )?(don'?t|do not|dont) (understand|get it)\b", r"\bnot clear\b", r"\bmakes no sense\b",
    r"\bwhat do you mean\b", r"\bsamajh (nahi|nhi)\b", r"\?\?\?",
)
READY_RE = _rx(
    r"\bready to (buy|purchase|rent|move|pay|proceed|close|sign)\b", r"\bi('ll| will) take (it|this|that)\b",
    r"\bwant to (buy|purchase|finali[sz]e|close)\b[^.?!\n]{0,20}\b(it|this|that|now|today|flat|house|plot|property)\b",
    r"\bfinali[sz]e\b", r"\blet'?s (close|proceed|do it|go ahead)\b", r"\bgo ahead with\b",
    r"\btoken (amount|money|payment)\b", r"\b(pay|send|give)\b[^.?!\n]{0,12}\b(token|advance|booking amount)\b",
    r"\b(sign|send)\b[^.?!\n]{0,12}\bagreement\b", r"\bdeal (done|final|pakka)\b",
)
GAP_RE = _rx(
    r"\bdon'?t have (that|this|the|those|these|any) (detail|information|info|data)", r"\bdo not have (that|this|the) (detail|information|info)",
    r"\b(i'?m|i am) not sure about (that|this)\b", r"\b(can'?t|cannot|unable to) (confirm|answer|say|commit)\b",
    r"\bnot (in|part of) (my|the) (details|information|listing)", r"\bi('ll| will) (check|confirm) (with|and get back)\b",
)


def is_human_request(text):
    return bool(HUMAN_RE.search(text or ""))


def detect_reason(text):
    t = text or ""
    if HUMAN_RE.search(t):
        return "human"
    if NEGOTIATION_RE.search(t):
        return "negotiation"
    if UPSET_RE.search(t):
        return "upset"
    if READY_RE.search(t):
        return "ready"
    return None


def reply_admits_gap(reply):
    return bool(GAP_RE.search(reply or ""))


def extract_handover(text):
    found = []

    def grab(m):
        data = {}
        j = re.search(r"\{.*\}", m.group(1) or "", re.DOTALL)
        if j:
            try:
                data = json.loads(j.group(0))
            except ValueError:
                data = {}
        if not isinstance(data, dict):
            data = {}
        reason = str(data.get("reason") or "").strip().lower()
        found.append({"reason": reason if reason in REASONS else "cant_answer",
                      "summary": " ".join(str(data.get("summary") or "").split())[:400]})
        return ""

    clean = HANDOVER_RE.sub(grab, text or "")
    clean = HANDOVER_DANGLING_RE.sub("", clean)
    return clean.strip(), (found[0] if found else None)


def office_person(agent, user):
    name = (getattr(agent, "office_name", "") or "").strip()
    if name:
        return name
    prof = getattr(user, "agent_profile", None) if user else None
    try:
        if prof and (prof.display_name or "").strip() and prof.display_name.strip() != user.username:
            return prof.display_name.strip()
    except Exception:
        _log.debug("suppressed %s", "error", exc_info=True)
        pass
    return ((getattr(user, "first_name", "") or "").strip()) if user else ""


def agent_first_name(agent, user):
    return (office_person(agent, user).split(" ") or [""])[0]


def human_request_reply(agent, user):
    who = agent_first_name(agent, user)
    if who:
        return f"Sure. I've let {who} know right away, and {who} will reply to you here personally very soon."
    return "Sure. I've let the agent know right away, and they will reply to you here personally very soon."


def ai_paused_for(conv, incoming=None):
    if not conv.ai_paused:
        return False
    if incoming is not None and conv.ai_paused_at and getattr(incoming, "timestamp", None):
        return incoming.timestamp >= conv.ai_paused_at
    return True


def pause(conv):
    from .followups import cancel_pending
    if not conv.ai_paused:
        conv.ai_paused, conv.ai_paused_at = True, timezone.now()
        type(conv).objects.filter(pk=conv.pk).update(ai_paused=True, ai_paused_at=conv.ai_paused_at)
    cancel_pending(conv)


def resume(conv):
    from .models import Handover
    conv.ai_paused, conv.ai_paused_at = False, None
    type(conv).objects.filter(pk=conv.pk).update(ai_paused=False, ai_paused_at=None)
    Handover.objects.filter(conversation=conv, resolved=False).update(resolved=True, resolved_at=timezone.now())


def open_handover(conv, reason, summary="", trigger="", alert=True):
    from .models import Handover
    try:
        if reason not in REASONS:
            reason = "cant_answer"
        user = getattr(conv.channel(), "user", None)
        if user is None:
            return None
        since = timezone.now() - DEDUPE.get(reason, DEFAULT_DEDUPE)
        if Handover.objects.filter(conversation=conv, reason=reason, created_at__gte=since).exists():
            if reason in PAUSE_REASONS:
                pause(conv)
            return None
        h = Handover.objects.create(
            user=user, conversation=conv, reason=reason, summary=(summary or "")[:600],
            trigger_text=(trigger or "")[:1000], paused_ai=reason in PAUSE_REASONS,
        )
        if h.paused_ai:
            pause(conv)
        logger.info("Handover %s (%s) for conversation %s", h.pk, reason, conv.pk)
        if alert:
            queue_alert(h.pk)
        return h
    except Exception:
        logger.exception("Could not open a handover for conversation %s", getattr(conv, "pk", None))
        return None


def queue_alert(handover_id):
    from . import agent_alerts
    try:
        agent_alerts.send_handover_alert.delay(handover_id)
    except Exception:
        logger.warning("Celery unavailable, sending handover alert %s inline", handover_id)
        try:
            agent_alerts.send_handover_alert(handover_id)
        except Exception:
            logger.exception("Handover alert %s failed", handover_id)


def handovers_for_reply(latest_customer_text, ai_tag, reply_text, outcomes, started_at):
    out = []
    if ai_tag:
        out.append((ai_tag["reason"], ai_tag["summary"]))
    keyword = detect_reason(latest_customer_text)
    if keyword and keyword not in [r for r, _ in out]:
        out.append((keyword, ""))
    if not out and reply_admits_gap(reply_text):
        out.append(("cant_answer", ""))
    for o in outcomes or []:
        b = getattr(o, "booking", None)
        if o.ok and o.kind in ("BOOK", "RESCHEDULE") and b is not None and (o.kind == "RESCHEDULE" or b.created_at >= started_at):
            out.append(("visit_booked", ""))
            break
    return out
