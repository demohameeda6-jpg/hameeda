import json
import re
from functools import lru_cache
from pathlib import Path

_CATALOG = Path(__file__).with_name("calculators_catalog.json")

COUNTRY_CURRENCY = {"in": "INR", "dxb": "AED"}
CURRENCIES = ["INR", "AED", "USD", "GBP", "EUR"]

_STOP = set(["a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "at", "is", "are", "was", "be", "it", "its", "my", "me", "i", "we", "you", "your", "our", "can", "could", "would", "should", "do", "does", "did", "how", "what", "which", "when", "where", "who", "why", "with", "about", "from", "this", "that", "these", "those", "there", "any", "some", "more", "much", "many", "please", "tell", "show", "need", "want", "help", "get", "have", "has", "am", "if", "then", "than", "into", "out", "up", "so", "as", "by", "not", "no", "yes", "ok", "okay", "hi", "hello", "hey", "thanks", "thank", "us", "them", "they", "he", "she", "him", "her", "his"])


@lru_cache(maxsize=1)
def _load():
    data = json.loads(_CATALOG.read_text(encoding="utf-8"))
    cats = {c["slug"]: dict(c) for c in data["categories"]}
    calcs = [dict(c) for c in data["calculators"]]
    for c in calcs:
        c["category"] = cats[c["cat"]]["name"]
    for slug, cat in cats.items():
        cat["count"] = sum(1 for c in calcs if c["cat"] == slug)
    return list(cats.values()), calcs


def categories():
    return _load()[0]


def get_category(slug):
    return next((c for c in categories() if c["slug"] == slug), None)


def all_calculators():
    return _load()[1]


def in_category(slug):
    return [c for c in all_calculators() if c["cat"] == slug]


def get_calculator(cat, slug):
    return next((c for c in all_calculators() if c["cat"] == cat and c["slug"] == slug), None)


def currency_for(country):
    return COUNTRY_CURRENCY.get(country, "INR")


def _base(country, site_url=None):
    if site_url is None:
        from django.conf import settings
        site_url = settings.SITE_URL
    return f"{site_url.rstrip('/')}/{country or 'in'}/calculators"


def hub_url(country="in", site_url=None):
    return _base(country, site_url) + "/"


def category_url(cat, country="in", site_url=None):
    return f"{_base(country, site_url)}/{cat}/"


def calculator_url(calc, country="in", site_url=None):
    return f"{_base(country, site_url)}/{calc['cat']}/{calc['slug']}/"


def _stem(w):
    for suf in ("ing", "ies", "es", "ed", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)] + ("y" if suf == "ies" else "")
            break
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


def _tokens(text):
    return [_stem(t) for t in re.findall(r"[a-z0-9%]+", (text or "").lower()) if len(t) >= 3 and t not in _STOP]


@lru_cache(maxsize=1)
def _index():
    idx = []
    for c in all_calculators():
        idx.append((c, set(_tokens(c["title"])), set(_tokens(c["kw"])), set(_tokens(c["summary"])), c["title"].lower(), set(_tokens(c["category"]))))
    return idx


_ALIASES = {
    "emi": "mortgage payment", "instalment": "mortgage payment", "installment": "mortgage payment",
    "stamp duty": "banded transfer tax", "registration": "closing costs", "gst": "closing costs",
    "roi": "rental yield", "yield": "rental yield", "brokerage": "agent commission",
    "eligibility": "borrowing power", "downpayment": "deposit savings plan", "down payment": "deposit savings plan",
    "overpay": "overpayment saving", "overpaying": "overpayment saving", "prepay": "overpayment saving", "prepayment": "overpayment saving",
    "sqft": "land area converter", "sq ft": "land area converter", "bigha": "land area converter", "gaj": "land area converter",
}


def find_calculators(text, limit=3, min_score=4):
    low = (text or "").lower()
    if not low.strip():
        return []
    extra = " ".join(v for k, v in _ALIASES.items() if re.search(r"\b" + re.escape(k) + r"\b", low))
    toks = set(_tokens(low + " " + extra))
    if not toks:
        return []
    scored = []
    for c, title_t, kw_t, sum_t, title_l, cat_t in _index():
        s = 0
        if title_l in low:
            s += 10
        s += 3 * len(toks & title_t) + 2 * len(toks & kw_t - title_t) + 1 * len(toks & sum_t - title_t - kw_t)
        if s >= min_score and len((toks & title_t) | (toks & kw_t)) >= 1:
            scored.append((s, c))
    scored.sort(key=lambda x: (-x[0], x[1]["title"]))
    if scored:
        top = scored[0][0]
        scored = [x for x in scored if x[0] >= top * 0.5]
    return [c for _s, c in scored[:limit]]


_ASKS_FOR_CALC = re.compile(r"calculat|\bemi\b|how much (?:will|would|can|do|is|does)|afford|work out|estimate|compare|break.?even|worth it|monthly (?:payment|cost)", re.IGNORECASE)


def chat_context(history, country="in", site_url=None):
    user_msgs = [str(m.get("content") or "") for m in (history or []) if m.get("role") == "user"]
    recent = " \n".join(user_msgs[-2:])
    latest = user_msgs[-1] if user_msgs else ""
    matches = find_calculators(latest) or (find_calculators(recent) if _ASKS_FOR_CALC.search(latest) else [])
    lines = []
    if matches:
        lines.append("Matching calculators for the customer's latest message (share the best one only if they are asking to calculate, compare or understand a cost):")
        for c in matches:
            lines.append(f"- {c['title']}: {c['summary']}\n  Link: {calculator_url(c, country, site_url)}")
    elif _ASKS_FOR_CALC.search(latest):
        lines.append("No single calculator matches closely. If a calculator would help, share the hub link instead:")
        lines.append(f"  Link: {hub_url(country, site_url)}")
    lines.append("All calculator sections (use one only when the customer's topic fits it):")
    for cat in categories():
        lines.append(f"- {cat['name']}: {category_url(cat['slug'], country, site_url)}")
    return "\n".join(lines)
