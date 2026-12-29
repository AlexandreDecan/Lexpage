from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.utils.html import format_html

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Flag, Message


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_thread_on_message_creation(sender, instance, created, **kwargs):
    if created:
        instance.thread.last_message = instance
        instance.thread.number += 1
        instance.thread.save()


@receiver(pre_delete, sender=Message)
def update_thread_on_message_deletion(sender, instance, **kwargs):
    previous = instance.previous_message()
    flags = Flag.objects.filter(thread=instance.thread, message=instance)
    if previous is None:
        flags.delete()
    else:
        flags.update(message=previous)

    thread = instance.thread
    if thread.last_message == instance and previous is not None:
        thread.last_message = previous

    thread.number -= 1
    thread.save()


@receiver(post_delete, sender=Message)
def remove_empty_thread_on_message_deletion(sender, instance, **kwargs):
    if instance.thread.number == 0:
        instance.thread.delete()


def mention_notification_key(message):
    return f"mention-{message.pk}"


def moderation_notification_key(message):
    return f"moderated-{message.pk}"


def create_mention_notification(user, message):
    """
    Warn given user that he was mentioned (with @username) in given message.
    """
    author = message.author.get_username()
    description = format_html("{} vous a mentionné dans la discussion <em>{}</em>.", author, message.thread.title)
    if len(description) > Notification._meta.get_field("description").max_length:
        description = format_html("{} vous a mentionné dans une discussion.", author)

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
def send_mention_notifications_on_message_creation(sender, instance, created, **kwargs):
    if created:
        for user in instance.parse_anchors():
            create_mention_notification(user, instance)


@receiver(pre_save, sender=Message)
@signal_ignore_fixture
def update_mention_notifications_on_message_edition(sender, instance, **kwargs):
    """
    Notify the users that are newly mentioned, and remove the unread notification of the users that are no
    longer mentioned. The notification of users that are still mentioned is left untouched.
    """
    if instance.pk is None:
        return

    try:
        old_message = Message.objects.get(pk=instance.pk)
    except Message.DoesNotExist:
        return

    if old_message.text == instance.text:
        return

    old_recipients = old_message.parse_anchors()
    new_recipients = instance.parse_anchors()

    Notification.objects.unread().filter(
        app="board", key=mention_notification_key(instance), recipient__in=old_recipients - new_recipients
    ).delete()

    for user in new_recipients - old_recipients:
        create_mention_notification(user, instance)


@receiver(pre_delete, sender=Message)
def remove_notifications_on_message_deletion(sender, instance, **kwargs):
    keys = (mention_notification_key(instance), moderation_notification_key(instance))
    Notification.objects.filter(app="board", key__in=keys).delete()
