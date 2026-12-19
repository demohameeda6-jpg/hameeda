from django.contrib.auth.models import User

from app.models import Conversation, Property, WhatsAppChannel
from hameeda.core.apikeys import issue, revoke
from hameeda.core.tenancy import org_for_user

from .base import PlatformBase


class ApiTests(PlatformBase):
    def setUp(self):
        super().setUp()
        self.org = org_for_user(self.user)
        self.key, self.raw = issue(self.org, "test", ["properties:*", "conversations:read"])
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {self.raw}"}

    def test_requires_auth(self):
        self.assertIn(self.client.get("/api/v1/properties/").status_code, (401, 403))

    def test_create_and_list_properties(self):
        r = self.client.post("/api/v1/properties/", {
            "title": "2BHK Zirakpur", "description": "d", "price": "4500000", "property_type": "apartment",
            "listing_type": "sale", "area_sqft": 1000, "address": "VIP Road", "city": "Zirakpur", "state": "Punjab",
            "pincode": "140603"}, content_type="application/json", **self.auth)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["link"].endswith(r.json()["uuid"]))
        rows = self.client.get("/api/v1/properties/?city=zirakpur", **self.auth).json()["results"]
        self.assertEqual(len(rows), 1)

    def test_scope_is_enforced(self):
        r = self.client.post(f"/api/v1/conversations/{self.conv.pk}/send/", {"text": "hi"}, content_type="application/json", **self.auth)
        self.assertEqual(r.status_code, 403)

    def test_tenant_isolation(self):
        other = User.objects.create_user("other", "o@example.com", "Very-Long-Pass-123")
        wa = WhatsAppChannel.objects.create(user=other, waba_id="x", phone_number_id="px", access_token="t")
        theirs = Conversation.objects.create(platform="whatsapp", whatsapp_channel=wa, sender="911")
        Property.objects.create(owner=other, title="Not yours", description="d", price=1, property_type="plot", listing_type="sale",
                                area_sqft=1, address="a", city="c", state="s", pincode="1")
        self.assertEqual(self.client.get(f"/api/v1/conversations/{theirs.pk}/", **self.auth).status_code, 404)
        titles = [p["title"] for p in self.client.get("/api/v1/properties/", **self.auth).json()["results"]]
        self.assertNotIn("Not yours", titles)

    def test_revoked_key(self):
        revoke(self.key)
        self.assertEqual(self.client.get("/api/v1/properties/", **self.auth).status_code, 401)

    def test_session_auth_and_role(self):
        self.client.login(username="owner", password="Very-Long-Pass-123")
        self.assertEqual(self.client.get("/api/v1/conversations/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/usage/").status_code, 200)
