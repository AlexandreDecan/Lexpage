from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils.html import format_html

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Message, MessageBox, Thread


def notification_key(thread_id):
    return f"thread-{thread_id}"


def box_notifications(box):
    return Notification.objects.filter(app="messaging", key=notification_key(box.thread_id), recipient=box.user_id)


# The receivers of a same signal are called in the order in which they are defined. The last message must be
# updated first, because MessageBox.is_read relies on it.
@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_last_message_on_message_creation(sender, instance, created, **kwargs):
    if created:
        instance.thread.last_message = instance
        instance.thread.save(update_fields=["last_message"])


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def update_message_boxes_on_message_creation(sender, instance, created, **kwargs):
    if not created:
        return

    # Deleted and archived conversations are moved back to the inbox of the participants
    boxes = MessageBox.objects.filter(thread=instance.thread)
    boxes.filter(status__in=(MessageBox.STATUS_DELETED, MessageBox.STATUS_ARCHIVED)).update(
        status=MessageBox.STATUS_NORMAL
    )

    # The author has read the conversation
    for box in boxes.filter(user=instance.author):
        box.mark_read()


@receiver(post_save, sender=Message)
@signal_ignore_fixture
def send_notifications_on_message_creation(sender, instance, created, **kwargs):
    if not created:
        return

    thread = instance.thread
    action = reverse("messaging_show", kwargs={"thread": thread.pk})
    if thread.number == 1:
        title = "Nouvelle conversation"
        description = "{} a entamé une nouvelle conversation avec vous : <em>{}</em>."
    else:
        title = "Nouveau message"
        description = "{} a posté un nouveau message dans la conversation <em>{}</em>."
        action += "#unread"

    for box in MessageBox.objects.filter(thread=thread).exclude(user=instance.author).select_related("user"):
        Notification.objects.get_or_create(
            recipient=box.user,
            title=title,
            description=format_html(description, instance.author.get_username(), thread.title),
            action=action,
            app="messaging",
            key=notification_key(thread.pk),
        )


@receiver(post_delete, sender=Message)
def update_thread_on_message_deletion(sender, instance, **kwargs):
    threads = Thread.objects.filter(pk=instance.thread_id)
    last_message = Message.objects.filter(thread=instance.thread_id).last()
    if last_message is None:
        # Not left to the cascade: it uses the default ordering of MessageBox, a join on the last message that
        # hides the message boxes when this message no longer exists.
        MessageBox.objects.filter(thread=instance.thread_id).delete()
        threads.delete()
    else:
        threads.update(last_message=last_message)


@receiver(post_save, sender=MessageBox)
@signal_ignore_fixture
def update_notification_on_message_box_change(sender, instance, update_fields, **kwargs):
    if instance.status == MessageBox.STATUS_DELETED:
        remove_notification(sender, instance)
    # A message box is also saved when it is starred or archived, which does not mean that it was read
    elif update_fields and "date_read" in update_fields:
        box_notifications(instance).mark_read()


@receiver(post_delete, sender=MessageBox)
def remove_notification(sender, instance, **kwargs):
    box_notifications(instance).delete()
