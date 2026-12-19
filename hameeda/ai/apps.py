from django.apps import AppConfig


class AIConfig(AppConfig):
    name = "hameeda.ai"
    label = "hai"
    verbose_name = "Hameeda AI"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals
