import re
from dataclasses import dataclass

from ..inference_client import inference

SCRIPTS = (
    ("devanagari", re.compile(r"[\u0900-\u097F]"), "hi"),
    ("gurmukhi", re.compile(r"[\u0A00-\u0A7F]"), "pa"),
    ("arabic", re.compile(r"[\u0600-\u06FF\u0750-\u077F]"), "ar"),
    ("bengali", re.compile(r"[\u0980-\u09FF]"), "bn"),
    ("gujarati", re.compile(r"[\u0A80-\u0AFF]"), "gu"),
    ("tamil", re.compile(r"[\u0B80-\u0BFF]"), "ta"),
    ("telugu", re.compile(r"[\u0C00-\u0C7F]"), "te"),
    ("kannada", re.compile(r"[\u0C80-\u0CFF]"), "kn"),
    ("malayalam", re.compile(r"[\u0D00-\u0D7F]"), "ml"),
    ("cyrillic", re.compile(r"[\u0400-\u04FF]"), "ru"),
    ("cjk", re.compile(r"[\u4e00-\u9fff]"), "zh"),
)
HINGLISH = {"hai", "hain", "chahiye", "kya", "nahi", "nhi", "mujhe", "aap", "kitna", "kitne", "kaha", "kahan", "acha",
            "accha", "theek", "thik", "bhai", "ji", "karo", "kar", "dena", "batao", "bataye", "wala", "wali", "ghar",
            "makaan", "kiraya", "kiraye", "paisa", "lakh", "haan", "nahin", "kab", "kaise", "sakta", "sakte"}
ARABIZI = {"habibi", "yalla", "inshallah", "mashallah", "shukran", "ana", "enta", "inta", "fi", "3ndak", "7abibi", "kifak"}
URDU_MARKERS = re.compile(r"[ٹڈڑںےۓھ]")


@dataclass
class LanguageResult:
    code: str
    script: str
    confidence: float
    romanized: bool = False

    @property
    def label(self):
        names = {"en": "English", "hi": "Hindi", "pa": "Punjabi", "ar": "Arabic", "ur": "Urdu", "bn": "Bengali",
                 "gu": "Gujarati", "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "ru": "Russian",
                 "zh": "Chinese", "fr": "French", "es": "Spanish", "de": "German"}
        base = names.get(self.code, self.code)
        return f"{base} (romanized)" if self.romanized else base


def heuristic(text: str) -> LanguageResult:
    t = text or ""
    letters = [c for c in t if c.isalpha()]
    if not letters:
        return LanguageResult("und", "none", 0.0)
    for script, rx, code in SCRIPTS:
        n = len(rx.findall(t))
        if n / max(1, len(letters)) > 0.3:
            if script == "arabic" and URDU_MARKERS.search(t):
                return LanguageResult("ur", script, 0.85)
            return LanguageResult(code, script, min(0.95, 0.6 + n / max(1, len(letters)) * 0.4))
    words = re.findall(r"[a-z0-9']+", t.lower())
    if words:
        hin = sum(w in HINGLISH for w in words) / len(words)
        if hin >= 0.18:
            return LanguageResult("hi", "latin", min(0.9, 0.5 + hin), romanized=True)
        arz = sum(w in ARABIZI or bool(re.search(r"\d", w) and re.search(r"[a-z]", w)) for w in words) / len(words)
        if arz >= 0.3:
            return LanguageResult("ar", "latin", 0.6, romanized=True)
    return LanguageResult("en", "latin", 0.55)


def detect(text: str, min_chars: int = 12) -> LanguageResult:
    h = heuristic(text)
    if h.script != "latin" or len(text or "") < min_chars or h.romanized:
        return h
    preds = inference.langid([text])
    if preds:
        code, score = preds[0]
        code = code.replace("__label__", "").split("_")[0]
        if score >= 0.55:
            return LanguageResult(code, "latin", score)
    return h


def conversation_language(user_turns, previous: str = "") -> LanguageResult:
    recent = [t for t in user_turns[-4:] if t and len(t.split()) >= 3]
    if not recent:
        return LanguageResult(previous or "en", "latin", 0.4)
    votes = {}
    last = None
    for i, t in enumerate(recent):
        r = detect(t)
        weight = r.confidence * (1.0 + i * 0.5)
        key = (r.code, r.romanized, r.script)
        votes[key] = votes.get(key, 0.0) + weight
        last = r
    best = max(votes, key=votes.get)
    if last and (last.code, last.romanized, last.script) != best and last.confidence >= 0.8 and len(recent[-1].split()) >= 5:
        return last
    return LanguageResult(best[0], best[2], min(0.99, votes[best] / max(1.0, sum(votes.values()))), best[1])
