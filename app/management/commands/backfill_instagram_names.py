import time

from django.core.management.base import BaseCommand

from app.models import Conversation
from hameeda.channels.instagram.adapter import adapter


class Command(BaseCommand):
    help = "Fetch Instagram full names / usernames for existing conversations."

    def add_arguments(self, p):
        p.add_argument("--all", action="store_true", help="Refresh every Instagram conversation.")

    def handle(self, *a, **o):
        qs = Conversation.objects.filter(platform="instagram").select_related("instagram_channel")
        found = missing = 0
        for c in qs:
            if not o["all"] and c.sender_username and c.sender_name:
                continue
            ch = c.instagram_channel
            if not ch:
                continue
            prof = adapter.profile(ch, c.sender)
            ch_fields = []
            if prof.get("username") and (o["all"] or not c.sender_username):
                c.sender_username = prof["username"][:255]; ch_fields.append("sender_username")
            if prof.get("name") and (o["all"] or not c.sender_name):
                c.sender_name = prof["name"][:255]; ch_fields.append("sender_name")
            if ch_fields:
                c.save(update_fields=ch_fields)
                found += 1
                self.stdout.write(f"#{c.id}: {c.display_name}")
            else:
                missing += 1
            time.sleep(0.2)
        self.stdout.write(self.style.SUCCESS(f"{found} updated, {missing} not shared by Instagram."))
