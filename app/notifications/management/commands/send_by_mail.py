import datetime

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import F, Q
from django.template.loader import render_to_string
from django.utils.timezone import now

from commons.context_processors import global_settings
from helpers.dates import local_now
from notifications.models import Notification


class Command(BaseCommand):
    help = "Send a mail notification for unread notifications."

    # A mail will be sent only if there exists an unread notification
    # that is older than min_delay and younger than max_delay, and if
    # the user did not visit the site since this notification.
    min_delay = datetime.timedelta(days=3)
    max_delay = datetime.timedelta(days=4)

    # We assume that cron calls this task only once per hour, on a
    # fixed basis. task_hours stores the hours at which a mail could be
    # sent.
    task_hours = [12]

    def send_mail_notification(self, user):
        """
        Send a mail to the user with a list of its unread notifications.
        """

        # Get its notifications
        notifications = Notification.objects.unread().filter(recipient=user)

        # Render the mail template
        context = {"user": user, "notifications": notifications, **global_settings()}

        subject = "".join(render_to_string("notifications/mail_subject.txt", context).splitlines())
        text = render_to_string("notifications/mail_content.txt", context)

        # Send it!
        if user.email:
            user.email_user(subject, text, settings.DEFAULT_FROM_EMAIL)
            self.stdout.write(f"Mail sent to {user.username} ({user.email})")

    def handle(self, *args, **options):
        # Check if current hour is in task_hours. If not, stop.
        if local_now().hour not in Command.task_hours:
            return

        self.stdout.write("Task: notifications by mail.")

        min_date = now() - Command.min_delay
        max_date = now() - Command.max_delay

        # Retrieve the list of unread notifications, received since the last visit of their recipient
        notifications = Notification.objects.unread().filter(
            Q(recipient__profile__last_visit__isnull=True) | Q(recipient__profile__last_visit__lt=F("date")),
            date__gte=max_date,
            date__lt=min_date,
        )

        # Send a mail to each user to warn.
        for user in {notification.recipient for notification in notifications}:
            self.send_mail_notification(user)
