from django.apps import AppConfig


class Config(AppConfig):
    name = "board"
    verbose_name = "Discussions"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
