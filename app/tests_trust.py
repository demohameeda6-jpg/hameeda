from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from hameeda.testing import fake_llm, fake_sends

from . import agent_alerts
from . import handover as ho
from .models import (
    AgentProfile,
    Booking,
    Conversation,
    Handover,
    InstagramMessage,
    Property,
    ReplyCorrection,
    WhatsAppMessage,
)
from .tests import Base, fake_model, tomorrow_at


@override_settings(OPENROUTER_API_KEY="k")
class TrustBase(Base):
    def setUp(self):
        super().setUp()
        self.user.first_name = "Asha"
        self.user.save()
        self.agent.agent_name = "Hameeda"
        self.agent.alert_whatsapp = "+91 99999 00000"
        self.agent.save()

    def reply(self, history, model, platform="whatsapp", conv=None):
        from . import utils_ai
        with fake_llm(model):
            return utils_ai.generate_ai_reply(history, self.user, platform=platform, conversation=conv or self.conv)

    def run_wa(self, text, model_reply, send_return="wamid.x"):
        from hameeda.channels.tasks import reply_turn
        msg = WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body=text)
        model = fake_model(model_reply)
        with fake_llm(model), fake_sends(send_return) as sends, self.captureOnCommitCallbacks(execute=True):
            out = reply_turn(self.conv.id, msg.id)
        return out, sends["whatsapp"], model


class IntroTests(TrustBase):
    def test_first_reply_says_it_is_the_assistant_for_the_agents_office(self):
        out = self.reply([{"role": "user", "content": "hi, any 3bhk?"}], fake_model("Hello! Yes, we have two 3BHK flats."))
        self.assertTrue(out.startswith("Hi, I'm Hameeda, the assistant for Asha's office.\nYes, we have two 3BHK flats."), out)

    def test_office_name_setting_and_profile_name(self):
        AgentProfile.objects.create(user=self.user, slug="asha-v", display_name="Asha Verma")
        out = self.reply([{"role": "user", "content": "hi"}], fake_model("How can I help?"))
        self.assertIn("assistant for Asha Verma's office", out)
        self.agent.office_name = "Rohit Sharma"
        self.agent.save()
        out = self.reply([{"role": "user", "content": "hi"}], fake_model("How can I help?"))
        self.assertIn("assistant for Rohit Sharma's office", out)

    def test_no_second_intro_and_no_double_intro(self):
        Property.objects.create(owner=self.user, title="2BHK Sector 20", description="d", price=5000000, property_type="apartment",
                                listing_type="sale", area_sqft=1100, address="Sector 20", city="Chandigarh", state="CH", pincode="160020")
        later = self.reply([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hi, I'm Hameeda..."},
                            {"role": "user", "content": "price?"}], fake_model("It is 50 lakh."))
        self.assertEqual(later, "It is 50 lakh.")
        own = self.reply([{"role": "user", "content": "hi"}], fake_model("Hi, I'm Hameeda, the assistant for Asha's office. How can I help?"))
        self.assertEqual(own.count("I'm Hameeda"), 1)

    def test_prompt_is_honest_about_being_an_assistant(self):
        model = fake_model("ok")
        self.reply([{"role": "user", "content": "hi"}], model)
        prompt = model.calls[0][0]["content"]
        self.assertIn("you are an assistant, not a person", prompt)
        self.assertIn("HANDING OVER TO ASHA", prompt)


class TalkToAgentTests(TrustBase):
    def test_talk_to_agent_alerts_immediately_without_ai_and_pauses(self):
        model = fake_model("should not be called")
        out = self.reply([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello"},
                          {"role": "user", "content": "I want to talk to the agent"}], model)
        self.assertEqual(model.calls, [])
        self.assertIn("I've let Asha know", out)
        h = Handover.objects.get()
        self.assertEqual((h.reason, h.paused_ai), ("human", True))
        self.queued_alerts.assert_called_once_with(h.id)
        self.conv.refresh_from_db()
        self.assertTrue(self.conv.ai_paused)

    def test_phrasings(self):
        for t in ("I want to talk to the agent", "can I speak to a real person?", "please call me", "agent se baat karni hai",
                  "connect me with someone", "need a human"):
            self.assertTrue(ho.is_human_request(t), t)
        for t in ("are you an agent?", "is the flat near the metro", "talk about the 3bhk please"):
            self.assertFalse(ho.is_human_request(t), t)

    def test_paused_chat_gets_no_ai_reply_but_new_agent_request_alerts_again(self):
        ho.open_handover(self.conv, "negotiation")
        out, send, model = self.run_wa("hello?", "AI should stay quiet")
        self.assertEqual(out, "handed_over")
        send.assert_not_called()
        self.assertEqual(model.calls, [])
        Handover.objects.filter(reason="human").delete()
        out, send, _ = self.run_wa("I want to talk to the agent", "x")
        self.assertEqual(out, "handed_over")
        self.assertTrue(Handover.objects.filter(reason="human").exists())

    def test_resume_lets_hameeda_answer_again(self):
        ho.open_handover(self.conv, "upset")
        r = self.c.post(f"/in/api/conversation/{self.conv.id}/ai/", {"action": "resume"})
        self.assertFalse(r.json()["ai_paused"])
        self.assertFalse(Handover.objects.filter(resolved=False).exists())
        out, send, _ = self.run_wa("ok which flats?", "We have two flats.")
        self.assertEqual(out, "replied")
        send.assert_called_once()

    def test_agent_own_number_is_never_answered(self):
        from hameeda.channels.base import InboundEvent
        from hameeda.channels.whatsapp.pipeline import on_message
        with mock.patch("hameeda.channels.debounce.schedule") as sched:
            on_message(InboundEvent(kind="message", account=self.wa, sender="919999900000", text="ok", external_id="w1"))
        sched.assert_not_called()
        self.assertFalse(WhatsAppMessage.objects.filter(external_id="w1").exists())


class HandoverTests(TrustBase):
    def test_ai_handover_line_is_hidden_and_saved_with_summary(self):
        model = fake_model('I can\'t offer a discount myself, so I\'ve passed this to Asha, who will reply here soon.\n'
                           '[[HANDOVER {"reason":"negotiation","summary":"Rahul, budget 80 lakh, wants 3BHK in Sector 20. Asks for a discount."}]]')
        out = self.reply([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello"},
                          {"role": "user", "content": "can you do 75?"}], model)
        self.assertNotIn("[[", out)
        h = Handover.objects.get()
        self.assertEqual(h.reason, "negotiation")
        self.assertIn("budget 80 lakh", h.summary)
        self.assertTrue(h.paused_ai)

    def test_keywords_catch_what_the_ai_missed(self):
        cases = {"Any discount on the Sector 20 flat?": "negotiation", "What is your best price": "negotiation",
                 "This is useless, you are not listening": "upset", "I'm confused, which one was cheaper???": "upset",
                 "I am ready to buy, what is the token amount": "ready"}
        for i, (text, reason) in enumerate(cases.items()):
            conv = Conversation.objects.create(platform="whatsapp", whatsapp_channel=self.wa, sender=f"9198{i}")
            self.reply([{"role": "user", "content": text}], fake_model("Let me help."), conv=conv)
            self.assertEqual(list(Handover.objects.filter(conversation=conv).values_list("reason", flat=True)), [reason], text)

    def test_cannot_answer_alerts_but_hameeda_keeps_helping(self):
        self.reply([{"role": "user", "content": "what is the possession date of tower B?"}],
                   fake_model("I don't have that detail right now. I've asked Asha to confirm it for you."))
        h = Handover.objects.get()
        self.assertEqual((h.reason, h.paused_ai), ("cant_answer", False))
        self.conv.refresh_from_db()
        self.assertFalse(self.conv.ai_paused)

    def test_visit_booked_alerts(self):
        t = tomorrow_at(11)
        self.reply([{"role": "user", "content": "book 11am tomorrow, I'm Rahul"}],
                   fake_model(f'Done, see you tomorrow at 11.\n[[BOOK {{"date":"{t:%Y-%m-%d}","time":"11:00","name":"Rahul"}}]]'))
        self.assertTrue(Handover.objects.filter(reason="visit_booked", paused_ai=False).exists())

    def test_same_reason_is_not_alerted_twice(self):
        self.assertIsNotNone(ho.open_handover(self.conv, "cant_answer"))
        self.assertIsNone(ho.open_handover(self.conv, "cant_answer"))
        self.assertEqual(self.queued_alerts.call_count, 1)

    def test_followups_are_not_sent_while_paused(self):
        from . import followups
        from .models import FollowUp
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="hi")
        fu = FollowUp.objects.create(conversation=self.conv, platform="whatsapp", scheduled_for=timezone.now(), message="Still looking?")
        self.conv.ai_paused = True
        self.conv.save()
        with fake_sends() as sends:
            followups.run_due_followups()
        sends["whatsapp"].assert_not_called()
        fu.refresh_from_db()
        self.assertIn("agent took over", fu.last_error)


@override_settings(OPENROUTER_API_KEY="")
class AlertTests(TrustBase):
    def setUp(self):
        super().setUp()
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="Hi, I'm looking for a 3BHK in Sector 20, budget 80 lakh")
        Booking.objects.create(user=self.user, conversation=self.conv, platform="whatsapp", customer_name="Ravi",
                               start_at=tomorrow_at(11), property_title="3BHK Sector 20")

    def test_alert_email_and_whatsapp_with_two_line_summary(self):
        h = Handover.objects.create(user=self.user, conversation=self.conv, reason="negotiation", paused_ai=True,
                                    trigger_text="any discount?")
        with mock.patch("app.utils_whatsapp.send_whatsapp_message", return_value="w") as wa:
            self.assertEqual(agent_alerts.send_handover_alert(h.id), "email,whatsapp")
        h.refresh_from_db()
        lines = h.summary.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("Ravi", lines[0]); self.assertIn("budget 80 lakh", lines[0]); self.assertIn("wants 3BHK in Sector 20", lines[0])
        self.assertIn("visit booked", lines[0])
        self.assertEqual(mail.outbox[0].to, ["agent@example.com"])
        self.assertIn("/in/conversation/", mail.outbox[0].body)
        self.assertEqual(wa.call_args[0][1], "919999900000")
        self.assertIsNotNone(h.alert_sent_at)
        self.assertEqual(agent_alerts.send_handover_alert(h.id), "skip")

    @override_settings(WHATSAPP_ALERT_TEMPLATE="hameeda_alert")
    def test_template_used_when_configured(self):
        h = Handover.objects.create(user=self.user, conversation=self.conv, reason="human")
        with mock.patch("app.utils_whatsapp._call", return_value={}) as call:
            agent_alerts.send_handover_alert(h.id)
        body = call.call_args[1]["json"]
        self.assertEqual(body["template"]["name"], "hameeda_alert")
        self.assertNotIn("\n", body["template"]["components"][0]["parameters"][0]["text"])

    def test_whatsapp_failure_still_emails(self):
        from .utils_whatsapp import WhatsAppError
        h = Handover.objects.create(user=self.user, conversation=self.conv, reason="ready")
        with mock.patch("app.utils_whatsapp.send_whatsapp_message", side_effect=WhatsAppError("outside 24h window")):
            self.assertEqual(agent_alerts.send_handover_alert(h.id), "email")
        h.refresh_from_db()
        self.assertIn("24h", h.alert_error)


class ListingCheckTests(TrustBase):
    def make(self, n, days):
        out = []
        for i in range(n):
            p = Property.objects.create(owner=self.user, title=f"Flat {days}-{i}", description="x", price=5000000, property_type="apartment",
                                        listing_type="sale", area_sqft=1000, address="a", city="Mohali", state="Punjab", pincode="1")
            Property.objects.filter(pk=p.pk).update(updated_at=timezone.now() - timedelta(days=days))
            out.append(p)
        return out

    def test_weekly_reminder_counts_stale_listings_once_a_week(self):
        self.make(8, 45); self.make(2, 5)
        with mock.patch("app.utils_whatsapp.send_whatsapp_message"):
            agent_alerts.send_weekly_listing_checks()
            agent_alerts.send_weekly_listing_checks()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "8 listings haven't been updated in 30 days. Still available?")
        self.assertIn("These 8 listings haven't been updated in 30 days. Still available?", mail.outbox[0].body)
        self.assertIn("/in/listings/review/", mail.outbox[0].body)

    def test_review_page_confirm_and_sold(self):
        a, b = self.make(2, 40)
        self.assertContains(self.c.get("/in/listings/review/"), "These 2 listings")
        r = self.c.post("/in/api/listings/review/", {"action": "available", "ids": str(a.uuid)})
        self.assertEqual(r.json()["left"], 1)
        self.c.post("/in/api/listings/review/", {"action": "sold", "ids": [str(b.uuid), "not-a-uuid"]})
        b.refresh_from_db()
        self.assertEqual(b.status, "sold")
        self.assertContains(self.c.get("/in/listings/review/"), "All your listings were confirmed")

    def test_ai_is_told_stale_listings_may_be_outdated(self):
        from hameeda.ai.rag.documents import prompt_line
        p, = self.make(1, 50)
        p.refresh_from_db()
        self.assertIn("Availability: not confirmed in 50 days", prompt_line(p))


class InboxCorrectionTests(TrustBase):
    def setUp(self):
        super().setUp()
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="does it have parking?")
        self.ai_msg = WhatsAppMessage.objects.create(conversation=self.conv, sender="agent", body="Yes, covered parking for 2 cars.", replied=True)

    def test_inbox_shows_every_channel_and_needs_you_filter(self):
        ig = Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="u1", sender_username="sam")
        InstagramMessage.objects.create(conversation=ig, sender="u1", body="hi")
        d = self.c.get("/in/api/conversations/").json()
        self.assertEqual({r["platform"] for r in d["rows"]}, {"whatsapp", "instagram"})
        Handover.objects.create(user=self.user, conversation=self.conv, reason="cant_answer")
        d = self.c.get("/in/api/conversations/?needs=1").json()
        self.assertEqual([r["id"] for r in d["rows"]], [self.conv.id])
        self.assertTrue(d["rows"][0]["needs"]); self.assertEqual(d["needs_you"], 1)

    def test_correct_reply_goes_into_every_prompt_and_can_be_sent(self):
        thread = self.c.get(f"/in/api/conversation/{self.conv.id}/").json()
        ai = [m for m in thread["messages"] if m.get("ai")]
        self.assertEqual([m["id"] for m in ai], [f"o{self.ai_msg.id}"])
        with fake_sends("w9") as sends:
            send = sends["whatsapp"]
            r = self.c.post(f"/in/api/conversation/{self.conv.id}/correct/", {
                "msg_id": f"o{self.ai_msg.id}", "corrected": "Sorry, correction: only open parking, no covered parking.",
                "rule": "Never say the Sector 20 flat has covered parking.", "send": "1"})
        self.assertTrue(r.json()["sent"]); send.assert_called_once()
        c = ReplyCorrection.objects.get()
        self.assertEqual(c.original_text, "Yes, covered parking for 2 cars.")
        thread = self.c.get(f"/in/api/conversation/{self.conv.id}/").json()
        self.assertTrue([m for m in thread["messages"] if m.get("ai")][0]["corrected"])
        other = Conversation.objects.create(platform="whatsapp", whatsapp_channel=self.wa, sender="91777")
        model = fake_model("Open parking only.")
        self.reply([{"role": "user", "content": "parking?"}], model, conv=other)
        prompt = model.calls[0][0]["content"]
        self.assertIn("CORRECTIONS FROM THE AGENT", prompt)
        self.assertIn("Never say the Sector 20 flat has covered parking.", prompt)
        self.c.post(f"/in/api/corrections/{c.id}/", {"action": "off"})
        model = fake_model("ok")
        self.reply([{"role": "user", "content": "parking?"}], model, conv=other)
        self.assertNotIn("covered parking", model.calls[0][0]["content"])

    def test_only_hameeda_replies_can_be_corrected_and_only_own_chats(self):
        buyer = WhatsAppMessage.objects.filter(sender="919812345678").first()
        r = self.c.post(f"/in/api/conversation/{self.conv.id}/correct/", {"msg_id": f"i{buyer.id}", "rule": "x"})
        self.assertEqual(r.status_code, 400)
        from django.contrib.auth.models import User
        from django.test import Client
        User.objects.create_user("other", "o@x.com", "pw12345678")
        c2 = Client(); c2.login(username="other", password="pw12345678")
        self.assertEqual(c2.post(f"/in/api/conversation/{self.conv.id}/correct/", {"msg_id": f"o{self.ai_msg.id}", "rule": "x"}).status_code, 404)

    def test_pages_render(self):
        Handover.objects.create(user=self.user, conversation=self.conv, reason="negotiation", summary="Ravi, budget 80 lakh.\nWants a discount.")
        ReplyCorrection.objects.create(user=self.user, conversation=self.conv, original_text="x", rule="never x")
        for url in (f"/in/conversation/{self.conv.id}/", "/in/conversations/", "/in/corrections/", "/in/listings/review/", "/in/ai-settings/", "/in/dashboard/"):
            self.assertEqual(self.c.get(url).status_code, 200, url)
        self.assertContains(self.c.get("/in/corrections/"), "never x")
        t = self.c.get(f"/in/api/conversation/{self.conv.id}/").json()
        self.assertEqual(t["handovers"][0]["reason"], "negotiation")

    def test_settings_save_alert_fields(self):
        self.c.post("/in/ai-settings/", {"agent_name": "Hameeda", "tone": "friendly", "response_length": "concise", "signature": "s",
                                         "office_name": "Asha Verma", "alert_email": "alerts@x.com", "alert_whatsapp": "+91 98765 43210",
                                         "daily_summary": "on"})
        self.agent.refresh_from_db()
        self.assertEqual((self.agent.office_name, self.agent.alert_email, self.agent.alert_whatsapp), ("Asha Verma", "alerts@x.com", "+91 98765 43210"))
        self.assertTrue(self.agent.daily_summary); self.assertFalse(self.agent.weekly_listing_check)


class DailySummaryTests(TrustBase):
    def test_counts_and_message(self):
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="3bhk?")
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="price?")
        WhatsAppMessage.objects.create(conversation=self.conv, sender="agent", body="50 lakh")
        ig = Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="u5", sender_username="neha")
        InstagramMessage.objects.create(conversation=ig, sender="u5", body="hi")
        Booking.objects.create(user=self.user, conversation=self.conv, customer_name="Ravi", start_at=tomorrow_at(11))
        Handover.objects.create(user=self.user, conversation=ig, reason="cant_answer", summary="Neha, wants a plot.\nAsked about RERA number.")
        r = agent_alerts.daily_report(self.user)
        self.assertEqual((r["enquiries"], len(r["visits"]), len(r["unanswered"])), (2, 1, 1))
        with mock.patch("app.utils_whatsapp.send_whatsapp_message"):
            agent_alerts.send_daily_summaries()
            agent_alerts.send_daily_summaries()
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.subject, "Hameeda today: 2 enquiries, 1 visits booked, 1 not answered")
        for part in ("Enquiries: 2", "Visits booked: 1", "Chats where Hameeda could not answer: 1", "Asked about RERA number."):
            self.assertIn(part, m.body)

    def test_switched_off(self):
        self.agent.daily_summary = False
        self.agent.save()
        agent_alerts.send_daily_summaries()
        self.assertEqual(len(mail.outbox), 0)

    def test_beat_schedule(self):
        from django.conf import settings
        self.assertIn("daily-agent-summary", settings.CELERY_BEAT_SCHEDULE)
        self.assertIn("weekly-listing-check", settings.CELERY_BEAT_SCHEDULE)
