from django.apps import AppConfig


class Config(AppConfig):
    name = "notifications"
    verbose_name = "Notifications"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
