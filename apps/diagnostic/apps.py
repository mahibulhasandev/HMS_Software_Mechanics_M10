from django.apps import AppConfig


class DiagnosticConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.diagnostic"
    verbose_name = "Diagnostic Management"

    def ready(self):
        from . import signals  # noqa: F401