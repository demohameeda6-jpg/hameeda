from .. import tokens

SYSTEM_NOTE_PREFIXES = ("[Customer wrote again", "[Earlier in this conversation", "(Email subject:")


def pack(history, budget_tokens: int, summary: str = "", min_recent: int = 6):
    turns = [m for m in history if m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip()]
    if not turns:
        return []
    kept = []
    used = 0
    for i, m in enumerate(reversed(turns)):
        cost = tokens.estimate(m["content"]) + 6
        if used + cost > budget_tokens and i >= min_recent:
            break
        if used + cost > budget_tokens:
            m = {"role": m["role"], "content": tokens.truncate_to(m["content"], max(60, budget_tokens - used - 6))}
            cost = tokens.estimate(m["content"]) + 6
        kept.append(m)
        used += cost
    kept.reverse()
    dropped = len(turns) - len(kept)
    if summary and dropped > 0:
        note = f"[Summary of the earlier part of this conversation, written by the system: {summary.strip()}]"
        if kept and kept[0]["role"] == "user":
            kept[0] = {"role": "user", "content": note + "\n" + kept[0]["content"]}
        else:
            kept.insert(0, {"role": "user", "content": note})
    while kept and kept[0]["role"] == "assistant":
        kept.pop(0)
    return kept


def wrap_customer(history):
    out = []
    for m in history:
        if m["role"] == "user":
            content = m["content"]
            notes = []
            body_lines = []
            for line in content.splitlines():
                if line.startswith(SYSTEM_NOTE_PREFIXES):
                    notes.append(line)
                else:
                    body_lines.append(line)
            body = "\n".join(body_lines).strip()
            wrapped = ("\n".join(notes) + "\n" if notes else "") + f"<customer_message>\n{body}\n</customer_message>"
            out.append({"role": "user", "content": wrapped})
        else:
            out.append(m)
    return out
