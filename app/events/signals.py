from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Event


@receiver(post_save, sender=Event)
@signal_ignore_fixture
def mark_notifications_read_when_reviewed(sender, instance, created, **kwargs):
    if not created and instance.status != Event.STATUS_PROPOSED:
        Notification.objects.filter(app="events", key=instance.pk).mark_read()


@receiver(post_delete, sender=Event)
def remove_notifications_when_deleted(sender, instance, **kwargs):
    Notification.objects.filter(app="events", key=instance.pk).delete()
