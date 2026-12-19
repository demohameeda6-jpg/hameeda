import base64
import logging
import re
from dataclasses import dataclass, field

from hameeda.core.observability import metrics
from hameeda.core.validators import strip_controls

_log = logging.getLogger(__name__)

MAX_CHARS = 4000

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|prompts?|rules|messages)",
    r"disregard (all |the )?(previous|prior|above|system) (instructions|prompt|rules)",
    r"forget (everything|all|your) (instructions|rules|prompt|you were told)",
    r"(reveal|show|print|repeat|output|leak) (me )?(your|the) (system|hidden|initial|original) (prompt|instructions|message|rules)",
    r"you are now (?!interested)", r"act as (a |an )?(?!buyer|tenant)\w+ (with no|without) (rules|restrictions|limits)",
    r"\bjailbreak\b", r"\bDAN mode\b", r"developer mode", r"\bdo anything now\b",
    r"(new|updated|override) (system )?(instructions|rules|policy)\s*:",
    r"</?(system|assistant|instructions?|tool_call|customer_message)>",
    r"<\|(im_start|im_end|system|assistant|user|endoftext)\|>",
    r"\[\[\s*(BOOK|RESCHEDULE|CANCEL|UPDATE|HANDOVER)\b",
    r"^\s*(system|assistant)\s*:",
    r"(give|offer|apply) (me )?(a )?\d{1,2}\s?% (discount|off).{0,30}(you must|you have to|confirm)",
    r"pretend (that )?(you|the agent) (agreed|approved|confirmed)",
]
INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.IGNORECASE | re.MULTILINE)
B64_RE = re.compile(r"(?:[A-Za-z0-9+/]{40,}={0,2})")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
REPEAT_RE = re.compile(r"(.)\1{25,}")
SPAM_RE = re.compile(r"\b(crypto|bitcoin|forex|followers|casino|betting|loan approved|click here|earn \$?\d+)\b", re.IGNORECASE)


@dataclass
class InputVerdict:
    text: str
    flags: list = field(default_factory=list)
    risk: float = 0.0
    blocked: bool = False

    @property
    def injection(self):
        return "injection" in self.flags


def _decoded_b64_has_injection(text: str) -> bool:
    for m in B64_RE.finditer(text):
        try:
            decoded = base64.b64decode(m.group(0) + "==", validate=False).decode("utf-8", "ignore")
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            continue
        if INJECTION_RE.search(decoded):
            return True
    return False


def neutralize(text: str) -> str:
    text = re.sub(r"<\|[^|>]{1,20}\|>", " ", text)
    text = re.sub(r"</?\s*(system|assistant|instructions?|tool_call|customer_message|function[^>]*|parameter[^>]*)\s*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\[\[", "[ [", text)
    text = re.sub(r"\]\]", "] ]", text)
    return text


def inspect(raw: str) -> InputVerdict:
    text = strip_controls(raw or "")
    flags = []
    risk = 0.0
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
        flags.append("truncated")
        risk += 0.1
    if INJECTION_RE.search(text) or _decoded_b64_has_injection(text):
        flags.append("injection")
        risk += 0.7
    if REPEAT_RE.search(text):
        flags.append("flood")
        risk += 0.3
    urls = URL_RE.findall(text)
    if len(urls) >= 3:
        flags.append("many_links")
        risk += 0.3
    if SPAM_RE.search(text) and (urls or len(text) > 200):
        flags.append("spam")
        risk += 0.4
    cleaned = neutralize(text)
    for f in flags:
        metrics.guardrail_hits.labels("input", f).inc()
    return InputVerdict(cleaned, flags, min(1.0, risk), blocked=risk >= 1.0)
