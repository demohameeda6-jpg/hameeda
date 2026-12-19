from django.contrib.auth.models import User
from django.test import TestCase

from app.models import (
    AgentSettings,
    Conversation,
    InstagramChannel,
    Property,
    UserProfile,
    WhatsAppChannel,
)
from hameeda.core.redis_client import get_redis


class PlatformBase(TestCase):
    def setUp(self):
        from unittest import mock

        from hameeda.ai.router import router
        from hameeda.testing import FakeLLM
        get_redis().flushall()
        llm_patch = mock.patch.object(router, "chat", FakeLLM().chat)
        llm_patch.start()
        self.addCleanup(llm_patch.stop)
        self.user = User.objects.create_user("owner", "owner@example.com", "Very-Long-Pass-123")
        UserProfile.objects.create(user=self.user, country="in", language="en", language_chosen=True)
        self.agent = AgentSettings.objects.create(user=self.user, agent_name="Asha", signature="Best,\nAsha")
        self.wa = WhatsAppChannel.objects.create(user=self.user, waba_id="w1", phone_number_id="pn1", access_token="tok",
                                                 display_phone_number="+91 98765 43210")
        self.ig = InstagramChannel.objects.create(user=self.user, ig_user_id="ig1", page_id="pg1", access_token="tok", username="demo")
        self.conv = Conversation.objects.create(platform="whatsapp", whatsapp_channel=self.wa, sender="919812345678")

    def prop(self, **kw):
        data = dict(owner=self.user, title="3BHK Sector 66", description="Corner flat near park with lift", price=8500000,
                    property_type="apartment", listing_type="sale", area_sqft=1600, bedrooms=3, bathrooms=2,
                    address="Sector 66", city="Mohali", state="Punjab", pincode="160062")
        data.update(kw)
        return Property.objects.create(**data)
