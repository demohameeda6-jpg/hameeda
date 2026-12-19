from django.db import connection
from django.test import TestCase, override_settings

from app.models import WhatsAppChannel
from hameeda.core import crypto, ratelimit
from hameeda.core.audit import record, verify_chain
from hameeda.core.circuit import CircuitBreaker
from hameeda.core.models import AuditLog
from hameeda.core.observability import scrub
from hameeda.core.tenancy import can, org_for_user
from hameeda.core.validators import normalize_phone

from .base import PlatformBase


class CryptoTests(TestCase):
    def tearDown(self):
        crypto.Keyring.reset()

    def test_roundtrip_and_tamper(self):
        tok = crypto.encrypt("EAAG-secret-token")
        self.assertTrue(tok.startswith("enc:v1:"))
        self.assertEqual(crypto.decrypt(tok), "EAAG-secret-token")
        self.assertNotEqual(crypto.encrypt("x"), crypto.encrypt("x"))
        broken = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt(broken)

    def test_rotation_keeps_old_ciphertext_readable(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=["old-key-material"]):
            crypto.Keyring.reset()
            old = crypto.encrypt("hello")
        with override_settings(FIELD_ENCRYPTION_KEYS=["new-key-material", "old-key-material"]):
            crypto.Keyring.reset()
            self.assertEqual(crypto.decrypt(old), "hello")
            self.assertTrue(crypto.needs_rotation(old))
            self.assertFalse(crypto.needs_rotation(crypto.rotate(old)))

    def test_secret_hashing(self):
        h = crypto.hash_secret("abc")
        self.assertTrue(crypto.verify_secret("abc", h))
        self.assertFalse(crypto.verify_secret("abd", h))


class EncryptedFieldTests(PlatformBase):
    def test_token_is_ciphertext_in_the_database(self):
        with connection.cursor() as c:
            c.execute("SELECT access_token FROM app_whatsappchannel WHERE id = %s", [self.wa.pk])
            raw = c.fetchone()[0]
        self.assertTrue(raw.startswith("enc:v1:"))
        self.assertNotIn("tok", raw)
        self.assertEqual(WhatsAppChannel.objects.get(pk=self.wa.pk).access_token, "tok")


class TenancyTests(PlatformBase):
    def test_every_user_gets_an_owner_org(self):
        org = org_for_user(self.user)
        self.assertEqual(org.owner, self.user)
        self.assertTrue(can(self.user, org, "billing.manage"))

    def test_roles(self):
        from django.contrib.auth.models import User

        from hameeda.core.models import Membership
        org = org_for_user(self.user)
        viewer = User.objects.create_user("v", "v@example.com", "Very-Long-Pass-123")
        Membership.objects.create(org=org, user=viewer, role="viewer")
        self.assertTrue(can(viewer, org, "conversation.view"))
        self.assertFalse(can(viewer, org, "conversation.reply"))
        self.assertFalse(can(viewer, org, "channel.manage"))


class AuditTests(PlatformBase):
    def test_hash_chain_detects_tampering(self):
        org = org_for_user(self.user)
        record("a.one", org=org, actor=self.user, token="should-not-be-stored")
        record("a.two", org=org, actor=self.user)
        ok, _ = verify_chain(org)
        self.assertTrue(ok)
        row = AuditLog.objects.filter(org=org, action="a.one").first()
        self.assertEqual(row.meta["token"], "***")
        AuditLog.objects.filter(pk=row.pk).update(action="a.forged")
        ok, bad = verify_chain(org)
        self.assertFalse(ok)
        self.assertEqual(bad, row.pk)


class RateLimitTests(TestCase):
    def test_sliding_window(self):
        from hameeda.core.redis_client import get_redis
        get_redis().flushall()
        results = [ratelimit.hit("t:1", 3, 60).allowed for _ in range(5)]
        self.assertEqual(results, [True, True, True, False, False])

    def test_otp_endpoint_is_throttled(self):
        from hameeda.core.redis_client import get_redis
        get_redis().flushall()
        codes = [self.client.post("/login/send-otp/", {"email": "a@b.com"}).status_code for _ in range(7)]
        self.assertIn(429, codes)


class CircuitTests(TestCase):
    def test_opens_and_half_opens(self):
        from hameeda.core.redis_client import get_redis
        get_redis().flushall()
        cb = CircuitBreaker("t", failure_threshold=2, cooldown_s=0)
        cb.record_failure()
        cb.record_failure()
        self.assertIn(cb.state(), ("open", "half_open"))
        self.assertTrue(cb.allow())
        cb.record_success()
        self.assertEqual(cb.state(), "closed")


class MiscTests(TestCase):
    def test_scrub(self):
        out = scrub("call +91 98765 43210 or mail ravi.k@gmail.com access_token=EAAGabcdefgh123")
        self.assertNotIn("98765", out)
        self.assertNotIn("ravi.k@", out)
        self.assertNotIn("EAAGabcdefgh123", out)

    def test_phone(self):
        self.assertEqual(normalize_phone("098765 43210"), "+919876543210")
        self.assertEqual(normalize_phone("0501234567", "dxb"), "+971501234567")
        self.assertEqual(normalize_phone("abc"), "")

    def test_health(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/metrics").status_code, 404)
