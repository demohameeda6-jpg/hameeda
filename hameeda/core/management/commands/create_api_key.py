from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from hameeda.core.apikeys import issue
from hameeda.core.tenancy import org_for_user


class Command(BaseCommand):
    help = "Issue an API key for a user's organization. The secret is printed once."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--name", default="cli")
        parser.add_argument("--scopes", default="conversations:read,properties:*")

    def handle(self, username, name, scopes, **opts):
        user = get_user_model().objects.filter(username=username).first()
        if not user:
            raise CommandError("no such user")
        key, raw = issue(org_for_user(user), name, [s.strip() for s in scopes.split(",") if s.strip()], created_by=user)
        self.stdout.write(self.style.WARNING("Store this now, it will not be shown again:"))
        self.stdout.write(raw)
