from profile.models import ActiveUser

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from messaging.models import Message, MessageBox, Thread


class PostsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.user = ActiveUser.objects.filter(username="user1")[0]

        # Create a new conversation
        self.mbox = Thread.objects.create_thread(
            self.user, "Hello World!", "Hello World!", ActiveUser.objects.filter(username="admin")
        )
        self.thread = self.mbox.thread

        self.client.login(username="user1", password="user1")

    def test_lists(self):
        for url in ["messaging_inbox", "messaging_archived"]:
            response = self.client.get(reverse(url))
            self.assertEqual(response.status_code, 200)

    def test_create(self):
        response = self.client.get(reverse("messaging_create"))
        self.assertEqual(response.status_code, 200)

        form = {"title": "Hello World!", "recipients": "admin", "text": "Hello admin!"}
        response = self.client.post(reverse("messaging_create"), form, follow=True)
        thread = Thread.objects.filter(title="Hello World!").first()  # first() because ordering is reversed
        self.assertEqual(response.status_code, 200)
        self.assertEqual(thread.title, "Hello World!")
        self.assertEqual(Message.objects.last().text, "Hello admin!")
        self.assertEqual(MessageBox.objects.first().thread, thread)  # first() because ordering is reversed

        # Remove thread
        thread.delete()

    def test_create_for_user(self):
        response = self.client.get(reverse("messaging_create", kwargs={"username": self.user}))
        self.assertEqual(response.status_code, 200)

    def test_show(self):
        url = reverse("messaging_show", kwargs={"thread": self.thread.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_reply(self):
        url = reverse("messaging_reply", kwargs={"thread": self.thread.pk})
        response = self.client.post(url, {"text": "Hello New World!"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.thread = Thread.objects.get(pk=self.thread.pk)
        self.assertEqual(self.thread.last_message.text, "Hello New World!")

    def test_empty_reply(self):
        url = reverse("messaging_reply", kwargs={"thread": self.thread.pk})
        response = self.client.post(url, {"text": ""})
        self.assertRedirects(response, reverse("messaging_show", kwargs={"thread": self.thread.pk}))
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(messages, ["Ce champ est obligatoire."])
        self.assertEqual(Message.objects.filter(thread=self.thread).count(), 1)

    def test_mark(self):
        marks = ["read", "unread", "starred", "unstarred", "archived", "unarchived"]
        for mark in marks:
            url = reverse("messaging_mark_" + mark, kwargs={"thread": self.thread.pk})
            response = self.client.get(url, follow=True)
            self.assertEqual(response.status_code, 200)


class ManagersTests(TestCase):
    fixtures = ["devel"]

    def test_archived_and_unarchived(self):
        user = ActiveUser.objects.get(username="user1")
        targets = ActiveUser.objects.filter(username="admin")
        normal = Thread.objects.create_thread(user, "Normal", "Texte", targets)
        archived = Thread.objects.create_thread(user, "Archived", "Texte", targets)
        deleted = Thread.objects.create_thread(user, "Deleted", "Texte", targets)
        archived.mark_archived()
        deleted.status = MessageBox.STATUS_DELETED
        deleted.save()

        self.assertEqual(list(MessageBox.objects.archived().filter(user=user)), [archived])
        self.assertIn(normal, MessageBox.objects.unarchived().filter(user=user))
        self.assertNotIn(archived, MessageBox.objects.unarchived())
        self.assertNotIn(deleted, MessageBox.objects.unarchived())
        self.assertNotIn(deleted, MessageBox.objects.archived())
