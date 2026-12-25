from django.apps import AppConfig


class Config(AppConfig):
    name = "messaging"
    verbose_name = "Messagerie"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
