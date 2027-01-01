from django.apps import AppConfig


class Config(AppConfig):
    name = "events"
    verbose_name = "Événements"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
