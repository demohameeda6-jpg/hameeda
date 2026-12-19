import logging
import re
import threading
from functools import lru_cache

from django.conf import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
DEVANAGARI = re.compile(r"[\u0900-\u097F\u0A00-\u0A7F]")
ARABIC = re.compile(r"[\u0600-\u06FF]")
CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")


@lru_cache(maxsize=4)
def _tokenizer(name: str):
    try:
        from tokenizers import Tokenizer
    except ImportError:
        return None
    try:
        path = getattr(settings, "AI_TOKENIZER_PATH", "")
        return Tokenizer.from_file(path) if path else Tokenizer.from_pretrained(name)
    except Exception:
        logger.info("tokenizer %s unavailable, using estimates", name)
        return None


def estimate(text: str) -> int:
    if not text:
        return 0
    name = getattr(settings, "AI_TOKENIZER", "")
    tok = _tokenizer(name) if name else None
    if tok is not None:
        with _lock:
            return len(tok.encode(text).ids)
    n = len(text)
    heavy = len(DEVANAGARI.findall(text)) + len(ARABIC.findall(text))
    cjk = len(CJK.findall(text))
    light = n - heavy - cjk
    return int(light / 3.6 + heavy / 1.6 + cjk / 1.1) + 1


def messages_tokens(messages) -> int:
    total = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        total += estimate(content or "") + 6
        if m.get("tool_calls"):
            total += estimate(str(m["tool_calls"]))
    return total + 4


def truncate_to(text: str, max_tokens: int) -> str:
    if estimate(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate(text[:mid]) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    cut = text[:lo]
    space = cut.rfind(" ")
    return (cut[:space] if space > lo * 0.8 else cut).rstrip() + "…"
