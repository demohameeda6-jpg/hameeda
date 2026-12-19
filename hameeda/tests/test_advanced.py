from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from app.models import (
    EmailChannel,
    EmailMessage,
    InstagramMessage,
    Property,
    WhatsAppMessage,
)
from hameeda.ai.models import Contact, CustomerProfile
from hameeda.channels.base import InboundEvent, SendResult
from hameeda.channels.models import (
    CommentEvent,
    InboundLocation,
    InboundMedia,
    OutboundMessage,
)
from hameeda.testing import fake_llm, fake_sends

from .base import PlatformBase
from .test_channels import SECRET, signed


def wa_payload(msg):
    return {"entry": [{"id": "w1", "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "pn1"}, "contacts": [{"wa_id": "919812345678", "profile": {"name": "Ravi"}}],
        "messages": [{"from": "919812345678", "timestamp": str(int(timezone.now().timestamp())), **msg}]}}]}]}


@override_settings(META_APP_SECRET=SECRET, WHATSAPP_APP_SECRET=SECRET, AI_RECORD_INVOCATIONS=False)
class MediaUnderstandingTests(PlatformBase):
    def test_voice_note_is_transcribed_and_answered(self):
        body = wa_payload({"id": "wamid.V1", "type": "audio", "audio": {"id": "media1", "mime_type": "audio/ogg; codecs=opus"}})
        with mock.patch("hameeda.channels.media_pipeline.download_whatsapp", return_value=(b"OggS" + b"\x00" * 64, "audio/ogg")), \
                mock.patch("hameeda.ai.inference_client.InferenceClient.transcribe",
                           return_value={"text": "mujhe mohali mein 3bhk chahiye", "language": "hi", "confidence": 0.82}), \
                mock.patch("hameeda.channels.debounce.schedule") as sched:
            signed(self.client, "/hooks/v2/whatsapp/", body)
        msg = WhatsAppMessage.objects.get(external_id="wamid.V1")
        self.assertIn("[Voice note transcript]: mujhe mohali mein 3bhk chahiye", msg.body)
        media = InboundMedia.objects.get(external_id="media1")
        self.assertEqual((media.kind, media.transcript_language), ("audio", "hi"))
        sched.assert_called_once()

    def test_unreadable_voice_note_asks_customer_to_type(self):
        body = wa_payload({"id": "wamid.V2", "type": "audio", "audio": {"id": "media2", "mime_type": "audio/ogg"}})
        with mock.patch("hameeda.channels.media_pipeline.download_whatsapp", return_value=(b"OggS" + b"\x00" * 64, "audio/ogg")), \
                mock.patch("hameeda.ai.inference_client.InferenceClient.transcribe", return_value=None), \
                mock.patch("hameeda.channels.debounce.schedule"):
            signed(self.client, "/hooks/v2/whatsapp/", body)
        self.assertIn("could not be understood", WhatsAppMessage.objects.get(external_id="wamid.V2").body)

    def test_spoofed_media_type_is_rejected(self):
        body = wa_payload({"id": "wamid.V3", "type": "image", "image": {"id": "media3", "mime_type": "image/jpeg"}})
        with mock.patch("hameeda.channels.media_pipeline.download_whatsapp", return_value=(b"<html><script>x</script>", "image/jpeg")), \
                mock.patch("hameeda.channels.debounce.schedule"):
            signed(self.client, "/hooks/v2/whatsapp/", body)
        self.assertFalse(InboundMedia.objects.filter(external_id="media3").exists())
        self.assertIn("could not be opened", WhatsAppMessage.objects.get(external_id="wamid.V3").body)

    def test_photo_match_pins_listing_in_inventory(self):
        p = self.prop(title="Villa Palm Grove", property_type="villa", price=21000000, bedrooms=4)
        body = wa_payload({"id": "wamid.P1", "type": "image", "image": {"id": "media4", "mime_type": "image/jpeg", "caption": "is this available?"}})
        with mock.patch("hameeda.channels.media_pipeline.download_whatsapp", return_value=(b"\xff\xd8\xff\xe0" + b"\x00" * 64, "image/jpeg")), \
                mock.patch("hameeda.ai.media.describe_image", return_value={"kind": "property_photo", "description": "A white villa with a pool",
                                                                             "visible_text": "", "features": ["swimming pool"]}), \
                mock.patch("hameeda.ai.media.match_photo", return_value=[(p.pk, 0.93)]), \
                mock.patch("hameeda.channels.debounce.schedule"):
            signed(self.client, "/hooks/v2/whatsapp/", body)
        msg = WhatsAppMessage.objects.get(external_id="wamid.P1")
        self.assertIn("matches one of our own listings", msg.body)
        self.assertIn("is this available?", msg.body)
        from hameeda.ai.service import generate
        with fake_llm(["Yes, Villa Palm Grove is available."]) as llm:
            generate([{"role": "user", "content": msg.body}], self.user, platform="whatsapp", conversation=self.conv)
        inventory = llm.calls[0][0]["content"]
        self.assertLess(inventory.index("Villa Palm Grove"), inventory.index("Property IDs like"))


@override_settings(META_APP_SECRET=SECRET, WHATSAPP_APP_SECRET=SECRET, AI_RECORD_INVOCATIONS=False)
class RichCardTests(PlatformBase):
    def test_reply_with_listing_link_sends_whatsapp_card(self):
        p = self.prop(image_url="https://cdn.example.com/villa.jpg")
        link = f"http://127.0.0.1:8000/view/{p.uuid}"
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="3bhk mohali?")
        msg = WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="any 3bhk in mohali?")
        from hameeda.channels.tasks import reply_turn
        with fake_llm([f"Yes! 3BHK Sector 66 is ₹ 85 lakh.\n{link}"]), fake_sends("wamid.R") as sends, \
                self.captureOnCommitCallbacks(execute=True):
            reply_turn(self.conv.pk, msg.pk)
        kinds = [c[0][0].kind for c in sends["whatsapp"].call_args_list]
        self.assertEqual(kinds, ["text", "interactive"])
        card = sends["whatsapp"].call_args_list[1][0][0].payload["interactive"]
        self.assertEqual(card["header"]["image"]["link"], "https://cdn.example.com/villa.jpg")
        self.assertTrue(card["action"]["buttons"][0]["reply"]["id"].startswith(f"hmd:book:{p.uuid}"))

    def test_button_reply_becomes_clear_request(self):
        p = self.prop()
        body = wa_payload({"id": "wamid.B1", "type": "interactive",
                           "interactive": {"type": "button_reply", "button_reply": {"id": f"hmd:book:{p.uuid}", "title": "Book a visit"}}})
        with mock.patch("hameeda.channels.debounce.schedule"):
            signed(self.client, "/hooks/v2/whatsapp/", body)
        self.assertEqual(WhatsAppMessage.objects.get(external_id="wamid.B1").body, "I'd like to book a visit to 3BHK Sector 66.")

    def test_payload_for_other_agents_listing_is_ignored(self):
        from django.contrib.auth.models import User

        from hameeda.channels.actions import resolve
        other = User.objects.create_user("o2", "o2@example.com", "Very-Long-Pass-123")
        theirs = self.prop(owner=other, title="Their secret flat")
        self.assertNotIn("secret", resolve(self.user, f"hmd:book:{theirs.uuid}"))

    def test_instagram_carousel(self):
        from hameeda.channels.cards import instagram_carousel
        p = self.prop(image_url="https://cdn.example.com/a.jpg")
        el = instagram_carousel([p])["attachment"]["payload"]["elements"][0]
        self.assertEqual(el["image_url"], "https://cdn.example.com/a.jpg")
        self.assertEqual(el["buttons"][1]["payload"], f"hmd:book:{p.uuid}")


@override_settings(META_APP_SECRET=SECRET, WHATSAPP_APP_SECRET=SECRET, AI_RECORD_INVOCATIONS=False)
class LocationTests(PlatformBase):
    def test_shared_location_finds_nearest_listing(self):
        near = self.prop(title="Flat near Elante", latitude=30.7056, longitude=76.8013)
        self.prop(title="Far flat in Ludhiana", latitude=30.9010, longitude=75.8573)
        body = wa_payload({"id": "wamid.L1", "type": "location", "location": {"latitude": 30.7046, "longitude": 76.8000, "name": "Elante Mall"}})
        with mock.patch("hameeda.channels.debounce.schedule"):
            signed(self.client, "/hooks/v2/whatsapp/", body)
        self.assertTrue(InboundLocation.objects.filter(conversation=self.conv).exists())
        from hameeda.ai.service import generate
        with fake_llm(["The closest is Flat near Elante, about 0.2 km away."]) as llm:
            generate([{"role": "user", "content": "[location: Elante Mall]"}], self.user, platform="whatsapp", conversation=self.conv)
        prompt = llm.calls[0][0]["content"]
        self.assertIn("Distance from the location the customer shared: Flat near Elante 0.2 km", prompt)
        self.assertNotIn("Ludhiana 1", prompt)
        self.assertTrue(near)


class InstagramCommentTests(PlatformBase):
    def _comment(self, cid, text, user="u77", media="m1"):
        from hameeda.channels.instagram.comments import handle
        return handle(InboundEvent(kind="comment", account=self.ig, sender=user, profile_name="priya", text=text, external_id=cid,
                                   reply_to=media))

    @override_settings(AI_RECORD_INVOCATIONS=False)
    def test_interested_comment_gets_private_and_public_reply(self):
        self.prop()
        with fake_llm(["Hi Priya! The 3BHK in Sector 66 is ₹ 85 lakh. Want me to share photos?"]), \
                mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.media_info", return_value={"caption": "3BHK Sector 66 Mohali"}), \
                mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.private_reply", return_value=SendResult(True, "mid.1")) as dm, \
                mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.public_reply", return_value=SendResult(True, "c.2")) as pub:
            self.assertEqual(self._comment("c1", "price please?"), "dm_sent")
            self.assertEqual(self._comment("c2", "price?? details"), "already_dmed")
        self.assertIn("85 lakh", dm.call_args[0][2])
        pub.assert_called_once()
        ev = CommentEvent.objects.get(comment_id="c1")
        self.assertEqual((ev.decision, ev.public_reply_id), ("dm_sent", "c.2"))
        self.assertTrue(InstagramMessage.objects.filter(external_id="comment:c1").exists())

    def test_spam_and_chitchat_are_ignored(self):
        with mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.private_reply") as dm:
            self.assertEqual(self._comment("c3", "check my page for followers"), "not_interested")
            self.assertEqual(self._comment("c4", "nice 😍", user="u88"), "not_interested")
        dm.assert_not_called()

    def test_keyword_rule_with_fixed_template(self):
        from hameeda.channels.models import CommentRule
        CommentRule.objects.create(instagram_channel=self.ig, name="price", match="keywords", keywords=["price"],
                                   dm_template="Hi {username}, sending the price list now!", use_ai_dm=False, public_replies=[])
        with mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.private_reply", return_value=SendResult(True, "mid")) as dm, \
                mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.public_reply") as pub, \
                mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.media_info", return_value={}):
            self.assertEqual(self._comment("c5", "PRICE"), "dm_sent")
            self.assertEqual(self._comment("c6", "where is it", user="u9"), "no_rule")
        self.assertEqual(dm.call_args[0][2], "Hi priya, sending the price list now!")
        pub.assert_not_called()


@override_settings(AI_RECORD_INVOCATIONS=False)
class SmartChatTests(PlatformBase):
    def test_same_person_on_whatsapp_and_email_is_one_contact(self):
        from app.models import Conversation
        from hameeda.ai import crm
        from hameeda.ai.memory import profile as prof
        wa_prof = prof.get(self.conv)
        CustomerProfile.objects.filter(pk=wa_prof.pk).update(slots={"city": "Mohali", "max_price": 9000000, "bedrooms": 3})
        crm.link(self.conv)
        em = EmailChannel.objects.create(user=self.user, email="me@agency.com", app_password="x", provider="smtp")
        econv = Conversation.objects.create(platform="email", email_channel=em, sender="ravi@gmail.com")
        ep = prof.get(econv)
        CustomerProfile.objects.filter(pk=ep.pk).update(phone="+919812345678")
        crm.link(econv)
        self.assertEqual(Contact.objects.count(), 1)
        memory = crm.cross_channel_memory(econv)
        self.assertIn("WhatsApp", memory)
        self.assertIn("budget up to 9,000,000", memory)
        EmailMessage.objects.create(conversation=econv, sender="customer", subject="Flat", body="hi again")
        from hameeda.ai.service import generate
        with fake_llm(["Welcome back! Still looking at 3BHKs in Mohali?"]) as llm:
            generate([{"role": "user", "content": "hi again"}], self.user, platform="email", conversation=econv)
        self.assertIn("ALSO TALKED TO YOU ON OTHER CHANNELS", llm.calls[0][0]["content"])

    def test_stage_follows_the_journey(self):
        from app.models import Booking
        from hameeda.ai import crm
        from hameeda.ai.memory import profile as prof
        p = prof.get(self.conv)
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="hi")
        self.assertEqual(crm.update_stage(self.conv, p), "new")
        p.slots = {"city": "Mohali"}
        self.assertEqual(crm.update_stage(self.conv, p), "discovery")
        p.shared_property_ids = [1]
        self.assertEqual(crm.update_stage(self.conv, p), "shortlisting")
        Booking.objects.create(user=self.user, conversation=self.conv, start_at=timezone.now() + timedelta(days=1))
        self.assertEqual(crm.update_stage(self.conv, p), "visit_scheduled")
        self.assertEqual(crm.update_stage(self.conv, p, "price_negotiation"), "negotiating")

    def test_fact_checker_catches_wrong_listing_details(self):
        from hameeda.ai.guardrails import facts
        p = self.prop(amenities="Lift, CCTV", parking_spaces=1)
        bad = facts.check("3BHK Sector 66 is a lovely 4 BHK of 2200 sqft and it has a swimming pool.", [p])
        self.assertEqual(len(bad.issues), 3)
        good = facts.check("3BHK Sector 66 has 3 bedrooms, 1600 sqft, 1 parking and comes with a lift.", [p])
        self.assertTrue(good.ok, good.issues)
        self.assertTrue(facts.check("3BHK Sector 66 does not have a swimming pool.", [p]).ok)

    def test_wrong_detail_triggers_rewrite(self):
        self.prop()
        with fake_llm(["3BHK Sector 66 is a spacious 5 BHK.", "3BHK Sector 66 has 3 bedrooms and 1600 sqft."]) as llm:
            from hameeda.ai.service import generate
            r = generate([{"role": "user", "content": "tell me about the sector 66 flat"}], self.user, platform="whatsapp",
                         conversation=self.conv)
        self.assertEqual(len(llm.calls), 2)
        self.assertIn("3 bedrooms", r.text)


@override_settings(AI_RECORD_INVOCATIONS=False)
class EngagementTests(PlatformBase):
    def setUp(self):
        super().setUp()
        self.msg = WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="need 3bhk in mohali")
        WhatsAppMessage.objects.create(conversation=self.conv, sender="agent", body="Sure, what is your budget?", replied=True)

    def _age(self, hours):
        WhatsAppMessage.objects.filter(pk=self.msg.pk).update(timestamp=timezone.now() - timedelta(hours=hours))

    def test_enroll_then_customer_reply_stops(self):
        from hameeda.engage.engine import enroll, stop
        from hameeda.engage.models import Enrollment
        e = enroll(self.conv)
        self.assertIsNotNone(e)
        self.assertGreater(e.next_at, timezone.now() + timedelta(hours=20))
        stop(self.conv, "customer_replied")
        self.assertEqual(Enrollment.objects.get(pk=e.pk).status, "stopped")

    def test_closed_window_without_template_is_skipped(self):
        from hameeda.engage.engine import enroll, run_step
        from hameeda.engage.models import Touch
        e = enroll(self.conv)
        self._age(30)
        with fake_llm(json_replies={}), mock.patch("hameeda.engage.compose.router.complete_text", return_value=("Still looking for a 3BHK in Mohali?", None)):
            out = run_step(e)
        self.assertEqual(out, "sent:skipped")
        self.assertIn("no approved", Touch.objects.get().skipped_reason)

    def test_closed_window_uses_approved_template(self):
        from hameeda.channels.models import WhatsAppTemplate
        from hameeda.engage.engine import enroll, run_step
        WhatsAppTemplate.objects.create(channel=self.wa, name="lead_followup", language="en", purpose="followup",
                                        components=[{"type": "BODY", "text": "Hi {{1}}, {{2}}"}])
        e = enroll(self.conv)
        self._age(30)
        with mock.patch("hameeda.engage.compose.router.complete_text", return_value=("Still looking for a 3BHK in Mohali?", None)):
            self.assertEqual(run_step(e), "sent:template")
        out = OutboundMessage.objects.get(kind="template")
        self.assertEqual(out.payload["template"], "lead_followup")
        self.assertEqual(out.payload["components"][0]["parameters"][1]["text"], "Still looking for a 3BHK in Mohali?")

    @override_settings(QUIET_HOURS=(0, 24))
    def test_quiet_hours_defer(self):
        from hameeda.engage.engine import enroll, run_step
        e = enroll(self.conv)
        self.assertEqual(run_step(e), "deferred_quiet_hours")

    def test_opted_out_is_never_followed_up(self):
        from hameeda.ai.consent import Decision, apply
        from hameeda.engage.engine import enroll
        apply(self.conv, Decision("opt_out", 0.99, "rule", "stop"))
        self.assertIsNone(enroll(self.conv))

    def test_new_listing_alerts_matching_leads(self):
        from hameeda.ai.memory import profile as prof
        from hameeda.engage.alerts import match_score, run
        from hameeda.engage.models import ListingAlert
        p = prof.get(self.conv)
        CustomerProfile.objects.filter(pk=p.pk).update(slots={"city": "Mohali", "max_price": 9000000, "bedrooms": 3, "listing_type": "sale"})
        new = self.prop(title="Fresh 3BHK Aerocity", price=8800000)
        cheap_mismatch = Property(title="Plot", city="Mohali", price=200000000, listing_type="sale", property_type="plot", bedrooms=None)
        self.assertEqual(match_score({"city": "Mohali", "max_price": 9000000}, cheap_mismatch), 0.0)
        with fake_sends():
            stats = run(new)
        self.assertEqual(stats["sent"], 1)
        self.assertTrue(ListingAlert.objects.filter(property=new, status="sent").exists())
        self.assertIn("Fresh 3BHK Aerocity", OutboundMessage.objects.get(origin="followup").payload["text"])


class SecurityRegressionTests(PlatformBase):
    def test_otp_is_stored_hashed(self):
        from app.models import EmailOTP
        with mock.patch("app.views.send_mail"):
            self.client.post("/signup/send-otp/", {"email": "new@example.com"})
        row = EmailOTP.objects.get(email="new@example.com")
        self.assertEqual(len(row.otp), 64)

    def test_weak_password_rejected_at_signup(self):
        s = self.client.session
        s["signup_verified_email"] = "new2@example.com"
        s.save()
        r = self.client.post("/signup/complete/", {"email": "new2@example.com", "password": "password1", "country": "in"})
        self.assertFalse(r.json()["success"])

    def test_inbound_media_is_not_publicly_served(self):
        self.assertEqual(self.client.get("/media/inbound/2026/12/x.ogg").status_code, 404)
