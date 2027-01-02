import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import models
from django.utils.timezone import now
from rest_framework.reverse import reverse


def invalidate_cached_lists(usernames):
    cache.delete_many([f"cache-notifications-{username}" for username in usernames])


class NotificationQuerySet(models.QuerySet):
    def unread(self):
        return self.filter(read_at__isnull=True)

    def read(self):
        return self.filter(read_at__isnull=False)

    def expired(self):
        """Notifications that were read for long enough to be deleted."""
        return self.filter(read_at__lte=now() - Notification.READ_LIFETIME)

    def update(self, **kwargs):
        """No signal is sent by an update: the cached lists of the recipients have to be invalidated here."""
        # Before the update, because the rows may no longer match the filters afterwards
        usernames = set(self.order_by().values_list("recipient__username", flat=True))
        updated = super().update(**kwargs)
        invalidate_cached_lists(usernames)
        return updated

    def mark_read(self):
        """Mark as read the unread notifications. The other ones keep their date, on which their deletion depends."""
        return self.unread().update(read_at=now())


class NotificationManager(models.Manager.from_queryset(NotificationQuerySet)):
    def get_or_create(self, defaults=None, **kwargs):
        """
        Get or create an unread Notification, and ensure there are no two unread notifications with the same user, app
        and key. Only these three fields are used for the lookup, the other ones are used to create the notification.

        A notification that was read is history: it is ignored here, and a new one is created next to it.

        Returns a tuple of (Notification, created), where created is a boolean
        specifying whether a Notification was created.
        """
        lookup = {field: kwargs.pop(field) for field in ("recipient", "app", "key")}
        # Not Django's get_or_create: several ones may match, as users can mark notifications as unread
        notification = self.unread().filter(**lookup).last()
        if notification is not None:
            return notification, False
        return self.create(**lookup, **{**kwargs, **(defaults or {})}), True


class Notification(models.Model):
    ICON = {
        "blog": "fa-regular fa-copy",
        "messaging": "fa-solid fa-inbox",
        "board": "fa-regular fa-comments",
        "profile": "fa-solid fa-user",
        "slogan": "fa-solid fa-bullhorn",
        "minichat": "fa-solid fa-at",
        "events": "fa-solid fa-calendar-days",
        "game": "fa-solid fa-gamepad",
        "aldp": "fa-solid fa-trophy",
        "info": "fa-solid fa-info",
        "warning": "fa-solid fa-triangle-exclamation",
        "danger": "fa-solid fa-circle-minus",
        "success": "fa-solid fa-check",
        "question": "fa-solid fa-question",
        "reminder": "fa-solid fa-bell",
    }

    # Time after which a notification is deleted, once read (see the "clean" command)
    READ_LIFETIME = datetime.timedelta(days=7)

    title = models.CharField(verbose_name="Titre", max_length=100)
    description = models.TextField(verbose_name="Description", blank=True, default="")
    action = models.CharField(verbose_name="Action", max_length=255, blank=True, default="")
    recipient = models.ForeignKey(User, verbose_name="Destinataire", on_delete=models.CASCADE)
    app = models.CharField(verbose_name="Application", max_length=50)
    key = models.CharField(verbose_name="Clé", max_length=100)
    date = models.DateTimeField(verbose_name="Date", auto_now_add=True)
    read_at = models.DateTimeField(
        verbose_name="Lue le", null=True, blank=True, help_text="Vide si elle n'est pas lue."
    )

    objects = NotificationManager()

    class Meta:
        get_latest_by = "date"
        ordering = ["date"]
        indexes = [models.Index(fields=["app", "key", "recipient"], name="notification_lookup")]

    def __str__(self):
        return f"[{self.recipient.get_username()}] {self.title}"

    @property
    def is_read(self):
        return self.read_at is not None

    def mark_read(self):
        if not self.is_read:
            self.read_at = now()
            self.save(update_fields=["read_at"])

    def mark_unread(self):
        self.read_at = None
        self.save(update_fields=["read_at"])

    def icon(self):
        return Notification.ICON.get(self.app, "fa-solid fa-triangle-exclamation")

    def show_url(self):
        """URL that marks the notification as read, then redirects to its action."""
        if self.action:
            return reverse("notification_show", kwargs={"pk": self.id})

    def mark_url(self):
        """URL that marks the notification as read, or as unread if it was already read."""
        name = "notification_api_mark_unread" if self.is_read else "notification_api_mark_read"
        return reverse(name, kwargs={"pk": self.id})

    def dismiss_url(self):
        return reverse("notification_api_dismiss", kwargs={"pk": self.id})
