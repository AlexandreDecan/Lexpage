import datetime
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.lorem_ipsum import words
from django.utils.timezone import now
from rest_framework.test import APIClient, APITestCase

from notifications.models import Notification


class NotificationTests(APITestCase):
    fixtures = ["devel"]

    def test_dismiss_notification_logged_out(self):
        """A logged out user can not dismiss a notification"""
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 1)
        response = self.client.delete(reverse("notification_api_dismiss", kwargs={"pk": notifications[0].id}))
        self.assertEqual(response.status_code, 403)
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 1)

    def test_dismiss_notification_logged_in(self):
        self.client.login(username="user1", password="user1")
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 1)
        notification_id = notifications[0].id
        response = self.client.delete(reverse("notification_api_dismiss", kwargs={"pk": notification_id}))
        self.assertEqual(response.status_code, 204)
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 0)
        response = self.client.delete(reverse("notification_api_dismiss", kwargs={"pk": notification_id}))
        self.assertEqual(response.status_code, 404)

    def test_dismiss_notification_other_user(self):
        User.objects.create_user(username="user2", email="user2@example.com", password="top_secret")
        self.client.login(username="user2", password="top_secret")
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 1)
        response = self.client.delete(reverse("notification_api_dismiss", kwargs={"pk": notifications[0].id}))
        self.assertEqual(response.status_code, 404)
        notifications = Notification.objects.filter(recipient=User.objects.get(username="user1"))
        self.assertEqual(len(notifications), 1)

    def test_mark_notification_read_by_showing(self):
        self.client.login(username="user1", password="user1")
        notification = Notification.objects.get(recipient__username="user1")
        url = reverse("notification_show", kwargs={"pk": notification.pk})
        self.assertRedirects(self.client.get(url), notification.action, fetch_redirect_response=False)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

        # The date does not change if the notification is shown again, otherwise it would be deleted later
        read_at = notification.read_at
        self.client.get(url)
        notification.refresh_from_db()
        self.assertEqual(notification.read_at, read_at)

    def test_list_notification_logged_out(self):
        """A logged out user can not list notifications"""
        response = self.client.get(reverse("notifications_api_list"), format="json")
        self.assertEqual(response.status_code, 403)

    def test_list_notification_logged_in(self):
        """A logged in user can list notifications"""
        Notification.objects.all().delete()

        self.client.login(username="user1", password="user1")
        user = User.objects.get(username="user1")

        Notification(recipient=user, app="test", key="1").save()
        Notification(recipient=user, app="test", key="2").save()
        Notification(recipient=user, app="test", key="3").save()

        response = self.client.get(reverse("notifications_api_list"), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 3)

    def test_manager(self):
        notification = {
            "title": words(2, False),
            "description": words(6, False),
            "recipient": User.objects.get(username="user1"),
            "app": "game",
            "key": "bar",
        }
        _, created = Notification.objects.get_or_create(**notification)
        self.assertTrue(created)

        _, created = Notification.objects.get_or_create(**notification)
        self.assertFalse(created)

    def test_manager_ignores_other_fields_for_lookup(self):
        recipient = User.objects.get(username="user1")
        first, created = Notification.objects.get_or_create(
            title="Premier", description="Un", recipient=recipient, app="game", key="baz"
        )
        self.assertTrue(created)

        second, created = Notification.objects.get_or_create(
            title="Second", description="Deux", recipient=recipient, app="game", key="baz"
        )
        self.assertFalse(created)
        self.assertEqual(second, first)
        self.assertEqual(second.title, "Premier")
        self.assertEqual(Notification.objects.filter(recipient=recipient, app="game", key="baz").count(), 1)

    def test_manager_leaves_read_notification_untouched(self):
        recipient = User.objects.get(username="user1")
        lookup = {"recipient": recipient, "app": "game", "key": "baz"}
        first, _ = Notification.objects.get_or_create(title="Premier", **lookup)
        first.mark_read()

        second, created = Notification.objects.get_or_create(title="Second", **lookup)
        self.assertTrue(created)
        self.assertFalse(second.is_read)
        before = (first.title, first.date, first.read_at)
        first.refresh_from_db()
        self.assertEqual((first.title, first.date, first.read_at), before)

        # Both are unread
        first.mark_unread()
        third, created = Notification.objects.get_or_create(title="Troisième", **lookup)
        self.assertFalse(created)
        self.assertEqual(third, second)


class NotificationReadTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("user1", "user1@example.com", "user1")
        self.other = User.objects.create_user("user2", "user2@example.com", "user2")
        self.read_at = now() - datetime.timedelta(days=2)
        self.unread = self.create(self.user, "unread")
        self.read = self.create(self.user, "read", read_at=self.read_at)
        self.other_unread = self.create(self.other, "unread")
        self.other_read = self.create(self.other, "read", read_at=self.read_at)
        self.client.login(username="user1", password="user1")

    def create(self, user, key, **kwargs):
        return Notification.objects.create(recipient=user, app="test", key=key, title=key, **kwargs)

    def url(self, mark, notification):
        return reverse(f"notification_api_mark_{mark}", kwargs={"pk": notification.pk})

    def read_dates(self):
        return dict(Notification.objects.values_list("pk", "read_at"))

    def test_mark_read(self):
        response = self.client.post(self.url("read", self.unread))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_read"])
        self.unread.refresh_from_db()
        self.assertTrue(self.unread.is_read)

        # The date of a notification that is already read is not changed
        self.assertEqual(self.client.post(self.url("read", self.read)).status_code, 200)
        self.read.refresh_from_db()
        self.assertEqual(self.read.read_at, self.read_at)

    def test_mark_unread(self):
        response = self.client.post(self.url("unread", self.read))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_read"])
        self.read.refresh_from_db()
        self.assertFalse(self.read.is_read)

    def test_other_user(self):
        before = self.read_dates()
        self.assertEqual(self.client.post(self.url("read", self.other_unread)).status_code, 404)
        self.assertEqual(self.client.post(self.url("unread", self.other_read)).status_code, 404)
        url = reverse("notification_show", kwargs={"pk": self.other_unread.pk})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.read_dates(), before)

    def test_logged_out(self):
        self.client.logout()
        before = self.read_dates()
        self.assertEqual(self.client.post(self.url("read", self.unread)).status_code, 403)
        self.assertEqual(self.client.post(self.url("unread", self.read)).status_code, 403)
        self.assertEqual(self.read_dates(), before)

    def test_no_change_with_get(self):
        before = self.read_dates()
        for url in (self.url("read", self.unread), self.url("unread", self.read)):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.read_dates(), before)

    def test_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.login(username="user1", password="user1")
        self.assertEqual(client.post(self.url("read", self.unread)).status_code, 403)
        client.get(reverse("homepage"))
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(self.url("read", self.unread), headers={"X-CSRFToken": token}).status_code, 200)

    def test_list(self):
        results = self.client.get(reverse("notifications_api_list")).data["results"]
        self.assertEqual(
            [(result["title"], result["is_read"]) for result in results], [("read", True), ("unread", False)]
        )
        self.assertTrue(results[1]["mark_url"].endswith(self.url("read", self.unread)))
        self.assertTrue(results[0]["mark_url"].endswith(self.url("unread", self.read)))

    def test_list_order(self):
        """The most recent notifications are listed first, whether they are read or not"""
        for title, days, read_at in (("old", 30, None), ("read-old", 40, now()), ("new", -1, None)):
            notification = self.create(self.user, title, read_at=read_at)
            Notification.objects.filter(pk=notification.pk).update(date=now() - datetime.timedelta(days=days))
        results = self.client.get(reverse("notifications_api_list")).data["results"]
        self.assertEqual([result["title"] for result in results], ["new", "read", "unread", "old", "read-old"])


class NotificationCleanTests(TestCase):
    def test_clean(self):
        limit = datetime.timedelta(days=7)
        minute = datetime.timedelta(minutes=1)
        # The deletion depends on the reading, not on the creation
        cases = {"unread": None, "recent": now() - limit + minute, "expired": now() - limit - minute}
        for username in ("user1", "user2", "user3"):
            user = User.objects.create_user(username)
            for key, read_at in cases.items():
                Notification.objects.create(recipient=user, app="test", key=key, title=key, read_at=read_at)
        Notification.objects.update(date=now() - datetime.timedelta(days=30))

        call_command("clean", stdout=StringIO())
        self.assertEqual(set(Notification.objects.values_list("key", flat=True)), {"unread", "recent"})
        self.assertEqual(Notification.objects.count(), 6)


class SendByMailTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("user1", "user1@example.com")

    def create(self, key, days, **kwargs):
        notification = Notification.objects.create(recipient=self.user, app="test", key=key, title=key, **kwargs)
        Notification.objects.filter(pk=notification.pk).update(date=now() - datetime.timedelta(days=days))

    def send(self):
        noon = datetime.datetime(2026, 12, 28, 12)
        with patch("notifications.management.commands.send_by_mail.local_now", return_value=noon):
            call_command("send_by_mail", stdout=StringIO())
        return mail.outbox

    def test_no_mail_for_read_notifications(self):
        self.create("Ancienne lue", 3.5, read_at=now())
        self.create("Récente non lue", 1)
        self.assertEqual(self.send(), [])

    def test_mail_only_contains_unread_notifications(self):
        self.create("Ancienne non lue", 3.5)
        self.create("Autre lue", 3.5, read_at=now())
        self.create("Récente non lue", 1)
        (message,) = self.send()
        self.assertIn("2 notifications non-lues", message.body)
        self.assertIn("Ancienne non lue", message.body)
        self.assertIn("Récente non lue", message.body)
        self.assertNotIn("Autre lue", message.body)


# Cache local au processus : en CI, les tests tournent en parallèle (--parallel) et partageraient sinon le même Redis.
# Le cache.clear() d'un autre processus, ou une notification créée ailleurs (le signal supprime la clé), invaliderait
# le hash entre setUp et l'assertion.
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "notifications-tests"}}
)
class NotificationCachingTests(APITestCase):
    def setUp(self):
        cache.clear()

        self.url = reverse("notifications_api_list")

        # Log in
        self.user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        self.client.login(username="user1", password="user1")

        # First response should return an hash
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.last_hash = response.data["hash"]

    def test_missing_hash(self):
        """
        A request with a missing hash should lead to a 200 with the same hash.
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.last_hash, response.data["hash"])

    def test_invalid_hash(self):
        """
        A request with an invalid hash should lead to a 200 with the same hash.
        """
        response = self.client.get(self.url + "?hash=blablabla")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.last_hash, response.data["hash"])

    def test_valid_hash(self):
        """
        A request with a valid existing hash should lead to a 304.
        """
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 304)

    def test_etag_renewal(self):
        """
        An hash should be invalidated if a new notification is posted, or edited, or deleted.
        """
        # After new notification
        notification, _ = Notification.objects.get_or_create(
            recipient=self.user, app="test", key="1", title="Hello World"
        )
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        last_hash = response.data["hash"]

        # After modification
        notification.title = "Hello universe"
        notification.save()
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        self.assertNotEqual(last_hash, response.data["hash"])
        last_hash = response.data["hash"]

        # After deletion
        notification.delete()
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        self.assertNotEqual(last_hash, response.data["hash"])

    def assertInvalidated(self, action):
        last_hash = self.client.get(self.url).data["hash"]
        action()
        response = self.client.get(self.url + "?hash=" + last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(last_hash, response.data["hash"])

    def test_invalidation_without_signal(self):
        """
        An hash should be invalidated by the changes for which no signal is sent.
        """
        notification = Notification.objects.create(recipient=self.user, app="test", key="1", title="Hello World")
        notifications = Notification.objects.filter(app="test")
        self.assertInvalidated(lambda: notifications.update(title="Hello universe"))
        self.assertInvalidated(notifications.mark_read)
        self.assertInvalidated(notification.mark_unread)

    def test_no_invalidation_for_other_users(self):
        user = User.objects.create_user("user2")
        Notification.objects.create(recipient=user, app="test", key="1", title="Hello World")
        Notification.objects.mark_read()
        self.assertEqual(self.client.get(self.url + "?hash=" + self.last_hash).status_code, 304)
