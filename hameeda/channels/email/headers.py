import re

LOOP_HEADER = "X-Hameeda-Origin"

BLOCKED_SENDER_WORDS = ("no-reply", "noreply", "no_reply", "donotreply", "do-not-reply", "do_not_reply",
                        "mailer-daemon", "postmaster", "bounce", "automated", "notification", "notifications")
BLOCKED_DOMAINS = ("@amazon.", "@flipkart.", "@bigrock.", "@google.", "@facebook.", "@instagram.", "@zoho.",
                   "@mailchimp.", "@sendgrid.", "@linkedin.", "@twitter.", "@x.com", "@github.", "@paypal.")
BLOCKED_SUBJECTS = ("delivery status notification", "mail delivery failed", "undelivered mail", "auto reply",
                    "automatic reply", "out of office", "autoreply", "returned mail", "undeliverable", "vacation")


def is_automated(headers: dict) -> bool:
    h = {k.lower(): (v or "") for k, v in headers.items()}
    if h.get("auto-submitted", "no").lower() not in ("", "no"):
        return True
    if h.get("precedence", "").lower() in ("bulk", "list", "junk", "auto_reply"):
        return True
    if any(k in h for k in ("list-id", "list-unsubscribe", "x-autoreply", "x-autorespond", "x-auto-response-suppress", "feedback-id")):
        return True
    if LOOP_HEADER.lower() in h:
        return True
    if re.search(r"(?i)\b(auto|vacation|out of office)\b", h.get("x-autoreply", "") + h.get("x-mailer", "")):
        return True
    return False


def should_reply(sender: str, subject: str, body: str, own_email: str = "", automated: bool = False) -> bool:
    s = (sender or "").lower()
    if not s or "@" not in s or automated:
        return False
    if own_email and s == own_email.lower():
        return False
    if any(w in s for w in BLOCKED_SENDER_WORDS) or any(d in s for d in BLOCKED_DOMAINS):
        return False
    if subject and any(w in subject.lower() for w in BLOCKED_SUBJECTS):
        return False
    text = (body or "").strip() or ("" if (subject or "").startswith("(no subject)") else (subject or "").strip())
    return len(text) >= 2
