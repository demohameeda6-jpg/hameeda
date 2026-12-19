import html
import re


def plain_text(text):
    if not text:
        return ""
    t = html.unescape(str(text)).replace("\r\n", "\n").replace("\r", "\n")

    t = re.sub(r"```[a-zA-Z0-9_+-]*\n?(.*?)```", r"\1", t, flags=re.DOTALL)
    t = re.sub(r"\\([*_`#\[\]()>~|{}])", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?[^)]*\)", r"\1", t)

    def _link(m):
        label, url = m.group(1).strip(), m.group(2).strip()
        if not label or label == url or url in label:
            return url
        return f"{label}: {url}"

    t = re.sub(r"\[([^\]\n]+)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)", _link, t)
    t = re.sub(r"(?m)^[ ]{0,3}#{1,6}[ \t]*", "", t)
    t = re.sub(r"(?m)^[ ]{0,3}>[ ]?", "", t)
    t = re.sub(r"(?m)^[ \t]*([-*_])([ \t]*\1){2,}[ \t]*$", "", t)
    t = re.sub(r"(?m)^([ \t]*)[-*+•][ \t]+", r"\1• ", t)
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t, flags=re.DOTALL)
    t = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"\1", t)
    t = re.sub(r"(?<![\w_])_(?!\s)([^_\n]+?)(?<!\s)_(?![\w_])", r"\1", t)
    t = re.sub(r"`([^`\n]+)`", r"\1", t)
    t = re.sub(r"~~(.+?)~~", r"\1", t)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"\{\{.*?\}\}", "", t)
    t = re.sub(r"\{\s*\}", "", t)

    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"(?<=\S)[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


_CLOSER = re.compile(
    r"^\W*(?:(?:warm(?:est)?|best|kind(?:est)?|many|with)\s+)?"
    r"(?:regards|wishes|thanks|thank you|sincerely|cheers|yours\s+(?:truly|sincerely|faithfully))\W*$",
    re.IGNORECASE,
)


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def strip_old_signature(text, signature=""):
    if not text:
        return ""
    original = str(text).rstrip()
    t = original
    sig_n = _norm(signature)

    if sig_n:
        lines = t.split("\n")
        for k in range(1, min(len(lines), (signature or "").count("\n") + 4) + 1):
            if _norm("\n".join(lines[-k:])) == sig_n and len(lines) > k:
                t = "\n".join(lines[:-k]).rstrip()
                break

    blocks = re.split(r"\n\s*\n", t)
    last = [ln.strip() for ln in blocks[-1].split("\n") if ln.strip()]
    if len(blocks) == 1 and len(last) > 1:
        for i, ln in enumerate(last):
            if _CLOSER.match(ln) and len(last) - i <= 3 and all(len(x) <= 80 for x in last[i:]):
                head = "\n".join(last[:i]).strip()
                if head and (ln.endswith(",") or len(last) - i >= 2):
                    t = head
                break
    elif len(blocks) > 1 and 1 <= len(last) <= 3 and all(len(x) <= 80 for x in last):
        if _CLOSER.match(last[0]) and (last[0].endswith(",") or len(last) >= 2):
            t = "\n\n".join(blocks[:-1]).rstrip()

    return t or original


_WROTE_END = re.compile(
    r"(?:wrote|a écrit|escribió|schrieb|escreveu|ha scritto|написал(?:а)?|लिखा|कहा|كتب|كتبت|写道|寫道|書きました|"
    r"작성|yazdı|schreef|skrev|napisał(?:a)?|έγραψε|כתב|เขียน)\s*[:：]\s*$", re.IGNORECASE)


def _cut_attribution(text):
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not _WROTE_END.search(line.strip()):
            continue
        has_marker = bool(re.search(r"[\d@<]", line))
        start = i
        if not has_marker and len(line.strip()) <= 24 and i > 0 and re.search(r"[\d@<]", lines[i - 1]):
            start, has_marker = i - 1, True
        if not has_marker:
            nxt = next((l for l in lines[i + 1:] if l.strip()), "")
            has_marker = nxt.lstrip().startswith(">")
        if has_marker:
            return "\n".join(lines[:start])
    return text


_QUOTE_CUTS = (
    re.compile(r"(?is)\n[ \t]*-{2,}\s*(?:Original Message|Forwarded message)\s*-{2,}.*$"),
    re.compile(r"(?is)\n[ \t]*From:[^\n]+\n[ \t]*(?:Sent|Date):.*$"),
    re.compile(r"(?m)\n-- ?\n.*$", re.DOTALL),
)


def strip_quoted_reply(text):
    if not text:
        return ""
    original = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    t = _cut_attribution("\n" + original)
    for rx in _QUOTE_CUTS:
        t = rx.sub("", t)
    t = "\n".join(ln for ln in t.split("\n") if not ln.lstrip().startswith(">"))
    t = re.sub(r"(?im)^[ \t]*Sent from my [^\n]*$", "", t)
    t = re.sub(r"(?im)^[ \t]*Get Outlook for [^\n]*$", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t or original