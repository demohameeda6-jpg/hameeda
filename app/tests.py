import json
import shutil
import tempfile
from datetime import timedelta
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from hameeda.testing import fake_llm, fake_sends

from . import bookings as engine
from .models import (
    AgentProfile,
    AgentSettings,
    Booking,
    CalendarConnection,
    Conversation,
    EmailChannel,
    EmailMessage,
    FollowUp,
    InstagramChannel,
    InstagramMessage,
    Property,
    PropertyImage,
    UserProfile,
    WhatsAppChannel,
    WhatsAppMessage,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
TMP_MEDIA = tempfile.mkdtemp()


def tomorrow_at(hour, minute=0, days=1):
    d = timezone.localtime() + timedelta(days=days)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("agent", "agent@example.com", "pw12345678")
        UserProfile.objects.create(user=self.user, country="in", language="en", language_chosen=True)
        self.agent = AgentSettings.objects.create(user=self.user, agent_name="Asha", signature="Best,\nAsha from Demo Estates")
        self.wa = WhatsAppChannel.objects.create(user=self.user, waba_id="1", phone_number_id="p1", access_token="t", display_phone_number="+919876543210")
        self.ig = InstagramChannel.objects.create(user=self.user, ig_user_id="ig1", page_id="pg1", access_token="t", username="demo")
        self.em = EmailChannel.objects.create(user=self.user, email="agent@gmail.com", app_password="x", provider="gmail_api")
        self.conv = Conversation.objects.create(platform="whatsapp", whatsapp_channel=self.wa, sender="919812345678", sender_username="Ravi")
        self.c = Client()
        self.c.login(username="agent", password="pw12345678")
        patcher = mock.patch("app.handover.queue_alert")
        self.queued_alerts = patcher.start()
        self.addCleanup(patcher.stop)
        from hameeda.ai.router import router
        from hameeda.testing import FakeLLM
        llm_patch = mock.patch.object(router, "chat", FakeLLM().chat)
        llm_patch.start()
        self.addCleanup(llm_patch.stop)


class BookingEngineTests(Base):
    def test_extract_actions_removes_line_and_parses_json(self):
        text = 'Done, see you then!\n[[BOOK {"date":"2030-01-02","time":"17:00","name":"Ravi"}]]'
        clean, acts = engine.extract_actions(text)
        self.assertEqual(clean, "Done, see you then!")
        self.assertEqual(acts[0]["type"], "BOOK")
        self.assertEqual(acts[0]["data"]["time"], "17:00")
        clean, acts = engine.extract_actions("ok\n[[CANCEL]]")
        self.assertEqual((clean, acts[0]["type"]), ("ok", "CANCEL"))
        clean, acts = engine.extract_actions('hello [[BOOK {"date":"2030')
        self.assertEqual((clean, acts), ("hello", []))

    def test_book_saves_and_uses_whatsapp_number(self):
        t = tomorrow_at(17)
        out = engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "17:00", "name": "Ravi Kumar", "property": "3BHK"}}])
        self.assertTrue(out[0].ok)
        b = Booking.objects.get()
        self.assertEqual((b.customer_name, b.customer_phone, b.platform, b.status), ("Ravi Kumar", "+919812345678", "whatsapp", "confirmed"))
        self.assertEqual(timezone.localtime(b.start_at).hour, 17)

    def test_duplicate_book_is_idempotent(self):
        t = tomorrow_at(17)
        a = {"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "17:00", "name": "R"}}
        engine.apply_actions(self.conv, [a]); engine.apply_actions(self.conv, [a])
        self.assertEqual(Booking.objects.count(), 1)

    def test_rejects_past_outside_hours_and_clash_with_alternatives(self):
        past = timezone.localtime() - timedelta(days=1)
        o = engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{past:%Y-%m-%d}", "time": "11:00", "name": "R"}}])[0]
        self.assertFalse(o.ok); self.assertIn("passed", o.reason)
        t = tomorrow_at(23)
        o = engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "23:00", "name": "R"}}])[0]
        self.assertFalse(o.ok); self.assertIn("between", o.reason)
        t = tomorrow_at(15)
        ok = {"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "15:00", "name": "R"}}
        engine.apply_actions(self.conv, [ok])
        other = Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="u2")
        o = engine.apply_actions(other, [ok])[0]
        self.assertFalse(o.ok); self.assertIn("taken", o.reason)
        self.assertTrue(o.alternatives and all(a != tomorrow_at(15) for a in o.alternatives))
        self.assertIn("Do NOT say it is booked", o.failure_note())
        self.assertEqual(Booking.objects.count(), 1)

    def test_reschedule_and_cancel(self):
        t = tomorrow_at(11)
        engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "11:00", "name": "R"}}])
        FollowUp.objects.create(conversation=self.conv, platform="whatsapp", scheduled_for=timezone.now() + timedelta(hours=5), message="old reminder")
        o = engine.apply_actions(self.conv, [{"type": "RESCHEDULE", "data": {"date": f"{t:%Y-%m-%d}", "time": "16:30"}}])[0]
        self.assertTrue(o.ok)
        b = Booking.objects.get(); self.assertEqual(timezone.localtime(b.start_at).hour, 16)
        self.assertEqual(FollowUp.objects.count(), 0)
        self.assertTrue(engine.apply_actions(self.conv, [{"type": "CANCEL", "data": {}}])[0].ok)
        self.assertEqual(Booking.objects.get().status, "cancelled")
        self.assertFalse(engine.apply_actions(self.conv, [{"type": "CANCEL", "data": {}}])[0].ok)

    def test_memory_in_prompt(self):
        t = tomorrow_at(17)
        engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "17:00", "name": "Ravi", "property": "Villa 9"}}])
        p = engine.bookings_prompt(self.conv, "whatsapp")
        self.assertIn("MEETINGS ALREADY BOOKED", p); self.assertIn("Villa 9", p); self.assertIn("5:00 PM", p)
        self.assertIn("No meeting is booked", engine.bookings_prompt(Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="zz"), "instagram"))

    def test_google_calendar_event_created_updated_deleted(self):
        CalendarConnection.objects.create(user=self.user, access_token="a", refresh_token="r", google_account="agent@gmail.com")
        with mock.patch("app.gcal.create_event", return_value=("ev1", "https://cal/ev1")) as ce, \
             mock.patch("app.gcal.update_event") as ue, mock.patch("app.gcal.delete_event") as de, \
             mock.patch("app.gcal.busy_between", return_value=[]):
            t = tomorrow_at(12)
            engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "12:00", "name": "R"}}])
            b = Booking.objects.get()
            self.assertEqual((b.google_event_id, b.google_event_link), ("ev1", "https://cal/ev1")); ce.assert_called_once()
            engine.apply_actions(self.conv, [{"type": "RESCHEDULE", "data": {"date": f"{t:%Y-%m-%d}", "time": "13:00"}}]); ue.assert_called_once()
            engine.apply_actions(self.conv, [{"type": "CANCEL", "data": {}}]); de.assert_called_once()
            self.assertEqual(Booking.objects.get().google_event_id, "")

    def test_busy_google_calendar_blocks_slot_and_failure_does_not_block_booking(self):
        CalendarConnection.objects.create(user=self.user, access_token="a", refresh_token="r")
        t = tomorrow_at(14)
        busy = [(t - timedelta(minutes=10), t + timedelta(minutes=50))]
        with mock.patch("app.gcal.busy_between", return_value=busy):
            o = engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "14:00", "name": "R"}}])[0]
        self.assertFalse(o.ok)
        with mock.patch("app.gcal.busy_between", return_value=[]), mock.patch("app.gcal.create_event", side_effect=RuntimeError("quota")):
            o = engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "14:00", "name": "R"}}])[0]
        self.assertTrue(o.ok)
        self.assertIn("quota", Booking.objects.get().calendar_error)

    def test_email_conversation_gets_customer_email(self):
        conv = Conversation.objects.create(platform="email", email_channel=self.em, sender="Sam <sam@x.com>")
        t = tomorrow_at(10)
        engine.apply_actions(conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "10:00", "name": "Sam"}}])
        self.assertEqual(Booking.objects.get().customer_email, "sam@x.com")


@override_settings(DEFAULT_FROM_EMAIL="bookings@hameeda.test")
class CustomerEmailTests(Base):
    def _book(self, conv=None, hour=17, **extra):
        t = tomorrow_at(hour)
        data = {"date": f"{t:%Y-%m-%d}", "time": f"{hour}:00", "name": "Ravi", "property": "3BHK Sector 66", **extra}
        return engine.apply_actions(conv or self.conv, [{"type": "BOOK", "data": data}])[0]

    def _ics(self, m):
        return [a for a in m.alternatives if a[1].startswith("text/calendar")][0][0].replace("\r\n ", "")

    def test_booking_emails_customer_with_invite_and_google_link(self):
        from django.core import mail
        self.assertTrue(self._book(email="ravi@example.com").ok)
        b = Booking.objects.get()
        self.assertEqual(b.customer_email, "ravi@example.com")
        to_customer = [m for m in mail.outbox if m.to == ["ravi@example.com"]]
        self.assertEqual(len(to_customer), 1)
        m = to_customer[0]
        self.assertIn("Your visit is booked", m.subject)
        self.assertEqual(m.reply_to, ["agent@example.com"])
        self.assertIn("calendar.google.com/calendar/render?action=TEMPLATE", m.body)
        ics = self._ics(m)
        self.assertIn("METHOD:REQUEST", ics); self.assertIn(f"UID:hameeda-booking-{b.pk}@", ics)
        self.assertIn("mailto:ravi@example.com", ics)
        self.assertEqual([a[0] for a in m.attachments], ["invite.ics"])
        raw = m.message().as_string()
        self.assertIn("text/calendar; charset=\"utf-8\"; method=\"REQUEST\"", raw)

    def test_no_email_no_customer_mail_and_bad_email_ignored(self):
        from django.core import mail
        self._book(email="not-an-email")
        self.assertEqual(Booking.objects.get().customer_email, "")
        self.assertFalse([m for m in mail.outbox if m.to != ["agent@example.com"]])

    def test_reschedule_and_cancel_keep_same_uid(self):
        from django.core import mail
        self._book(email="ravi@example.com", hour=11)
        t = tomorrow_at(15)
        engine.apply_actions(self.conv, [{"type": "RESCHEDULE", "data": {"date": f"{t:%Y-%m-%d}", "time": "15:00"}}])
        engine.apply_actions(self.conv, [{"type": "CANCEL", "data": {}}])
        msgs = [m for m in mail.outbox if m.to == ["ravi@example.com"]]
        self.assertEqual(len(msgs), 3)
        self.assertIn("moved", msgs[1].subject); self.assertIn("cancelled", msgs[2].subject)
        uids = {[l for l in self._ics(m).splitlines() if l.startswith("UID:")][0] for m in msgs}
        self.assertEqual(len(uids), 1)
        self.assertIn("METHOD:CANCEL", self._ics(msgs[2]))

    def test_email_given_after_booking_with_update(self):
        from django.core import mail
        self._book()
        self.assertFalse([m for m in mail.outbox if m.to != ["agent@example.com"]])
        clean, acts = engine.extract_actions('Sending it now!\n[[UPDATE {"email":"late@example.com"}]]')
        self.assertEqual(clean, "Sending it now!")
        self.assertTrue(engine.apply_actions(self.conv, acts)[0].ok)
        self.assertEqual(Booking.objects.get().customer_email, "late@example.com")
        self.assertEqual(len([m for m in mail.outbox if m.to == ["late@example.com"]]), 1)

    def test_google_guest_invite_means_no_duplicate_ics(self):
        from django.core import mail
        CalendarConnection.objects.create(user=self.user, access_token="a", refresh_token="r")
        with mock.patch("app.gcal.create_event", return_value=("ev1", "https://cal/ev1")), \
             mock.patch("app.gcal.delete_event"), mock.patch("app.gcal.busy_between", return_value=[]):
            self._book(email="ravi@example.com")
            engine.apply_actions(self.conv, [{"type": "CANCEL", "data": {}}])
        msgs = [m for m in mail.outbox if m.to == ["ravi@example.com"]]
        self.assertEqual(len(msgs), 2)
        for m in msgs:
            self.assertFalse(m.attachments)
            self.assertFalse([a for a in m.alternatives if a[1].startswith("text/calendar")])
        self.assertIn("Google Calendar invite has also been sent", msgs[0].body)

    def test_dashboard_cancel_emails_customer(self):
        from django.core import mail
        self._book(email="ravi@example.com")
        b = Booking.objects.get()
        r = self.c.post(f"/api/bookings/{b.id}/", {"action": "cancel"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue([m for m in mail.outbox if m.to == ["ravi@example.com"] and "cancelled" in m.subject])

    def test_smtp_failure_does_not_block_booking(self):
        with mock.patch("app.booking_emails._InviteEmail.send", side_effect=OSError("smtp down")):
            self.assertTrue(self._book(email="ravi@example.com").ok)
        self.assertEqual(Booking.objects.count(), 1)

    def test_prompt_asks_for_email(self):
        p = engine.bookings_prompt(self.conv, "whatsapp")
        self.assertIn("email address", p); self.assertIn('"email":', p); self.assertIn("[[UPDATE", p)


def fake_model(reply):
    seq = list(reply) if isinstance(reply, list) else None
    calls = []

    def f(messages):
        calls.append(messages)
        return seq.pop(0) if seq else reply
    f.calls = calls
    return f


@override_settings(OPENROUTER_API_KEY="k")
class AIReplyTests(Base):
    def reply(self, platform, history, model, **kw):
        from . import utils_ai
        with fake_llm(model):
            return utils_ai.generate_ai_reply(history, self.user, platform=platform, **kw)

    def test_signature_on_first_reply_every_channel_but_not_later(self):
        Property.objects.create(owner=self.user, title="2BHK Sector 20", description="d", price=5000000, property_type="apartment",
                                listing_type="sale", area_sqft=1100, address="Sector 20", city="Chandigarh", state="CH", pincode="160020")
        for platform in ("email", "instagram", "whatsapp", None):
            out = self.reply(platform, [{"role": "user", "content": "hi"}], fake_model("Hello! How can I help?"))
            self.assertTrue(out.endswith("Best,\nAsha from Demo Estates"), (platform, out))
            later = self.reply(platform, [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello!\n\nBest,\nAsha from Demo Estates"},
                                          {"role": "user", "content": "price?"}], fake_model("It is 50 lakh."))
            self.assertEqual(later, "It is 50 lakh.")

    def test_booking_line_is_hidden_saved_and_signed(self):
        t = tomorrow_at(17)
        model = fake_model(f'Great, your visit is booked for tomorrow at 5 PM.\n[[BOOK {{"date":"{t:%Y-%m-%d}","time":"17:00","name":"Ravi","property":"3BHK"}}]]')
        out = self.reply("whatsapp", [{"role": "user", "content": "book 5pm tomorrow"}], model, conversation=self.conv)
        self.assertNotIn("[[", out); self.assertIn("booked", out); self.assertTrue(out.endswith("Asha from Demo Estates"))
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(len(model.calls), 1)
        self.assertIn("VISITS:", model.calls[0][0]["content"])

    def test_failed_booking_asks_ai_for_new_reply_and_never_claims_booked(self):
        past = timezone.localtime() - timedelta(days=2)
        model = fake_model([f'Booked! [[BOOK {{"date":"{past:%Y-%m-%d}","time":"10:00","name":"R"}}]]', "That time has passed. Would tomorrow at 11 work?"])
        out = self.reply("instagram", [{"role": "user", "content": "book"}], model, conversation=Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="u9"))
        self.assertIn("tomorrow", out); self.assertNotIn("Booked", out)
        self.assertEqual(Booking.objects.count(), 0)
        self.assertIn("SYSTEM NOTE", model.calls[1][-1]["content"])

    def test_test_chat_strips_line_without_booking(self):
        out = self.reply(None, [{"role": "user", "content": "x"}], fake_model('ok [[BOOK {"date":"2030-01-01","time":"10:00","name":"x"}]]'))
        self.assertNotIn("[[", out); self.assertEqual(Booking.objects.count(), 0)


class ReminderTests(Base):
    def test_planner_gets_meeting_and_fallback_reminder_scheduled(self):
        from . import followups
        t = tomorrow_at(17)
        engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "17:00", "name": "Ravi", "property": "3BHK Sector 66"}}])
        WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="book")
        seen = {}

        def planner(history, **kw):
            seen.update(kw); return {"followup": False}
        with mock.patch.object(followups, "analyze_followup_need", planner):
            fu = followups.schedule_followup(self.conv, "whatsapp", [{"role": "user", "content": "book"}])
        self.assertIn("3BHK Sector 66", seen["booking_note"])
        self.assertIsNotNone(fu)
        self.assertLess(fu.scheduled_for, t - timedelta(minutes=29))
        self.assertIn("3BHK Sector 66", fu.message)

    def test_morning_visit_reminder_is_evening_before(self):
        from . import followups
        t = tomorrow_at(9, days=3)
        b = Booking.objects.create(user=self.user, conversation=self.conv, platform="whatsapp", customer_name="Ravi Kumar", start_at=t)
        d = followups._meeting_reminder(b, timezone.now())
        loc = timezone.localtime(d["send_at"])
        self.assertEqual((loc.hour, (loc.date() - t.date()).days), (19, -1))
        self.assertIn("Hi Ravi", d["message"])


class DashboardTests(Base):
    def make_convs(self, n=45):
        for i in range(n):
            plat = ("whatsapp", "instagram", "email")[i % 3]
            kw = {"whatsapp": {"whatsapp_channel": self.wa}, "instagram": {"instagram_channel": self.ig}, "email": {"email_channel": self.em}}[plat]
            c = Conversation.objects.create(platform=plat, sender=f"s{i}", sender_username=f"Person {i}", **kw)
            M = {"whatsapp": WhatsAppMessage, "instagram": InstagramMessage, "email": EmailMessage}[plat]
            M.objects.create(conversation=c, sender="cust", body=f"hello {i} price" if i % 2 == 0 else f"hi {i}", lead_status="Hot" if i % 2 == 0 else "Cold")

    def test_pagination_filters_search_leads(self):
        self.make_convs(45)
        d = self.c.get("/in/api/conversations/?per_page=20").json()
        self.assertEqual((d["total"], d["pages"], len(d["rows"])), (46, 3, 20))
        self.assertEqual(d["counts"], {"all": 46, "email": 15, "instagram": 15, "whatsapp": 16})
        d3 = self.c.get("/in/api/conversations/?per_page=20&page=3").json(); self.assertEqual(len(d3["rows"]), 6)
        self.assertEqual(self.c.get("/in/api/conversations/?page=99").json()["page"], 3)
        w = self.c.get("/in/api/conversations/?platform=whatsapp&per_page=50").json()
        self.assertTrue(all(r["platform"] == "whatsapp" for r in w["rows"])); self.assertEqual(w["total"], 16)
        h = self.c.get("/in/api/conversations/?lead=hot&per_page=50").json()
        self.assertEqual(h["total"], 23); self.assertTrue(all(r["lead"] == "Hot" for r in h["rows"]))
        s = self.c.get("/in/api/conversations/?q=Person 7").json(); self.assertEqual(s["total"], 1)
        s = self.c.get("/in/api/conversations/?q=hello 4&per_page=50").json(); self.assertGreaterEqual(s["total"], 1)
        ts = [r["ts"] for r in self.c.get("/in/api/conversations/?per_page=50").json()["rows"]]
        self.assertEqual(ts, sorted(ts, reverse=True))

    def test_other_users_conversations_not_visible_or_deletable(self):
        other = User.objects.create_user("o", "o@x.com", "pw12345678")
        UserProfile.objects.create(user=other, country="in", language="en", language_chosen=True)
        ch = WhatsAppChannel.objects.create(user=other, waba_id="2", phone_number_id="p2", access_token="t")
        theirs = Conversation.objects.create(platform="whatsapp", whatsapp_channel=ch, sender="x")
        self.assertEqual(self.c.get("/in/api/conversations/").json()["total"], 1)
        r = self.c.post("/in/api/conversations/delete/", {"ids": [theirs.id]}).json(); self.assertEqual(r["deleted"], 0)
        self.assertTrue(Conversation.objects.filter(id=theirs.id).exists())

    def test_delete_conversations_keeps_bookings(self):
        self.make_convs(3)
        t = tomorrow_at(10)
        engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "10:00", "name": "R"}}])
        FollowUp.objects.create(conversation=self.conv, platform="whatsapp", scheduled_for=timezone.now() + timedelta(hours=3), message="x")
        ids = list(Conversation.objects.values_list("id", flat=True))
        r = self.c.post("/in/api/conversations/delete/", {"ids": ids}).json()
        self.assertEqual(r["deleted"], 4)
        self.assertEqual((Conversation.objects.count(), FollowUp.objects.count(), WhatsAppMessage.objects.count()), (0, 0, 0))
        self.assertEqual(Booking.objects.count(), 1); self.assertIsNone(Booking.objects.get().conversation)
        self.assertEqual(self.c.post("/in/api/conversations/delete/", {}).status_code, 400)

    def test_pages_render_and_sidebar_marks_leads(self):
        self.make_convs(2)
        conv_page = self.c.get("/in/conversations/").content.decode()
        leads_page = self.c.get("/in/conversations/?lead=hot").content.decode()

        def on(html, label):
            import re
            return [m for m in re.findall(r'<a href="[^"]*" class="on"><i class="[^"]*"></i><span>([^<]*)</span>', html)]
        self.assertEqual(on(conv_page, ""), ["Conversations"])
        self.assertEqual(on(leads_page, ""), ["Leads"])
        thread = self.c.get(f"/in/conversation/{self.conv.id}/").content.decode()
        self.assertEqual(on(thread, ""), ["Conversations"])
        for url in ("/in/dashboard/", "/in/bookings/", "/in/settings/calendar/", "/in/addons/", "/in/upload/csv/", "/in/property/add/",
                    "/in/my-profile/", "/in/connections/", "/in/analytics/"):
            self.assertEqual(self.c.get(url).status_code, 200, url)
        self.assertEqual(on(self.c.get("/in/bookings/").content.decode(), ""), ["Booking Meets"])

    def test_api_live_has_bookings_and_counts(self):
        t = tomorrow_at(10)
        engine.apply_actions(self.conv, [{"type": "BOOK", "data": {"date": f"{t:%Y-%m-%d}", "time": "10:00", "name": "Ravi", "property": "P"}}])
        d = self.c.get("/in/api/live/?days=7").json()
        self.assertEqual(d["bookings"]["counts"]["upcoming"], 1); self.assertEqual(d["bookings"]["rows"][0]["name"], "Ravi")
        self.assertIn("whatsapp", d["channel_counts"])

    def test_bookings_api_filters_pages_and_actions(self):
        for i in range(17):
            Booking.objects.create(user=self.user, conversation=self.conv, platform="whatsapp" if i % 2 else "email", customer_name=f"C{i}",
                                   start_at=timezone.now() + timedelta(days=1, hours=i))
        Booking.objects.create(user=self.user, customer_name="Old", start_at=timezone.now() - timedelta(days=3), platform="instagram")
        d = self.c.get("/in/api/bookings/").json()
        self.assertEqual((d["total"], d["pages"], len(d["rows"]), d["counts"]["upcoming"], d["counts"]["past"]), (17, 2, 15, 17, 1))
        self.assertEqual(self.c.get("/in/api/bookings/?status=past").json()["rows"][0]["name"], "Old")
        self.assertEqual(self.c.get("/in/api/bookings/?platform=email").json()["total"], 9)
        self.assertEqual(self.c.get("/in/api/bookings/?q=C16").json()["total"], 1)
        bid = d["rows"][0]["id"]
        self.assertTrue(self.c.post(f"/in/api/bookings/{bid}/", {"action": "cancel"}).json()["ok"])
        self.assertEqual(Booking.objects.get(id=bid).status, "cancelled")
        self.assertTrue(self.c.post(f"/in/api/bookings/{bid}/", {"action": "delete"}).json()["deleted"])
        other = User.objects.create_user("o2", "o2@x.com", "pw12345678")
        ob = Booking.objects.create(user=other, customer_name="X", start_at=timezone.now() + timedelta(days=2))
        self.assertEqual(self.c.post(f"/in/api/bookings/{ob.id}/", {"action": "delete"}).status_code, 404)

    @override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec")
    def test_calendar_page_states_and_gmail_callback_dispatch(self):
        self.assertIn(b"Connect Google Calendar", self.c.get("/in/settings/calendar/").content)
        CalendarConnection.objects.create(user=self.user, access_token="a", refresh_token="r", google_account="me@gmail.com")
        page = self.c.get("/in/settings/calendar/").content
        self.assertIn(b"me@gmail.com", page); self.assertIn(b"Disconnect", page)
        with mock.patch("requests.post"):
            self.c.post("/in/calendar/disconnect/")
        self.assertFalse(CalendarConnection.objects.exists())
        s = self.c.session; s["gcal_oauth_state"] = "abc"; s.save()
        with mock.patch("app.views_booking._calendar_callback", return_value=__import__("django.http", fromlist=["x"]).HttpResponse("cal")) as cal:
            self.assertEqual(self.c.get("/gmail/callback/?state=abc&code=1").content, b"cal"); cal.assert_called_once()
        r = self.c.get("/gmail/callback/?state=other&code=1")
        self.assertEqual(r.status_code, 302)


@override_settings(MEDIA_ROOT=TMP_MEDIA, MAX_PROPERTY_IMAGES=3, MAX_IMAGE_MB=1)
class UploadTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass(); shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    FORM = {"title": "Nice 3BHK", "description": "d", "listing_type": "sale", "property_type": "apartment", "status": "available",
            "price": "7500000", "area_sqft": "1500", "city": "Mohali", "state": "Punjab", "country": "India"}

    def post(self, files, url="/in/property/add/", **extra):
        data = {**self.FORM, **extra}
        if files:
            data["images"] = files
        return self.c.post(url, data)

    def test_add_property_with_photos_and_limit(self):
        files = [SimpleUploadedFile(f"{i}.png", PNG, "image/png") for i in range(5)]
        r = self.post(files)
        p = Property.objects.get(title="Nice 3BHK")
        self.assertEqual(r.status_code, 302); self.assertEqual(p.images.count(), 3)
        self.assertEqual(float(p.price_per_sqft), 5000.0)
        page = self.c.get(f"/in/view/{p.uuid}/").content.decode()
        for img in p.images.all():
            self.assertIn(img.image.url, page)
        self.assertIn('property="og:image" content="http://testserver/media/', page)
        self.assertEqual(self.c.get(p.images.first().image.url).status_code, 200)
        self.assertEqual(len(p.photo_urls()), 3); self.assertEqual(p.cover_url(), p.images.first().image.url)

    def test_rejects_fake_and_oversized_images(self):
        files = [SimpleUploadedFile("a.png", b"<html><script>alert(1)</script></html>" + b"x" * 40, "image/png"),
                 SimpleUploadedFile("b.jpg", JPG + b"\x00" * (1024 * 1024 + 10), "image/jpeg"),
                 SimpleUploadedFile("c.jpg", JPG, "image/jpeg")]
        self.post(files)
        p = Property.objects.get(title="Nice 3BHK")
        self.assertEqual([i.image.name.rsplit(".", 1)[-1] for i in p.images.all()], ["jpg"])
        self.assertEqual(p.images.count(), 1)

    def test_edit_remove_and_delete_cleans_files(self):
        import os
        self.post([SimpleUploadedFile("a.png", PNG, "image/png"), SimpleUploadedFile("b.png", PNG, "image/png")])
        p = Property.objects.get(title="Nice 3BHK"); first, second = list(p.images.all())
        path = first.image.path; self.assertTrue(os.path.exists(path))
        self.post([SimpleUploadedFile("c.png", PNG, "image/png")], url=f"/in/property/{p.uuid}/edit/", remove_images=[first.id])
        self.assertFalse(os.path.exists(path)); self.assertEqual(p.images.count(), 2)
        paths = [i.image.path for i in p.images.all()]
        self.c.post("/in/delete-properties/", {"all": "1"})
        self.assertFalse(Property.objects.exists()); self.assertFalse(PropertyImage.objects.exists())
        self.assertFalse(any(os.path.exists(x) for x in paths))

    def test_cannot_edit_someone_elses_property(self):
        other = User.objects.create_user("o3", "o3@x.com", "pw12345678")
        UserProfile.objects.create(user=other, country="in", language="en", language_chosen=True)
        p = Property.objects.create(owner=other, title="X", description="", price=1, property_type="plot", listing_type="sale", area_sqft=1, address="", city="c", state="s", pincode="1")
        self.assertEqual(self.c.get(f"/in/property/{p.uuid}/edit/").status_code, 404)

    def test_property_list_json_has_thumbnail(self):
        self.post([SimpleUploadedFile("a.png", PNG, "image/png")])
        d = self.c.get("/in/get-properties/").json()
        self.assertTrue(d[0]["image"].startswith("/media/properties/"))

    def test_profile_photo_upload_replace_remove(self):
        import os
        r = self.c.post("/in/my-profile/", {"display_name": "Asha", "photo": SimpleUploadedFile("me.jpg", JPG, "image/jpeg"), "is_public": "on"})
        prof = AgentProfile.objects.get(user=self.user); self.assertTrue(prof.photo); old = prof.photo.path
        self.assertEqual(prof.photo_src, prof.photo.url)
        self.c.post("/in/my-profile/", {"display_name": "Asha", "photo": SimpleUploadedFile("me2.png", PNG, "image/png"), "is_public": "on"})
        prof.refresh_from_db(); self.assertFalse(os.path.exists(old)); self.assertTrue(prof.photo.name.endswith(".png"))
        page = self.c.get("/in" + prof.get_absolute_url()).content.decode(); self.assertIn(prof.photo.url, page)
        self.c.post("/in/my-profile/", {"display_name": "Asha", "remove_photo": "1", "is_public": "on"})
        prof.refresh_from_db(); self.assertFalse(prof.photo); self.assertEqual(prof.photo_src, "")
        self.c.post("/in/my-profile/", {"display_name": "Asha", "photo": SimpleUploadedFile("x.jpg", b"not an image at all!!", "image/jpeg"), "is_public": "on"})
        prof.refresh_from_db(); self.assertFalse(prof.photo)


@override_settings(OPENROUTER_API_KEY="k")
class ChatFlowTests(Base):

    def run_task(self, task, conv, msg_model, text, model_reply, sender):
        from hameeda.channels.tasks import reply_turn
        msg = msg_model.objects.create(conversation=conv, sender=sender, body=text)
        with fake_llm(fake_model(model_reply)), self.captureOnCommitCallbacks(execute=True):
            return reply_turn(conv.id, msg.id)

    def test_whatsapp_booking_end_to_end(self):
        t = tomorrow_at(17)
        reply = f'Done! Your visit to 3BHK Sector 66 is booked for tomorrow at 5 PM.\n[[BOOK {{"date":"{t:%Y-%m-%d}","time":"17:00","name":"Ravi","property":"3BHK Sector 66"}}]]'
        with fake_sends("wamid.1") as sends:
            self.assertEqual(self.run_task("process_whatsapp_message", self.conv, WhatsAppMessage, "Book 5pm tomorrow, I am Ravi", reply, "919812345678"), "replied")
        sent = sends["whatsapp"].call_args[0][0].payload["text"]
        self.assertNotIn("[[", sent); self.assertTrue(sent.endswith("Asha from Demo Estates"))
        b = Booking.objects.get(); self.assertEqual((b.customer_name, b.customer_phone), ("Ravi", "+919812345678"))
        saved = WhatsAppMessage.objects.filter(sender="agent").get().body
        self.assertNotIn("[[", saved)
        fu = FollowUp.objects.get()
        self.assertEqual(fu.platform, "whatsapp"); self.assertLess(fu.scheduled_for, b.start_at)
        model = fake_model("Sure, see you tomorrow at 5.")
        msg = WhatsAppMessage.objects.create(conversation=self.conv, sender="919812345678", body="what time again?")
        from hameeda.channels.tasks import reply_turn
        with fake_llm(model), fake_sends("w2") as sends2, self.captureOnCommitCallbacks(execute=True):
            reply_turn(self.conv.id, msg.id)
        self.assertIn("MEETINGS ALREADY BOOKED", model.calls[0][0]["content"])
        self.assertEqual(sends2["whatsapp"].call_args[0][0].payload["text"], "Sure, see you tomorrow at 5.")

    def test_instagram_first_reply_signed(self):
        conv = Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="u1", sender_username="sam")
        with fake_sends("mid.1") as sends:
            self.run_task("process_instagram_message", conv, InstagramMessage, "hi", "Hey! How can I help?", "u1")
        self.assertEqual(sends["instagram"].call_args[0][0].payload["text"], "Hi, I'm Asha, the assistant for this property office.\nHow can I help?\n\nBest,\nAsha from Demo Estates")


@override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec", GOOGLE_REDIRECT_URI="https://example.com/gmail/callback/")
class CalendarConnectTests(Base):
    def test_connect_redirects_to_google_with_calendar_scope_only(self):
        r = self.c.get("/in/calendar/connect/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("https://accounts.google.com/"))
        from urllib.parse import parse_qs, urlparse
        self.assertEqual(parse_qs(urlparse(r["Location"]).query)["scope"], ["https://www.googleapis.com/auth/calendar.events"])
        self.assertTrue(self.c.session["gcal_oauth_state"])

    def test_callback_saves_connection(self):
        from datetime import datetime
        s = self.c.session; s["gcal_oauth_state"] = "st"; s["gcal_code_verifier"] = "v"; s.save()

        class Flow:
            credentials = mock.Mock(token="acc", refresh_token="ref", expiry=datetime(2030, 1, 1))
            def fetch_token(self, **kw): self.kw = kw
        with mock.patch("app.integrations.google_flow", return_value=Flow()), \
             mock.patch("app.gcal._service", return_value=object()), mock.patch("app.gcal.account_label", return_value="agent@gmail.com"):
            r = self.c.get("/gmail/callback/?state=st&code=abc")
        self.assertEqual(r.status_code, 302)
        conn = CalendarConnection.objects.get(user=self.user)
        self.assertEqual((conn.refresh_token, conn.google_account, conn.active), ("ref", "agent@gmail.com", True))
        self.assertNotIn("gcal_oauth_state", self.c.session)

    def test_gcal_event_body(self):
        from . import gcal
        t = tomorrow_at(15)
        b = Booking.objects.create(user=self.user, customer_name="Ravi", customer_email="r@x.com", customer_phone="+91981", property_title="Villa 9",
                                   start_at=t, duration_minutes=45, platform="email", notes="parking")
        body = gcal._body(b)
        self.assertEqual(body["summary"], "Villa 9 - Ravi"); self.assertEqual(body["attendees"][0]["email"], "r@x.com")
        self.assertIn("+91981", body["description"]); self.assertEqual(body["start"]["timeZone"], "Asia/Kolkata")
        self.assertEqual(body["end"]["dateTime"][:16], (t + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M"))


class InstagramNameTests(Base):
    def _ig(self, **kw):
        return Conversation.objects.create(platform="instagram", instagram_channel=self.ig, sender="17841400000000", **kw)

    def test_display_name_rules(self):
        self.assertEqual(self._ig(sender_name="Priya Sharma", sender_username="priya_s").display_name, "Priya Sharma (priya_s)")
        self.assertEqual(self._ig(sender_username="priya_s").display_name, "priya_s")
        self.assertEqual(self._ig(sender_name="Priya").display_name, "Priya")
        self.assertEqual(self._ig(sender_name="priya_s", sender_username="Priya_S").display_name, "priya_s")
        self.assertEqual(self._ig().display_name, "Instagram User (000000)")
        self.assertEqual(self.conv.display_name, "Ravi")

    def test_dashboard_api_shows_name_and_username(self):
        c = self._ig(sender_name="Priya Sharma", sender_username="priya_s")
        rows = self.c.get("/in/api/conversations/?platform=instagram").json()["rows"]
        self.assertEqual([r["name"] for r in rows if r["id"] == c.id], ["Priya Sharma (priya_s)"])
        self.assertTrue(self.c.get("/in/api/conversations/?q=sharma").json()["rows"])

    def test_profile_fetch_falls_back_to_username(self):
        from django.core.cache import cache

        from hameeda.channels.instagram.adapter import adapter
        from hameeda.core.http import UpstreamError
        cache.clear()
        ok = mock.Mock(); ok.json.return_value = {"name": "Priya Sharma", "username": "priya_s"}
        with mock.patch("hameeda.channels.instagram.adapter.client") as client:
            client.return_value.request.return_value = ok
            self.assertEqual(adapter.profile(self.ig, "1"), {"name": "Priya Sharma", "username": "priya_s"})
            only = mock.Mock(); only.json.return_value = {"username": "priya_s"}
            client.return_value.request.side_effect = [UpstreamError("field name not allowed", status=400), only]
            self.assertEqual(adapter.profile(self.ig, "2"), {"username": "priya_s"})
            client.return_value.request.side_effect = UpstreamError("down", retryable=True)
            self.assertEqual(adapter.profile(self.ig, "3"), {})
            headers = client.return_value.request.call_args.kwargs["headers"]
            self.assertTrue(headers["Authorization"].startswith("Bearer "))

    @override_settings(META_APP_SECRET="s3cret")
    @mock.patch("hameeda.channels.debounce.schedule")
    @mock.patch("hameeda.channels.instagram.adapter.InstagramAdapter.profile", return_value={"name": "Priya Sharma", "username": "priya_s"})
    def test_webhook_stores_name_and_username(self, prof, task):
        import hashlib
        import hmac
        def post(b):
            raw = json.dumps(b).encode()
            sig = "sha256=" + hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
            return Client().post("/webhooks/instagram", raw, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=sig)
        body = {"entry": [{"id": "pg1", "messaging": [{"sender": {"id": "555"}, "message": {"mid": "m1", "text": "hi"}}]}]}
        self.assertEqual(Client().post("/webhooks/instagram", json.dumps(body), content_type="application/json").status_code, 403)
        r = post(body)
        self.assertEqual(r.status_code, 200)
        conv = Conversation.objects.get(sender="555")
        self.assertEqual((conv.sender_name, conv.sender_username), ("Priya Sharma", "priya_s"))
        self.assertEqual(conv.display_name, "Priya Sharma (priya_s)")
        body["entry"][0]["messaging"][0]["message"]["mid"] = "m2"
        post(body)
        self.assertEqual(prof.call_count, 1)
