import datetime
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import now

from aldp.models import Season
from blog.models import BlogPost
from board.models import Flag, Message, Thread
from events.models import Event
from messaging.models import MessageBox
from notifications.models import Notification
from profile.models import Profile


@override_settings(DEBUG=True)
class PopulateTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.tester = User.objects.create_superuser("tester", "tester@example.org", "password")

    def populate(self, *args):
        output = StringIO()
        call_command("populate", *args, stdout=output)
        return output.getvalue()

    def test_refuses_when_debug_is_false(self):
        with override_settings(DEBUG=False), self.assertRaisesMessage(CommandError, "DEBUG"):
            self.populate()

    def test_requires_a_superuser(self):
        User.objects.filter(is_superuser=True).update(is_superuser=False)
        with self.assertRaisesMessage(CommandError, "no active superuser"):
            self.populate()

    def test_unknown_user(self):
        with self.assertRaisesMessage(CommandError, "does not exist"):
            self.populate("--user=nobody")

    def test_does_not_run_twice(self):
        self.populate()
        users = User.objects.count()
        with self.assertRaisesMessage(CommandError, "already populated"):
            self.populate()
        self.assertEqual(User.objects.count(), users)

    def test_content_is_about_the_latest_superuser(self):
        self.assertIn("'tester'", self.populate())
        self.assertEqual(
            set(BlogPost.objects.filter(author=self.tester).values_list("status", flat=True)),
            {BlogPost.STATUS_DRAFT, BlogPost.STATUS_APPROVED, BlogPost.STATUS_PUBLISHED},
        )
        apps = set(Notification.objects.filter(recipient=self.tester).values_list("app", flat=True))
        self.assertEqual(apps, {"aldp", "blog", "board", "events", "messaging", "minichat", "profile", "slogan"})
        self.assertFalse(Notification.objects.filter(recipient__username="admin").exists())

    def test_user_option(self):
        self.populate("--user=user1")
        user = User.objects.get(username="user1")
        self.assertTrue(Notification.objects.filter(recipient=user, app="board").exists())
        self.assertFalse(Notification.objects.filter(recipient=self.tester).exists())
        # This user cannot approve anything
        self.assertFalse(user.groups.exists())

    def test_events(self):
        self.populate()
        self.assertTrue(Event.objects.visible().exists())

    def test_aldp(self):
        self.populate()
        past, current = Season.objects.all()
        self.assertEqual(past.rounds.published().count(), 2)
        self.assertEqual(current.creator, self.tester)
        self.assertTrue(current.rounds.running().get().is_open)
        for season in (past, current):
            self.assertLess(season.date_created, season.rounds.first().date_launched)

    def test_only_some_users_have_an_avatar(self):
        self.populate()
        profiles = Profile.objects.filter(user__email__endswith="@populate.example.org")
        self.assertTrue(profiles.filter(avatar="").exists())
        self.assertTrue(profiles.exclude(avatar="").exists())

    def test_consistent_board(self):
        self.populate()
        for thread in Thread.objects.filter(date_created__year__gte=2016):
            messages = Message.objects.filter(thread=thread)
            self.assertEqual(thread.number, messages.count())
            self.assertEqual(thread.last_message, messages.latest())
            self.assertLess(thread.last_message.date, now())
        statuses = set()
        for thread in Thread.objects.all():
            thread.annotate_flag(self.tester)
            statuses.add(thread.status)
        self.assertEqual(statuses, {Thread.STATUS_UNREAD, Thread.STATUS_READ, Thread.STATUS_UPDATED})
        self.assertTrue(Flag.objects.filter(user=self.tester).exists())

    def test_consistent_conversations(self):
        self.populate()
        boxes = MessageBox.objects.filter(user=self.tester)
        self.assertEqual({box.is_read for box in boxes}, {True, False})
        for box in boxes:
            unread = Notification.objects.unread().filter(
                recipient=self.tester, app="messaging", key=f"thread-{box.thread_id}"
            )
            self.assertEqual(unread.exists(), not box.is_read, box)

    def test_notifications_are_backdated(self):
        self.populate()
        notifications = Notification.objects.filter(recipient=self.tester)
        self.assertFalse(notifications.filter(date__gt=now() - datetime.timedelta(minutes=5)).exists())
        self.assertTrue(notifications.read().exists())
        self.assertTrue(notifications.unread().exists())

    def test_pages(self):
        self.populate()
        self.client.force_login(self.tester)
        urls = [
            reverse(name)
            for name in ("homepage", "board_latests", "messaging_inbox", "blog_draft_list", "blog_pending_list")
        ]
        urls += [reverse(f"aldp_{name}") for name in ("play", "latest_ranking", "latest_round", "seasons", "players")]
        urls += [thread.get_absolute_url() for thread in Thread.objects.all()]
        urls += [post.get_absolute_url() for post in BlogPost.objects.published()]
        urls += [profile.get_absolute_url() for profile in Profile.objects.filter(user__is_active=True)]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, follow=True).status_code, 200)
