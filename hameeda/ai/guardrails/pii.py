import re

from ..inference_client import inference

PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?!\d)"),
    "aadhaar": re.compile(r"(?<!\d)[2-9]\d{3}\s?\d{4}\s?\d{4}(?!\d)"),
    "pan": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "emirates_id": re.compile(r"\b784-?\d{4}-?\d{7}-?\d\b"),
    "card": re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"),
    "iban": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
}
SENSITIVE = ("aadhaar", "pan", "emirates_id", "card", "iban")


def luhn_ok(digits: str) -> bool:
    d = [int(c) for c in re.sub(r"\D", "", digits)]
    if len(d) < 13:
        return False
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def find(text: str, use_model: bool = False):
    found = []
    for kind, rx in PATTERNS.items():
        for m in rx.finditer(text or ""):
            if kind == "card" and not luhn_ok(m.group(0)):
                continue
            found.append({"type": kind, "start": m.start(), "end": m.end(), "text": m.group(0)})
    if use_model:
        ents = inference.pii(text) or []
        for e in ents:
            if e.get("type") in ("PER", "PERSON", "LOC", "ADDRESS"):
                found.append({"type": e["type"].lower(), "start": e["start"], "end": e["end"], "text": text[e["start"]:e["end"]]})
    return found


def redact(text: str, kinds=None, use_model: bool = False) -> str:
    spans = sorted(find(text, use_model), key=lambda s: -s["start"])
    out = text
    for s in spans:
        if kinds and s["type"] not in kinds:
            continue
        out = out[:s["start"]] + f"[{s['type']}]" + out[s["end"]:]
    return out


def has_sensitive(text: str) -> list:
    return sorted({s["type"] for s in find(text) if s["type"] in SENSITIVE})
