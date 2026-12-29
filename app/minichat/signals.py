from django.core.cache import cache
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.utils.html import format_html

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Message


@receiver(post_delete, sender=Message)
@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_cached_etag(*args, **kwargs):
    cache.delete("cache-minichat")


def notification_description(message):
    # The following line is commented because it leads to a tiny bug. Indeed, len(urlize3(text) could be greater
    # than len(text), and sometimes greater than 255 chars which is a pain for the field in db and possibly leads to
    # a truncated <a> when displayed.
    # text = smiley(urlize3(message.text))
    return format_html("{} vous a adressé un message : <br/><em>{}</em>", message.user, message.text)


def create_minichat_notification(user, message):
    """
    Send a notification to target user to warn him that someone has
    said his name in the minichat.
    """
    Notification.objects.get_or_create(
        recipient=user,
        title="Minichat",
        description=notification_description(message),
        action=message.get_absolute_url(),
        app="minichat",
        key=message.pk,
    )


@receiver(pre_delete, sender=Message)
def remove_notifications_on_message_deletion(sender, instance, **kwargs):
    """
    Before deletion, remove notifications.
    """
    Notification.objects.filter(app="minichat", key=instance.pk).delete()


@receiver(pre_save, sender=Message)
@signal_ignore_fixture
def change_notifications_on_message_edition(sender, instance, **kwargs):
    """
    If message has changed, remove the old uneeded notifications, update the other ones and add the new ones.
    """
    if instance.pk is None:
        return

    old_message = Message.objects.get(pk=instance.pk)
    old_recipients = set(old_message.parse_anchors())
    new_recipients = set(instance.parse_anchors())

    # The notifications that were read are left untouched
    notifications = Notification.objects.unread().filter(app="minichat", key=old_message.pk)

    # Delete notifications for recipients that were removed
    notifications.filter(recipient__in=old_recipients - new_recipients).delete()

    # Adapt the text of the other ones, for recipients that are still mentioned
    notifications.update(description=notification_description(instance))

    # Create notifications for recipients that were added
    for recipient in new_recipients - old_recipients:
        create_minichat_notification(recipient, instance)


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def send_notifications_on_message_creation(sender, instance, created, **kwargs):
    """
    On saving a new message, send notifications to involved users.
    """
    if created:
        for anchor in instance.parse_anchors():
            create_minichat_notification(anchor, instance)
