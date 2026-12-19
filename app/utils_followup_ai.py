import json
import logging
import re
from datetime import datetime

from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE = "Hi! Just checking in - are you still interested? Happy to help with anything you need 🙂"

PROMPT = """You are the follow-up planner for a real-estate sales assistant that chats with leads on {platform}.
You are NOT talking to the customer right now. You read the finished conversation and decide whether a
follow-up message should be sent LATER, when to send it, and exactly what it should say.

Current local time: {now} ({tz}).
{window_rule}
Return ONLY one JSON object, no other text:
{{"followup": true or false, "send_at": "YYYY-MM-DD HH:MM", "message": "text"}}
send_at is LOCAL time ({tz}). When followup is false use "" for send_at and message.

FOLLOW UP (followup = true) when:
- The customer is interested but went quiet, or left a question / decision open.
- The customer asked to be contacted later, is busy, or said they will decide / come back later.
- A visit, call or appointment is confirmed: send a short REMINDER shortly BEFORE it
  (about 2-3 hours before; for an early-morning slot, the evening before). Never after it.

DO NOT follow up (followup = false) when:
- The customer declined, is not interested, said thanks / bye / stop, or the chat ended politely
  with nothing pending (for example the assistant already closed with "feel free to reach out anytime").
- The deal is done, or the chat is spam / off-topic.

WHEN (send_at):
- Honour any day/time the customer gave. Resolve words like "tomorrow", "5 PM", "next week"
  using the current local time above.
- Otherwise: hot / interested lead -> about 24 hours later; lukewarm lead -> 2 days later.
- It must be in the future, and between 09:00 and 21:00 local time unless the customer asked for another time.

MESSAGE (sent word-for-word to the customer at send_at):
- Write it as the assistant, speaking directly to the customer, so it makes sense AT send_at.
  Do not answer or continue the old chat. Do not repeat the assistant's last message.
- Never say you will "schedule a follow-up", "confirm later" or similar. It IS the follow-up.
- Mention the concrete thing discussed (property, area, visit time, budget).
- Same language and script the customer writes in.
- 1-2 short, friendly sentences, at most one emoji. Plain text only: no markdown, no ** or #, no placeholders like [name].

Examples of good messages:
- Reminder: "Hi! Just a reminder about your visit to the 1 BHK in Sector 66 today at 5 PM. See you there 🙂"
- Went quiet: "Hi! Did you get a chance to think about the 2 BHK we discussed? Happy to share more options within your budget."
"""


def _format_transcript(history):
    lines = []
    for m in history or []:
        who = "Customer" if m.get("role") == "user" else "Assistant"
        text = (m.get("content") or "").strip()
        if text:
            lines.append(f"{who}: {text}")
    return "\n".join(lines)


def _parse_send_at(value):
    value = value.strip() if isinstance(value, str) else ""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_default_timezone())
    return dt


def analyze_followup_need(history, platform="email", now=None, latest_send_at=None, user=None, booking_note=""):
    now = now or timezone.now()
    tz = timezone.get_default_timezone()
    now_local = timezone.localtime(now, tz)

    if latest_send_at:
        window_rule = (
            "IMPORTANT: this channel only accepts our message within 24 hours of the customer's last message.\n"
            f"send_at MUST NOT be later than {timezone.localtime(latest_send_at, tz).strftime('%Y-%m-%d %H:%M')}. "
            "If the ideal moment is later than that, use that limit and write a message that makes sense at "
            "that earlier time (a light check-in, not a reminder for a date that has not come yet).\n"
        )
    else:
        window_rule = ""

    system = PROMPT.format(
        platform={"instagram": "Instagram", "whatsapp": "WhatsApp"}.get(platform, "email"),
        now=now_local.strftime("%A, %Y-%m-%d %H:%M"),
        tz=str(tz),
        window_rule=window_rule,
    )
    if booking_note:
        system += (
            "\nBOOKED MEETING (confirmed in the system, this is fact, not just chat):\n" + booking_note +
            "\nA reminder shortly BEFORE this meeting is REQUIRED: followup must be true, send_at about 2-3 hours before it "
            "(for a meeting before 11:00, the evening before at about 19:00), never after the meeting starts. Mention the day, "
            "the time and the property. If the limit above forces an earlier time, write a light 'your visit is confirmed for ...' message.\n"
        )
    if user is not None:
        from .models import AgentSettings
        from .utils_ai import TONE_GUIDE, strip_old_signature
        agent = AgentSettings.objects.filter(user=user).first()
        if agent:
            system += (
                f"\nASSISTANT PROFILE (current settings; older messages in the chat may use an old name or style, ignore that):\n"
                f"- Name: {agent.agent_name}\n- Tone: {TONE_GUIDE.get(agent.tone, agent.tone)} Keep this tone in the customer's language.\n"
                + (f"- Personality: {agent.personality.strip()}\n" if (agent.personality or "").strip() else "")
                + ("- Emojis allowed.\n" if agent.emoji_support else "- Never use emojis.\n")
                + "- Write the message in the language and script the customer used in the chat (including romanized Hinglish etc.).\n"
                + (f"- Business guidelines: {agent.custom_instructions.strip()}\n" if (agent.custom_instructions or "").strip() else "")
            )
            history = [
                {**m, "content": strip_old_signature(m.get("content"), agent.signature)} if m.get("role") == "assistant" else m
                for m in history or []
            ]
    from hameeda.ai.router import RoutingContext, router
    from hameeda.ai.types import AllProvidersFailed, ChatRequest
    req = ChatRequest(
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": f"Conversation so far:\n\n{_format_transcript(history)}\n\nReturn the JSON now."}],
        task="followup", temperature=0, max_tokens=400, timeout_s=25,
    )
    try:
        content = router.chat(req, RoutingContext(user_id=getattr(user, "pk", None))).content
        match = re.search(r"\{.*\}", content or "", re.DOTALL)
        if not match:
            raise ValueError("No JSON found")
        parsed = json.loads(match.group())
    except (AllProvidersFailed, ValueError) as e:
        logger.warning("Follow-up AI unavailable or unparsable: %s", e)
        return {"followup": False}

    followup = parsed.get("followup")
    if isinstance(followup, str):
        followup = followup.strip().lower() == "true"
    if not followup:
        return {"followup": False}

    try:
        delay_hours = max(0.0, float(parsed.get("delay_hours", 24)))
    except (TypeError, ValueError):
        delay_hours = 24.0

    message = parsed.get("message")
    message = message.strip() if isinstance(message, str) else ""

    return {
        "followup": True,
        "send_at": _parse_send_at(parsed.get("send_at")),
        "delay_hours": delay_hours,
        "message": message or DEFAULT_MESSAGE,
    }