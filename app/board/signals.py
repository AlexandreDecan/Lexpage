from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.template.defaultfilters import force_escape
from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Flag, Message


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_thread_on_message_creation(sender, created, **kwargs):
    if created:
        message = kwargs["instance"]
        message.thread.last_message = message
        message.thread.number += 1
        message.thread.save()


@receiver(pre_delete, sender=Message)
def update_thread_on_message_deletion(sender, **kwargs):
    message = kwargs["instance"]

    previous = message.previous_message()
    if previous is None:
        Flag.objects.filter(thread=message.thread, message=message).delete()
    else:
        Flag.objects.filter(thread=message.thread, message=message).update(message=previous)

    thread = message.thread

    if thread.last_message == message:
        if previous is not None:
            thread.last_message = previous

    thread.number -= 1
    thread.save()


@receiver(post_delete, sender=Message)
def remove_empty_thread_on_message_deletion(sender, **kwargs):
    message = kwargs["instance"]

    if message.thread.number == 0:
        message.thread.delete()


def mention_notification_key(message):
    return f"mention-{message.pk}"


def create_mention_notification(user, message):
    """
    Warn given user that he was mentioned (with @username) in given message.
    """
    description = (
        f"{message.author.get_username()} vous a mentionné dans la discussion "
        f"<em>{force_escape(message.thread.title)}</em>."
    )
    if len(description) > Notification._meta.get_field("description").max_length:
        description = f"{message.author.get_username()} vous a mentionné dans une discussion."

    Notification.objects.get_or_create(
        recipient=user,
        title="Mention",
        description=description,
        action=message.get_absolute_url(),
        app="board",
        key=mention_notification_key(message),
    )


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def send_mention_notifications_on_message_creation(sender, created, **kwargs):
    if created:
        message = kwargs["instance"]
        for user in message.parse_anchors():
            create_mention_notification(user, message)


@receiver(pre_save, sender=Message)
@signal_ignore_fixture
def update_mention_notifications_on_message_edition(sender, **kwargs):
    """
    Notify the users that are newly mentioned, and remove the notification of the users that are no longer
    mentioned. The notification of users that are still mentioned is left untouched.
    """
    message = kwargs["instance"]
    if message.pk is None:
        return

    try:
        old_message = Message.objects.get(pk=message.pk)
    except Message.DoesNotExist:
        return

    if old_message.text == message.text:
        return

    old_recipients = old_message.parse_anchors()
    new_recipients = message.parse_anchors()

    Notification.objects.filter(
        app="board", key=mention_notification_key(message), recipient__in=old_recipients - new_recipients
    ).delete()

    for user in new_recipients - old_recipients:
        create_mention_notification(user, message)


@receiver(pre_delete, sender=Message)
def remove_mention_notifications_on_message_deletion(sender, **kwargs):
    message = kwargs["instance"]
    Notification.objects.filter(app="board", key=mention_notification_key(message)).delete()
