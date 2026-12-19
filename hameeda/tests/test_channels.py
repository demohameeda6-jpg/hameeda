import hashlib
import hmac
import json
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from app.models import WhatsAppMessage
from hameeda.channels import outbox
from hameeda.channels.base import SendResult
from hameeda.channels.models import DeliveryEvent, OutboundMessage, WebhookEvent
from hameeda.testing import fake_llm, fake_sends

from .base import PlatformBase

SECRET = "app-secret"


def signed(client, path, body):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(path, raw, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=sig)


def wa_message(mid, text, sender="919812345678"):
    return {"entry": [{"id": "w1", "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "pn1"},
        "contacts": [{"wa_id": sender, "profile": {"name": "Ravi"}}],
        "messages": [{"from": sender, "id": mid, "timestamp": str(int(timezone.now().timestamp())), "type": "text",
                      "text": {"body": text}}]}}]}]}


@override_settings(META_APP_SECRET=SECRET, WHATSAPP_APP_SECRET=SECRET, AI_RECORD_INVOCATIONS=False)
class WhatsAppWebhookTests(PlatformBase):
    def test_bad_signature_rejected(self):
        r = self.client.post("/hooks/v2/whatsapp/", json.dumps(wa_message("m1", "hi")), content_type="application/json",
                             HTTP_X_HUB_SIGNATURE_256="sha256=bad")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_verification_handshake(self):
        with override_settings(WHATSAPP_VERIFY_TOKEN="vt"):
            ok = self.client.get("/hooks/v2/whatsapp/", {"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "42"})
            bad = self.client.get("/hooks/v2/whatsapp/", {"hub.mode": "subscribe", "hub.verify_token": "no", "hub.challenge": "42"})
        self.assertEqual((ok.status_code, ok.content, bad.status_code), (200, b"42", 403))

    def test_end_to_end_message_reply_and_delivery_status(self):
        with fake_llm(["Hello Ravi, how can I help with your property search?"]), fake_sends("wamid.OUT1") as sends, \
                self.captureOnCommitCallbacks(execute=True):
            r = signed(self.client, "/hooks/v2/whatsapp/", wa_message("wamid.IN1", "hi there"))
            self.assertEqual(r.status_code, 200)
        self.assertEqual(WebhookEvent.objects.get().status, "done")
        self.assertTrue(WhatsAppMessage.objects.filter(external_id="wamid.IN1").exists())
        out = OutboundMessage.objects.get()
        self.assertEqual((out.status, out.external_id, out.origin), ("sent", "wamid.OUT1", "ai"))
        self.assertTrue(sends["whatsapp"].called)
        self.assertTrue(WhatsAppMessage.objects.filter(sender="agent", external_id="wamid.OUT1").exists())
        status = {"entry": [{"id": "w1", "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "pn1"},
            "statuses": [{"id": "wamid.OUT1", "status": "read", "timestamp": str(int(timezone.now().timestamp())),
                          "recipient_id": "919812345678"}]}}]}]}
        signed(self.client, "/hooks/v2/whatsapp/", status)
        out.refresh_from_db()
        self.assertEqual(out.status, "read")
        self.assertTrue(DeliveryEvent.objects.filter(external_id="wamid.OUT1", status="read").exists())

    def test_duplicate_delivery_is_ignored(self):
        body = wa_message("wamid.DUP", "hello")
        with mock.patch("hameeda.channels.debounce.schedule") as sched:
            signed(self.client, "/hooks/v2/whatsapp/", body)
            signed(self.client, "/hooks/v2/whatsapp/", body)
        self.assertEqual(WebhookEvent.objects.count(), 1)
        self.assertEqual(sched.call_count, 1)

    def test_owner_echo_cancels_queued_ai_message(self):
        out = outbox.enqueue(self.conv, "AI text", dedupe_key="x1", dispatch=False)
        echo = {"entry": [{"id": "w1", "changes": [{"field": "smb_message_echoes", "value": {
            "metadata": {"phone_number_id": "pn1"},
            "message_echoes": [{"to": "919812345678", "id": "wamid.E1", "type": "text", "text": {"body": "I'll call you"}}]}}]}]}
        signed(self.client, "/hooks/v2/whatsapp/", echo)
        out.refresh_from_db()
        self.assertEqual(out.status, "cancelled")
        self.assertTrue(WhatsAppMessage.objects.filter(sender="owner", reply_body="I'll call you").exists())

    def test_burst_of_messages_gets_one_reply(self):
        with mock.patch("hameeda.channels.tasks.reply_turn.apply_async"):
            signed(self.client, "/hooks/v2/whatsapp/", wa_message("wamid.B1", "hi"))
            signed(self.client, "/hooks/v2/whatsapp/", wa_message("wamid.B2", "need 2bhk"))
        first = WhatsAppMessage.objects.get(external_id="wamid.B1")
        from hameeda.channels.turn import run
        self.assertEqual(run(self.conv.pk, first.pk), "superseded")


class OutboxTests(PlatformBase):
    def _inbound(self, hours_ago=0):
        m = WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="hi")
        WhatsAppMessage.objects.filter(pk=m.pk).update(timestamp=timezone.now() - timedelta(hours=hours_ago))

    def test_sent(self):
        self._inbound()
        out = outbox.enqueue(self.conv, "hello", dedupe_key="o1", dispatch=False)
        with fake_sends("wamid.9"):
            self.assertEqual(outbox.dispatch(out.pk), "sent")
        out.refresh_from_db()
        self.assertEqual(out.external_id, "wamid.9")

    def test_window_closed_is_not_sent(self):
        self._inbound(hours_ago=30)
        out = outbox.enqueue(self.conv, "late", dedupe_key="o2", dispatch=False)
        with fake_sends() as sends:
            self.assertEqual(outbox.dispatch(out.pk), "window_closed")
        sends["whatsapp"].assert_not_called()

    def test_retry_then_permanent_failure(self):
        self._inbound()
        out = outbox.enqueue(self.conv, "x", dedupe_key="o3", dispatch=False)
        with mock.patch("hameeda.channels.whatsapp.adapter.WhatsAppAdapter.send", return_value=SendResult(False, error="boom", retryable=True)), \
                mock.patch("hameeda.channels.tasks.dispatch_outbound.apply_async"):
            self.assertEqual(outbox.dispatch(out.pk), "retry")
        out.refresh_from_db()
        self.assertEqual((out.status, out.attempts), ("queued", 1))
        OutboundMessage.objects.filter(pk=out.pk).update(next_attempt_at=timezone.now())
        with mock.patch("hameeda.channels.whatsapp.adapter.WhatsAppAdapter.send",
                        return_value=SendResult(False, error="blocked", error_code="131026", retryable=False, permanent=True)):
            self.assertEqual(outbox.dispatch(out.pk), "failed")

    def test_dedupe(self):
        a = outbox.enqueue(self.conv, "x", dedupe_key="same", dispatch=False)
        b = outbox.enqueue(self.conv, "x", dedupe_key="same", dispatch=False)
        self.assertEqual(a.pk, b.pk)

    def test_long_text_is_split(self):
        from hameeda.channels.instagram.adapter import adapter
        parts = adapter.split(("word " * 300).strip())
        self.assertTrue(all(len(p) <= adapter.max_text for p in parts))
        self.assertGreater(len(parts), 1)


class EmailHeaderTests(PlatformBase):
    def test_auto_replies_are_detected(self):
        from hameeda.channels.email.headers import is_automated, should_reply
        self.assertTrue(is_automated({"Auto-Submitted": "auto-replied"}))
        self.assertTrue(is_automated({"List-Unsubscribe": "<mailto:x>"}))
        self.assertTrue(is_automated({"X-Hameeda-Origin": "abc"}))
        self.assertFalse(is_automated({"Subject": "Flat enquiry"}))
        self.assertFalse(should_reply("noreply@bank.com", "hi", "hello"))
        self.assertTrue(should_reply("ravi@gmail.com", "Flat", "Is it available?"))
