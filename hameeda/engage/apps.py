from django.apps import AppConfig


class EngageConfig(AppConfig):
    name = "hameeda.engage"
    label = "hengage"
    verbose_name = "Hameeda Engagement"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals
