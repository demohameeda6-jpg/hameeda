from django.core.management.base import BaseCommand

from hameeda.billing.models import Plan

PLANS = [
    {"code": "starter", "name": "Starter", "price_monthly_inr": 999, "price_monthly_aed": 49, "ai_replies_per_month": 500,
     "cloud_tokens_per_month": 0, "max_channels": 1, "max_properties": 100, "max_seats": 1, "sort": 1},
    {"code": "pro", "name": "Pro", "price_monthly_inr": 2999, "price_monthly_aed": 149, "ai_replies_per_month": 3000,
     "cloud_tokens_per_month": 500_000, "max_channels": 3, "max_properties": 2000, "max_seats": 3, "sort": 2},
    {"code": "agency", "name": "Agency", "price_monthly_inr": 9999, "price_monthly_aed": 449, "ai_replies_per_month": 20000,
     "cloud_tokens_per_month": 5_000_000, "max_channels": 15, "max_properties": 100000, "max_seats": 25, "sort": 3,
     "features": {"api": True, "local_only_privacy": True, "custom_models": True}},
]


class Command(BaseCommand):
    help = "Create or update the default plans."

    def handle(self, **opts):
        for p in PLANS:
            obj, created = Plan.objects.update_or_create(code=p["code"], defaults=p)
            self.stdout.write(f"{'created' if created else 'updated'} {obj.code}")
