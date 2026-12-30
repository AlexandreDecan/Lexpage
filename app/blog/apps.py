from django.apps import AppConfig


class Config(AppConfig):
    name = "blog"
    verbose_name = "Blog"

    def ready(self):
        from . import signals  # noqa: F401 -- Import connects Django signal receivers.
