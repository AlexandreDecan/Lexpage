from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.utils.html import format_html

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Flag, Message, Thread


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_thread_on_message_creation(sender, instance, created, **kwargs):
    if created:
        instance.thread.last_message = instance
        instance.thread.number += 1
        instance.thread.save()


@receiver(post_delete, sender=Message)
def update_thread_on_message_deletion(sender, instance, **kwargs):
    # Computed from the remaining messages, because several ones may be deleted at once
    threads = Thread.objects.filter(pk=instance.thread_id)
    messages = Message.objects.filter(thread=instance.thread_id)
    last_message = messages.last()
    if last_message is None:
        threads.delete()
        return
    threads.update(last_message=last_message, number=messages.count())

    flags = Flag.objects.filter(message=instance.pk)
    previous = messages.filter(date__lt=instance.date).last()
    if previous is None:
        flags.delete()
    else:
        flags.update(message=previous)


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
