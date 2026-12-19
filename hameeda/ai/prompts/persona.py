import logging
import re

from app import handover as ho
from app.text_clean import plain_text, strip_old_signature

logger = logging.getLogger(__name__)

SIGNATURE_PLATFORMS = ("email", "instagram", "whatsapp", None)
PLACEHOLDER_NAMES = {"", "your property assistant", "hameeda ai"}
DEFAULT_SIGNATURE = "warm regards, your property assistant"

CHANNEL_STYLE = {
    "email": "an email. A short greeting line is fine on the first reply only. No subject line, no sign-off.",
    "instagram": "an Instagram DM. Very short, casual and conversational. No greeting after the first message.",
    "whatsapp": "a WhatsApp message. Very short, casual and conversational. No greeting after the first message.",
}

TONE_GUIDE = {
    "professional": "Professional: polite, precise and businesslike. Complete sentences, no slang, at most one emoji.",
    "friendly": "Friendly: warm, approachable and conversational, like a helpful local agent who likes people.",
    "casual": "Casual: relaxed and informal, short sentences, light humour is fine.",
    "empathetic": "Empathetic: acknowledge the customer's situation in one short phrase before helping. Patient, never pushy.",
    "enthusiastic": "Enthusiastic: upbeat, shows real excitement about good matches. Genuine, no hype.",
    "luxury": "Luxury concierge: polished, refined and unhurried. Elegant wording, never pushy.",
    "persuasive": "Sales-focused: confident and helpful. Show why a property fits THIS customer and guide gently to a visit. Never invent urgency.",
    "direct": "Direct: brief and to the point. Answer first, minimal pleasantries.",
}

LENGTHS = {
    "concise": ("3-5 sentences maximum", 450),
    "balanced": ("4-6 sentences", 700),
    "detailed": ("6-9 sentences with helpful detail", 1100),
}

GREETING_RE = re.compile(r"^\s*(hi+|hello|hey|hiya|namaste|namaskar|greetings|good (morning|afternoon|evening))"
                         r"(\s+(there|all|sir|madam|ma'am|ji|[A-Za-z][\w']{0,20}( ji)?))?\s*[!.,]+\s*", re.IGNORECASE)


def real_name(agent) -> str:
    name = (getattr(agent, "agent_name", "") or "").strip()
    return "" if name.lower() in PLACEHOLDER_NAMES else name


def assistant_name(agent) -> str:
    return real_name(agent) or "Hameeda"


def intro_line(agent, user) -> str:
    who = ho.office_person(agent, user)
    office = f"{who}'s office" if who else "this property office"
    return f"Hi, I'm {assistant_name(agent)}, the assistant for {office}."


def with_intro(text: str, intro: str, name: str) -> str:
    head = text[:220].lower()
    if name.lower() in head and "assistant" in head:
        return text
    body = GREETING_RE.sub("", text, count=1).lstrip() or text
    return f"{intro}\n{body[:1].upper() + body[1:]}"


def effective_signature(agent) -> str:
    sig = plain_text(getattr(agent, "signature", "") or "")
    if " ".join(sig.lower().split()) == DEFAULT_SIGNATURE:
        name = real_name(agent)
        return f"Warm regards,\n{name}" if name else ""
    return sig


def corrections_block(user) -> str:
    try:
        from app.models import ReplyCorrection
        rows = list(ReplyCorrection.objects.filter(user=user, active=True).order_by("-created_at")[:25])
    except Exception:
        logger.exception("corrections unavailable")
        return ""
    if not rows:
        return ""
    lines = []
    for c in rows:
        item = f'- You once said: "{" ".join(c.original_text.split())[:240]}". That was WRONG, never say it again.'
        if c.corrected_text.strip():
            item += f' Correct information: "{" ".join(c.corrected_text.split())[:300]}".'
        if c.rule.strip():
            item += f" Rule from the agent: {' '.join(c.rule.split())[:300]}"
        lines.append(item)
    return "CORRECTIONS FROM THE AGENT (override the inventory text if they conflict):\n" + "\n".join(lines)


def clean_history(history, agent):
    out = []
    for m in history or []:
        role = m.get("role")
        content = str(m.get("content") or "").strip()
        if role == "assistant":
            content = strip_old_signature(content, getattr(agent, "signature", ""))
        if role not in ("user", "assistant") or not content:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + content
        else:
            out.append({"role": role, "content": content})
    return out


def finalize(content: str, agent, platform, first_reply: bool, intro: str = "") -> str:
    text = strip_old_signature(plain_text(content), getattr(agent, "signature", ""))
    if not text:
        return ""
    if first_reply and intro:
        text = with_intro(text, intro, assistant_name(agent))
    signature = effective_signature(agent)
    if first_reply and signature and platform in SIGNATURE_PLATFORMS:
        text = f"{text}\n\n{signature}"
    return text
