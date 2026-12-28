from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from blog.models import BlogPost
from board.models import Message, Thread
from minichat.models import Message as MinichatMessage
from profile.models import Profile


class GenerateFakeDataTests(TestCase):
    def generate(self, *args):
        call_command("generate_fake_data", *args, stdout=StringIO())

    @override_settings(DEBUG=False)
    def test_refuses_without_force_when_debug_is_false(self):
        with self.assertRaisesMessage(CommandError, "--force"):
            self.generate("--scale=0.01")
        self.assertFalse(User.objects.exists())

    @override_settings(DEBUG=False)
    def test_force_allows_generation_when_debug_is_false(self):
        self.generate("--scale=0.01", "--force")
        self.assertTrue(User.objects.filter(username="fake_login").exists())

    @override_settings(DEBUG=True)
    def test_generates_consistent_data(self):
        self.generate("--scale=0.02")
        self.assertEqual(Profile.objects.count(), User.objects.count())
        self.assertTrue(BlogPost.objects.exists())
        self.assertTrue(MinichatMessage.objects.exists())
        for thread in Thread.objects.all():
            self.assertEqual(thread.number, Message.objects.filter(thread=thread).count())
            self.assertEqual(thread.last_message.thread_id, thread.pk)

    @override_settings(DEBUG=True)
    def test_does_not_run_twice_with_the_same_prefix(self):
        self.generate("--scale=0.01")
        with self.assertRaisesMessage(CommandError, "already exist"):
            self.generate("--scale=0.01")
