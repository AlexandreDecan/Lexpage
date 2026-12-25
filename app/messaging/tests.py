from profile.models import ActiveUser

from django.contrib.messages import get_messages
from django.test import Client, TestCase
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

    def test_inbox_conversation(self):
        self.thread.post_message(ActiveUser.objects.get(username="admin"), "Hello user1!")
        response = self.client.get(reverse("messaging_inbox"))
        self.assertContains(response, "admin : Hello user1!")
        self.assertContains(response, 'title="2 messages"')
        self.assertContains(response, "messaging-conversation-unread")

        # The user is not one of the correspondents
        self.assertEqual([user.username for user in response.context["box_list"][0].correspondents], ["admin"])

    def test_inbox_many_correspondents(self):
        targets = [
            ActiveUser.objects.create_user(username=name, email=f"{name}@example.com", password=name)
            for name in "abcde"
        ]
        Thread.objects.create_thread(self.user, "Many", "Hello!", targets)
        response = self.client.get(reverse("messaging_inbox"))
        self.assertContains(response, "Vous : Hello!")
        # Two avatars, and the number of the other correspondents
        self.assertContains(response, ">+3</span>")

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
        box = MessageBox.objects.get(user=self.user, thread=self.thread)
        marks = [
            ("unread", "is_read", False),
            ("read", "is_read", True),
            ("starred", "is_starred", True),
            ("unstarred", "is_starred", False),
            ("archived", "is_archived", True),
            ("unarchived", "is_archived", False),
            ("deleted", "status", MessageBox.STATUS_DELETED),
        ]
        for mark, attribute, expected in marks:
            with self.subTest(mark=mark):
                url = reverse("messaging_mark_" + mark, kwargs={"thread": self.thread.pk})
                response = self.client.post(url, follow=True)
                self.assertEqual(response.status_code, 200)
                box.refresh_from_db()
                self.assertEqual(getattr(box, attribute), expected)

    def test_mark_redirects_to_next(self):
        url = reverse("messaging_mark_starred", kwargs={"thread": self.thread.pk})
        self.assertRedirects(self.client.post(url), reverse("messaging_inbox"))
        self.assertRedirects(self.client.post(url + "?next=archived"), reverse("messaging_archived"))
        self.assertRedirects(
            self.client.post(url + "?next=thread"), reverse("messaging_show", kwargs={"thread": self.thread.pk})
        )

    def test_mark_requires_post_and_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.login(username="user1", password="user1")
        for mark in ("read", "unread", "starred", "unstarred", "archived", "unarchived", "deleted"):
            with self.subTest(mark=mark):
                url = reverse("messaging_mark_" + mark, kwargs={"thread": self.thread.pk})
                self.assertEqual(client.get(url).status_code, 405)
                self.assertEqual(client.post(url).status_code, 403)
        box = MessageBox.objects.get(user=self.user, thread=self.thread)
        self.assertEqual((box.status, box.is_starred, box.is_read), (MessageBox.STATUS_NORMAL, False, True))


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


class ThreadModelTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.user1 = ActiveUser.objects.get(username="user1")
        self.admin = ActiveUser.objects.get(username="admin")
        self.other = ActiveUser.objects.get(pk=ActiveUser.objects.create_user("carol", "carol@example.com", "carol").pk)

    def test_create_thread(self):
        box = Thread.objects.create_thread(self.user1, "", "Premier message", [self.admin, self.other])
        thread = box.thread
        self.assertEqual(box.user, self.user1)
        self.assertEqual(thread.title, "Conversation entre admin, carol et user1")
        self.assertEqual(thread.recipients, sorted([self.user1, self.admin, self.other], key=lambda u: u.username))
        self.assertEqual(thread.last_message.text, "Premier message")
        self.assertEqual(thread.last_message.author, self.user1)
        self.assertEqual(thread.number, 1)
        box.refresh_from_db()
        self.assertTrue(box.is_read)
        self.assertFalse(MessageBox.objects.get(thread=thread, user=self.admin).is_read)

    def test_create_thread_with_title(self):
        box = Thread.objects.create_thread(self.user1, "Titre", "Texte", [self.admin])
        self.assertEqual(box.thread.title, "Titre")

    def test_post_message(self):
        box = Thread.objects.create_thread(self.user1, "Titre", "Texte", [self.admin, self.other])
        thread = box.thread
        admin_box = MessageBox.objects.get(thread=thread, user=self.admin)
        admin_box.mark_read()
        admin_box.mark_archived()
        admin_box.mark_starred()
        other_box = MessageBox.objects.get(thread=thread, user=self.other)
        other_box.mark_deleted()

        result = thread.post_message(self.user1, "Réponse")
        self.assertEqual(result, box)
        thread.refresh_from_db()
        self.assertEqual(thread.last_message.text, "Réponse")
        self.assertEqual(thread.number, 2)

        admin_box.refresh_from_db()
        other_box.refresh_from_db()
        box.refresh_from_db()
        self.assertEqual(admin_box.status, MessageBox.STATUS_NORMAL)
        self.assertTrue(admin_box.is_starred)
        self.assertFalse(admin_box.is_read)
        self.assertEqual(other_box.status, MessageBox.STATUS_NORMAL)
        self.assertFalse(other_box.is_read)
        self.assertTrue(box.is_read)
        self.assertTrue(result.is_read)
