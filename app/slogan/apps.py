from django.apps import AppConfig


class Config(AppConfig):
    name = "slogan"
    verbose_name = "Slogans"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
