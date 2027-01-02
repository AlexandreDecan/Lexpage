from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings

from notifications.models import Notification
from profile.models import Profile


@override_settings(SITE_NAME="Lexpage")
class SendByMailTests(TestCase):
    NOON = datetime(2026, 3, 2, 12)

    def setUp(self):
        self.user = User.objects.create_user("user", email="user@example.com")
        Notification.objects.all().delete()  # Created by signals

    def notify(self, age, user=None, key="key", description="<em>description</em>"):
        notification = Notification.objects.create(
            recipient=user or self.user, app="test", key=key, title="Titre", description=description
        )
        Notification.objects.filter(pk=notification.pk).update(date=self.NOON - age)

    def run_at(self, current):
        with (
            mock.patch("django.utils.timezone.now", return_value=current),
            mock.patch("notifications.management.commands.send_by_mail.now", return_value=current),
        ):
            call_command("send_by_mail", stdout=StringIO())

    def test_mail(self):
        self.notify(timedelta(days=3, hours=12))
        self.run_at(self.NOON)
        (message,) = mail.outbox
        # On a single line, otherwise Django refuses to send it
        self.assertEqual(message.subject, "Notifications en attente sur Lexpage")
        self.assertEqual(message.to, ["user@example.com"])
        self.assertIn("Vous avez 1 notification non-lue sur Lexpage", message.body)
        self.assertIn("(27/02) Titre - description", message.body)

    def test_only_at_noon(self):
        self.notify(timedelta(days=3, hours=12))
        for hour in range(24):
            if hour != 12:
                self.run_at(self.NOON.replace(hour=hour))
        self.assertEqual(mail.outbox, [])

    def test_age_of_notifications(self):
        # Between 3 and 4 days, so that each notification leads to a single mail
        cases = (
            (timedelta(days=2), 0),
            (timedelta(days=3), 0),
            (timedelta(days=3, minutes=1), 1),
            (timedelta(days=4), 1),
            (timedelta(days=4, minutes=1), 0),
        )
        for age, expected in cases:
            with self.subTest(age=age):
                Notification.objects.all().delete()
                mail.outbox.clear()
                self.notify(age)
                self.run_at(self.NOON)
                self.assertEqual(len(mail.outbox), expected)

    def test_only_if_not_visited_since_the_notification(self):
        age = timedelta(days=3, hours=12)
        self.notify(age)
        cases = ((None, 1), (age + timedelta(minutes=1), 1), (age - timedelta(minutes=1), 0), (timedelta(0), 0))
        for visit, expected in cases:
            with self.subTest(last_visit=visit):
                mail.outbox.clear()
                last_visit = None if visit is None else self.NOON - visit
                Profile.objects.filter(user=self.user).update(last_visit=last_visit)
                self.run_at(self.NOON)
                self.assertEqual(len(mail.outbox), expected)

    def test_one_mail_per_user_with_all_notifications(self):
        other = User.objects.create_user("other", email="other@example.com")
        self.notify(timedelta(days=3, hours=1), key="old")
        self.notify(timedelta(days=3, hours=2), key="older")
        self.notify(timedelta(hours=1), key="recent")
        self.notify(timedelta(days=3, hours=1), user=other)
        self.run_at(self.NOON)
        bodies = {message.to[0]: message.body for message in mail.outbox}
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("3 notifications non-lues", bodies["user@example.com"])
        self.assertIn("1 notification non-lue", bodies["other@example.com"])

    def test_user_without_email(self):
        self.notify(timedelta(days=3, hours=12), user=User.objects.create_user("nomail"))
        self.run_at(self.NOON)
        self.assertEqual(mail.outbox, [])
