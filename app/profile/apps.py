from django.apps import AppConfig


class Config(AppConfig):
    name = "profile"
    verbose_name = "Profils"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
