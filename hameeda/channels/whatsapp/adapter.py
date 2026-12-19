import json
import logging
from datetime import timedelta

from django.utils import timezone

from hameeda.core.http import UpstreamError

from ..base import ChannelAdapter, SendResult, classify_graph_error
from . import client as wa

logger = logging.getLogger(__name__)

SERVICE_WINDOW = timedelta(hours=24)


class WhatsAppAdapter(ChannelAdapter):
    name = "whatsapp"
    rate_per_sec = 20.0
    burst = 40
    max_text = 4000

    def account_for(self, outbound):
        from app.models import WhatsAppChannel
        return WhatsAppChannel.objects.filter(phone_number_id=outbound.account_ref, active=True).first()

    def last_inbound_at(self, conversation):
        row = (conversation.wa_messages.exclude(sender__in=("agent", "owner")).exclude(body="")
               .order_by("-timestamp").values_list("timestamp", flat=True).first())
        return row

    def can_send_freeform(self, conversation, human=False) -> bool:
        last = self.last_inbound_at(conversation)
        return bool(last and timezone.now() - last < SERVICE_WINDOW - timedelta(minutes=2))

    def _post_message(self, account, body):
        try:
            resp = wa.call("POST", f"{account.phone_number_id}/messages", account, json=body, idempotent=False)
            data = resp.json()
        except UpstreamError as exc:
            try:
                payload = json.loads(exc.body or "{}")
            except ValueError:
                payload = {}
            return classify_graph_error(exc.status or 0, payload)
        msgs = data.get("messages") or []
        return SendResult(True, external_id=(msgs[0].get("id", "") if msgs else ""))

    def send(self, outbound) -> SendResult:
        account = self.account_for(outbound)
        if account is None:
            return SendResult(False, error="WhatsApp number disconnected", retryable=False, permanent=True)
        p = outbound.payload or {}
        base = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": outbound.recipient}
        if p.get("reply_to"):
            base["context"] = {"message_id": p["reply_to"]}
        if outbound.kind == "template":
            body = {**base, "type": "template", "template": {
                "name": p["template"], "language": {"code": p.get("language", "en")},
                "components": p.get("components", [])}}
        elif outbound.kind == "interactive":
            body = {**base, "type": "interactive", "interactive": p["interactive"]}
        elif outbound.kind == "media":
            mtype = p.get("media_type", "image")
            body = {**base, "type": mtype, mtype: {"link": p["link"], **({"caption": p["caption"]} if p.get("caption") else {})}}
        else:
            text = (p.get("text") or "")[: self.max_text]
            body = {**base, "type": "text", "text": {"preview_url": "http" in text, "body": text}}
        return self._post_message(account, body)

    def mark_read(self, account, wamid, typing=True):
        body = {"messaging_product": "whatsapp", "status": "read", "message_id": wamid}
        if typing:
            body["typing_indicator"] = {"type": "text"}
        try:
            wa.call("POST", f"{account.phone_number_id}/messages", account, json=body, retry=False, timeout=(2, 5))
        except UpstreamError:
            logger.debug("mark_read failed for %s", wamid)

    def before_reply(self, conversation, inbound_row):
        account = conversation.whatsapp_channel
        if account and inbound_row is not None and inbound_row.external_id:
            self.mark_read(account, inbound_row.external_id, typing=True)

    def buttons(self, body_text, options, header=None, footer=None):
        rows = [{"type": "reply", "reply": {"id": o["id"][:256], "title": o["title"][:20]}} for o in options[:3]]
        inter = {"type": "button", "body": {"text": body_text[:1024]}, "action": {"buttons": rows}}
        if header:
            inter["header"] = {"type": "text", "text": header[:60]}
        if footer:
            inter["footer"] = {"text": footer[:60]}
        return inter

    def list_message(self, body_text, button_label, sections):
        return {"type": "list", "body": {"text": body_text[:4096]},
                "action": {"button": button_label[:20], "sections": [
                    {"title": s["title"][:24], "rows": [{"id": r["id"][:200], "title": r["title"][:24],
                                                         "description": r.get("description", "")[:72]} for r in s["rows"][:10]]}
                    for s in sections[:10]]}}


adapter = WhatsAppAdapter()
