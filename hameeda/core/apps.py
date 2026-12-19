from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "hameeda.core"
    label = "hcore"
    verbose_name = "Hameeda Core"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals
        from .observability import install_log_filters
        install_log_filters()
