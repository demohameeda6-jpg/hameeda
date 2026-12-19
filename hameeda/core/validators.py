import re
from urllib.parse import urlparse

from django.core.exceptions import ValidationError

E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}$")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")

DEFAULT_CC = {"in": "91", "dxb": "971", "ae": "971"}


def normalize_phone(raw: str, country: str = "in") -> str:
    if not raw:
        return ""
    digits = re.sub(r"[^\d+]", "", str(raw))
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not digits.startswith("+"):
        digits = digits.lstrip("0")
        cc = DEFAULT_CC.get(country, "91")
        if len(digits) <= 10:
            digits = f"+{cc}{digits}"
        else:
            digits = "+" + digits
    return digits if E164_RE.match(digits) else ""


def wa_id_from_phone(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def clean_email(raw: str) -> str:
    value = (raw or "").strip().strip("<>").lower()
    return value if EMAIL_RE.match(value) else ""


def strip_controls(text: str) -> str:
    return CONTROL_RE.sub("", text or "")


def safe_text(text: str, max_len: int = 8000) -> str:
    return strip_controls(text).strip()[:max_len]


def validate_public_url(value: str):
    p = urlparse(value or "")
    if p.scheme not in ("https", "http") or not p.netloc:
        raise ValidationError("Enter a valid http(s) URL")
    if p.username or p.password:
        raise ValidationError("URLs with credentials are not allowed")
    host = (p.hostname or "").lower()
    if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
        raise ValidationError("Internal URLs are not allowed")
