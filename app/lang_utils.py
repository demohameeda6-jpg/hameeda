import re
import unicodedata
from collections import Counter

_NOTE_LINE = re.compile(r"(?im)^\s*(?:\(Email subject:[^\n]*\)|\[Customer wrote again[^\]]*\]|\[Earlier in this conversation[^\]]*\])\s*$")
_URL = re.compile(r"https?://\S+|www\.\S+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")


def customer_text(text):
    t = _NOTE_LINE.sub("", text or "")
    t = _URL.sub(" ", t)
    t = _EMAIL.sub(" ", t)
    return t.strip()


def last_customer_text(history, max_messages=1):
    parts = []
    for m in reversed(list(history or [])):
        if m.get("role") == "user":
            parts.append(customer_text(m.get("content")))
            if len(parts) >= max_messages:
                break
    return "\n".join(reversed([p for p in parts if p]))


def detect_script(text):
    counts = Counter()
    for ch in text or "":
        if not ch.isalpha():
            continue
        try:
            word = unicodedata.name(ch).split()[0]
        except ValueError:
            continue
        counts["CJK" if word in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL") else word] += 1
    if not counts:
        return None
    script, n = counts.most_common(1)[0]
    if script == "LATIN" or n == 0:
        return None
    return {"CJK": "Chinese/Japanese/Korean"}.get(script, script.title())


_LATIN_HINTS = {
    "Hinglish (Hindi written in English letters)": {
        "hai", "hain", "nahi", "nahin", "kya", "kitna", "kitni", "kaise", "kahan", "kab", "mujhe", "mereko",
        "chahiye", "chahie", "aap", "aapka", "tum", "ghar", "flat", "bhai", "kar", "karna", "karo", "hoga",
        "ho", "me", "mein", "ka", "ki", "ke", "se", "ko", "bata", "batao", "dikhao", "dekhna", "accha",
        "theek", "thik", "haan", "han", "abhi", "lena", "dena", "wala", "wali", "sasta", "mehnga",
    },
    "Spanish": {"hola", "quiero", "tengo", "casa", "cuanto", "cuánto", "precio", "busco", "necesito", "una", "el", "los", "las", "por", "favor", "gracias", "para", "con", "donde", "dónde", "que", "qué", "estoy"},
    "French": {"bonjour", "je", "suis", "cherche", "appartement", "combien", "vous", "merci", "avec", "pour", "est", "une", "des", "les", "salut", "voudrais", "prix", "maison"},
    "German": {"hallo", "ich", "suche", "wohnung", "haus", "wie", "viel", "kostet", "danke", "bitte", "und", "mit", "für", "nicht", "habe", "möchte", "ist"},
    "Portuguese": {"olá", "ola", "quero", "preciso", "casa", "apartamento", "quanto", "custa", "obrigado", "obrigada", "você", "voce", "com", "para", "não", "nao", "estou"},
    "Italian": {"ciao", "buongiorno", "cerco", "vorrei", "appartamento", "quanto", "costa", "grazie", "per", "con", "sono", "una", "casa", "prezzo"},
    "Indonesian/Malay": {"saya", "mau", "cari", "rumah", "berapa", "harga", "terima", "kasih", "apakah", "ada", "yang", "dengan", "untuk", "tidak"},
    "Turkish": {"merhaba", "ev", "daire", "kaç", "fiyat", "teşekkürler", "istiyorum", "arıyorum", "var", "mı", "mi", "bir"},
    "Roman Urdu": {"hai", "nahi", "kya", "kitna", "mujhe", "chahiye", "aap", "ghar", "kiraya", "jaldi", "shukriya", "janab", "plot"},
}
_ENGLISH = {"the", "is", "are", "you", "and", "for", "with", "what", "how", "much", "price", "can", "have", "need",
            "looking", "want", "please", "thanks", "thank", "hello", "hi", "any", "this", "that", "me", "in", "on", "of", "to", "a", "i"}


def detect_latin_language(text):
    if detect_script(text):
        return None
    words = re.findall(r"[^\W\d_]+", (text or "").lower())
    if not words:
        return None
    english = sum(1 for w in words if w in _ENGLISH)
    best, best_hits = None, 0
    for lang, vocab in _LATIN_HINTS.items():
        hits = sum(1 for w in words if w in vocab and w not in _ENGLISH)
        if hits > best_hits:
            best, best_hits = lang, hits
    need = 1 if len(words) <= 3 else 2
    if best and best_hits >= need and best_hits >= english:
        return best
    return None


def language_hint(text):
    script = detect_script(text)
    if script:
        return (f"Detected: the customer's latest message is written in {script} script. "
                f"Your reply MUST be written in that same language and script, not in English or Latin letters.")
    guess = detect_latin_language(text)
    if guess:
        return (f"Detected: the customer's latest message looks like {guess}. "
                f"Reply in that same language and letters (check the message yourself; if it is really English, reply in English).")
    return ""


def reply_matches_script(reply, script):
    if not script:
        return True
    return detect_script(reply) == script