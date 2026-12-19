import hashlib
import json
import logging
import random
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

from ..guardrails import output_guard, pii

logger = logging.getLogger(__name__)

SYSTEM = ("You are a warm, precise real-estate assistant for an Indian or UAE property agent. Answer the latest customer message "
          "first, use only facts from the chat, never negotiate, ask at most one question, plain text.")
POSITIVE_FOLLOWUP_WINDOW = timedelta(hours=48)
MAX_TURNS = 12


@dataclass
class Stats:
    conversations: int = 0
    sft: int = 0
    dpo: int = 0
    skipped: dict = field(default_factory=dict)

    def skip(self, why):
        self.skipped[why] = self.skipped.get(why, 0) + 1


def scrub(text: str) -> str:
    text = pii.redact(text or "", kinds={"phone", "email", "aadhaar", "pan", "emirates_id", "card", "iban"})
    return " ".join(text.split()) if "\n" not in text else "\n".join(" ".join(l.split()) for l in text.splitlines())


def _turns(conv):
    rows = list(conv.message_qs().order_by("timestamp", "id")[:400])
    turns = []
    agent_texts = {(m.body or "").strip() for m in rows if m.sender == "agent"}
    for m in rows:
        if m.sender == "agent" and m.body:
            turns.append(("assistant", m.body, m))
        elif m.sender == "owner" and m.reply_body:
            turns.append(("owner", m.reply_body, m))
        elif m.body and m.sender not in ("agent", "owner"):
            turns.append(("user", m.body, m))
            legacy_reply = (m.reply_body or "").strip()
            if legacy_reply and legacy_reply not in agent_texts:
                turns.append(("assistant", legacy_reply, m))
    return turns


def _good_reply(turns, i):
    role, text, row = turns[i]
    if role != "assistant" or len(text) < 8:
        return False, "not_assistant"
    v = output_guard.check(text, [], None, 2000)
    if v.must_regenerate or v.repaired:
        return False, "failed_guard"
    nxt = next((t for t in turns[i + 1:] if t[0] in ("user", "owner")), None)
    if nxt is None:
        return False, "no_reaction"
    if nxt[0] == "owner":
        return False, "agent_had_to_step_in"
    if nxt[2].pk == row.pk or nxt[2].timestamp - row.timestamp > POSITIVE_FOLLOWUP_WINDOW:
        return False, "customer_went_quiet"
    low = nxt[1].lower()
    if any(w in low for w in ("wrong", "not what i asked", "useless", "galat", "stop")):
        return False, "negative_reaction"
    return True, ""


def _messages(turns, upto):
    window = [t for t in turns[:upto] if t[0] in ("user", "assistant", "owner")][-MAX_TURNS:]
    msgs = [{"role": "system", "content": SYSTEM}]
    for role, text, _ in window:
        r = "assistant" if role in ("assistant", "owner") else "user"
        if msgs[-1]["role"] == r and r != "system":
            msgs[-1]["content"] += "\n" + scrub(text)
        else:
            msgs.append({"role": r, "content": scrub(text)})
    while len(msgs) > 1 and msgs[1]["role"] == "assistant":
        msgs.pop(1)
    return msgs


def build(owner_ids=None, since_days=180, max_examples=50000, seed=7):
    from app.models import Conversation, ReplyCorrection
    from django.db.models import Q
    stats = Stats()
    sft, dpo = [], []
    since = timezone.now() - timedelta(days=since_days)
    qs = Conversation.objects.filter(created_at__gte=since)
    if owner_ids:
        qs = qs.filter(Q(whatsapp_channel__user_id__in=owner_ids) | Q(instagram_channel__user_id__in=owner_ids)
                       | Q(email_channel__user_id__in=owner_ids))
    seen = set()
    for conv in qs.iterator(chunk_size=200):
        stats.conversations += 1
        from hameeda.ai.models import CustomerProfile
        if CustomerProfile.objects.filter(conversation=conv, opted_out=True).exists():
            stats.skip("opted_out")
            continue
        turns = _turns(conv)
        for i in range(len(turns)):
            if turns[i][0] == "owner":
                msgs = _messages(turns, i)
                if len(msgs) >= 2 and msgs[-1]["role"] == "user":
                    sft.append({"messages": msgs + [{"role": "assistant", "content": scrub(turns[i][1])}], "source": "agent_reply"})
                continue
            ok, why = _good_reply(turns, i)
            if not ok:
                if turns[i][0] == "assistant":
                    stats.skip(why)
                continue
            msgs = _messages(turns, i)
            if len(msgs) < 2 or msgs[-1]["role"] != "user":
                stats.skip("bad_context")
                continue
            key = hashlib.sha256(json.dumps(msgs[-3:]).encode()).hexdigest()
            if key in seen:
                stats.skip("duplicate")
                continue
            seen.add(key)
            sft.append({"messages": msgs + [{"role": "assistant", "content": scrub(turns[i][1])}], "source": "ai_reply"})
        if len(sft) >= max_examples:
            break
    corr = ReplyCorrection.objects.exclude(corrected_text="")
    if owner_ids:
        corr = corr.filter(user_id__in=owner_ids)
    for c in corr.select_related("conversation").iterator():
        prompt = [{"role": "system", "content": SYSTEM}]
        if c.conversation_id:
            turns = _turns(c.conversation)
            idx = next((k for k, t in enumerate(turns) if t[0] == "assistant" and t[1].strip() == c.original_text.strip()), None)
            if idx is not None:
                prompt = _messages(turns, idx)
        if len(prompt) < 2:
            stats.skip("correction_without_context")
            continue
        dpo.append({"prompt": prompt, "chosen": scrub(c.corrected_text), "rejected": scrub(c.original_text),
                    "rule": scrub(c.rule)})
    random.Random(seed).shuffle(sft)
    stats.sft, stats.dpo = len(sft), len(dpo)
    return sft[:max_examples], dpo, stats


def write(out_dir, sft, dpo, eval_fraction=0.05):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n_eval = max(1, int(len(sft) * eval_fraction)) if len(sft) > 20 else 0
    files = {"sft_train.jsonl": sft[n_eval:], "sft_eval.jsonl": sft[:n_eval], "dpo.jsonl": dpo}
    for name, rows in files.items():
        with open(out / name, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    manifest = {"created": timezone.now().isoformat(), "counts": {k: len(v) for k, v in files.items()},
                "pii_redacted": True, "system_prompt": SYSTEM}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
