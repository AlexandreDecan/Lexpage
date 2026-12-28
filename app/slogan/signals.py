from django.contrib.auth.models import User
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils.html import format_html

from helpers.decorators import signal_ignore_fixture
from notifications.models import Notification

from .models import Slogan


@receiver(post_save, sender=Slogan)
@signal_ignore_fixture
def new_slogan_notification(sender, instance, created, **kwargs):
    if created and not instance.is_visible:
        recipients = User.objects.filter(groups__name="SloganTeam")
        for recipient in recipients:
            Notification.objects.get_or_create(
                recipient=recipient,
                title="Nouveau slogan",
                description=format_html(
                    "Le slogan <em>{}</em> a été proposé par {} et doit être validé pour être visible.",
                    instance.slogan,
                    instance.author,
                ),
                action=reverse("admin:slogan_slogan_changelist"),
                app="slogan",
                key=instance.pk,
            )


@receiver(post_save, sender=Slogan)
@signal_ignore_fixture
def remove_notifications_when_approved(sender, instance, created, **kwargs):
    if not created and instance.is_visible:
        Notification.objects.filter(app="slogan", key=instance.pk).delete()


@receiver(post_delete, sender=Slogan)
def remove_notifications_when_deleted(sender, instance, **kwargs):
    Notification.objects.filter(app="slogan", key=instance.pk).delete()
