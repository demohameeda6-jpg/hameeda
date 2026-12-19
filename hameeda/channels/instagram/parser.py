from ..base import InboundEvent
from ..store import ts_from_epoch


def parse_entry(entry, account):
    own = {account.ig_user_id, account.page_id}
    events = []
    for ev in entry.get("messaging", []) or []:
        sender = str((ev.get("sender") or {}).get("id", ""))
        recipient = str((ev.get("recipient") or {}).get("id", ""))
        ts = ts_from_epoch(ev.get("timestamp"), ms=True)
        msg = ev.get("message") or {}
        if msg:
            if msg.get("is_deleted"):
                continue
            if msg.get("is_echo") or sender in own:
                events.append(InboundEvent(kind="echo", account=account, recipient=recipient, text=msg.get("text") or "[attachment]",
                                           external_id=msg.get("mid", ""), timestamp=ts, raw=ev))
                continue
            text = msg.get("text") or ""
            answerable = bool(text)
            qr = (msg.get("quick_reply") or {}).get("payload")
            attachments = msg.get("attachments") or []
            if not text and attachments:
                kinds = sorted({a.get("type", "file") for a in attachments})
                if "story_mention" in kinds:
                    text = "[Customer mentioned your account in their Instagram story]"
                    answerable = True
                elif "share" in kinds or "ig_reel" in kinds:
                    text = "[shared a post]"
                else:
                    text = f"[{', '.join(kinds)}]"
            reply_story = (msg.get("reply_to") or {}).get("story")
            if reply_story and text:
                text = f"[Customer replied to your Instagram story] {text}"
            events.append(InboundEvent(kind="message", account=account, sender=sender, text=text, external_id=msg.get("mid", ""),
                                       timestamp=ts, answerable=answerable or bool(qr), payload=qr or "",
                                       media=[{"type": a.get("type"), "url": (a.get("payload") or {}).get("url")} for a in attachments],
                                       raw=ev))
        elif ev.get("postback"):
            pb = ev["postback"]
            events.append(InboundEvent(kind="message", account=account, sender=sender, text=pb.get("title") or pb.get("payload", ""),
                                       external_id=pb.get("mid", "") or f"pb:{sender}:{ev.get('timestamp')}", timestamp=ts,
                                       answerable=True, payload=pb.get("payload", ""), raw=ev))
        elif ev.get("reaction"):
            events.append(InboundEvent(kind="reaction", account=account, sender=sender, text=(ev["reaction"] or {}).get("emoji", ""),
                                       external_id=(ev["reaction"] or {}).get("mid", ""), timestamp=ts, answerable=False, raw=ev))
        elif ev.get("read"):
            events.append(InboundEvent(kind="read", account=account, sender=sender,
                                       external_id=(ev["read"] or {}).get("mid", ""), timestamp=ts, raw=ev))
        elif ev.get("referral"):
            ref = ev["referral"]
            events.append(InboundEvent(kind="referral", account=account, sender=sender,
                                       text=f"[came from {ref.get('source', 'a link')}: {ref.get('ref', '')}]", timestamp=ts,
                                       answerable=False, raw=ev))
    for change in entry.get("changes", []) or []:
        if change.get("field") in ("comments", "live_comments"):
            v = change.get("value") or {}
            frm = v.get("from") or {}
            if str(frm.get("id", "")) in own:
                continue
            events.append(InboundEvent(kind="comment", account=account, sender=str(frm.get("id", "")),
                                       profile_name=str(frm.get("username", ""))[:100], text=v.get("text", ""),
                                       external_id=v.get("id", ""), reply_to=str((v.get("media") or {}).get("id", "")),
                                       answerable=False, raw=v))
    return events
