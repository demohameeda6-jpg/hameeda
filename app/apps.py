import logging

from django.apps import AppConfig as DjangoAppConfig
from django.db.backends.signals import connection_created

logger = logging.getLogger(__name__)


def _sqlite_wal(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        cur = connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA synchronous=NORMAL;")


class AppConfig(DjangoAppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "app"

    def ready(self):
        connection_created.connect(_sqlite_wal)
        import app.agent_alerts
        import app.tasks
        import app.tasks_followup
