from django.apps import AppConfig


class Config(AppConfig):
    name = "minichat"
    verbose_name = "Minichat"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
