from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification, invalidate_cached_lists


@receiver(post_delete, sender=Notification)
@receiver(post_save, sender=Notification)
@signal_ignore_fixture
def update_cached_etag(sender, instance, **kwargs):
    invalidate_cached_lists([instance.recipient.username])
