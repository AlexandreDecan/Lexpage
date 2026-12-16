from django.contrib.auth.models import User
from django.db import models
from rest_framework.reverse import reverse


class UniqueNotificationManager(models.Manager):
    def get_or_create(self, *args, **kwargs):
        """
        Get or create Notification and ensure there are no two notificiations with the same user, app and key.
        Returns a tuple of (Notification, created), where created is a boolean
        specifying whether a Notification was created.
        """
        recipient = kwargs["recipient"]
        app = kwargs["app"]
        key = kwargs["key"]

        try:
            return Notification.objects.get(recipient=recipient, app=app, key=key), False
        except Notification.DoesNotExist:
            notification = Notification(*args, **kwargs)
            notification.save()
            return notification, True


class Notification(models.Model):
    ICON = {
        "blog": "fa-solid fa-paste",
        "messaging": "fa-solid fa-inbox",
        "board": "fa-regular fa-comments",
        "profile": "fa-solid fa-user",
        "slogan": "fa-solid fa-quote-right",
        "minichat": "fa-solid fa-at",
        "game": "fa-solid fa-gamepad",
        "info": "fa-solid fa-info",
        "warning": "fa-solid fa-triangle-exclamation",
        "danger": "fa-solid fa-circle-minus",
        "success": "fa-solid fa-check",
        "question": "fa-solid fa-question",
        "reminder": "fa-solid fa-bell",
    }

    title = models.CharField(verbose_name="Titre", max_length=100)
    description = models.CharField(verbose_name="Description", max_length=255, blank=True, default="")
    action = models.CharField(verbose_name="Action", max_length=255, blank=True, default="")
    recipient = models.ForeignKey(User, verbose_name="Destinataire", on_delete=models.CASCADE)
    app = models.CharField(verbose_name="Application", max_length=50)
    key = models.CharField(verbose_name="Clé", max_length=100)
    date = models.DateTimeField(verbose_name="Date", auto_now_add=True)

    objects = UniqueNotificationManager()

    class Meta:
        get_latest_by = "date"
        ordering = ["date"]
        unique_together = ("app", "key", "recipient")

    def __str__(self):
        return f"[{self.recipient.get_username()}] {self.title}"

    def dismiss(self):
        self.delete()

    def icon(self):
        return Notification.ICON.get(self.app, "fa-solid fa-triangle-exclamation")

    def show_url(self):
        if self.action:
            return reverse("notification_show", kwargs={"pk": self.id})

    def dismiss_url(self):
        return reverse("notification_api_dismiss", kwargs={"pk": self.id})
