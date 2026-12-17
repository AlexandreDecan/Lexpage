from profile.models import ActiveUser

from blog.models import BlogPost
from board.forms import MessageModerateForm
from board.models import Flag, Message, Thread
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from helpers.mentions import strip_bbcode_quotes
from notifications.models import Notification


class ThreadViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")
        self.threads = Thread.objects.filter(number__gt=10)

    def test_threadlist(self):
        urls = [
            "board_latests",
            "board_archives",
            "board_archives_messages",
            "board_followed",
            "board_followed_unread",
        ]
        for url in urls:
            response = self.client.get(reverse(url))
            self.assertEqual(response.status_code, 200, url)

    def test_threadshow_previous_message(self):
        # The last message of the previous page is only displayed from the second page
        thread = self.threads[0]
        response = self.client.get(reverse("board_thread_show", kwargs={"thread": thread.pk, "page": 1}))
        self.assertNotIn("previous", response.context)

        response = self.client.get(reverse("board_thread_show", kwargs={"thread": thread.pk, "page": 2}))
        first_message = response.context["message_list"][0]
        self.assertEqual(response.context["previous"], first_message.previous_message())

    def test_threadcreate(self):
        response = self.client.get(reverse("board_create"))
        self.assertEqual(response.status_code, 200)
        nb_threads = Thread.objects.count()
        response = self.client.post(
            reverse("board_create"), {"title": "Hello World!", "text": "Hello World!"}, follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Thread.objects.count(), nb_threads + 1)

    def test_threadcreateforpost(self):
        post = BlogPost.objects.published().latest()
        url = reverse("board_create_for_post", kwargs={"post": post.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_threadpost(self):
        old_message = self.threads[0].last_message
        Message(author=ActiveUser.objects.get(username="user1"), thread=self.threads[0], text="Hello World!").save()
        self.threads[0].refresh_from_db()
        self.assertNotEqual(self.threads[0].last_message, old_message)

    def test_threadrss(self):
        response = self.client.get(reverse("board_rss"))
        self.assertEqual(response.status_code, 200)

    def test_threadshow(self):
        urls = [
            "board_thread_show",
            "board_thread_show_last",
            "board_thread_show_unread",
        ]
        for url in urls:
            reversed_url = reverse(url, kwargs={"thread": self.threads[0].pk})
            response = self.client.get(reversed_url, follow=True)
            self.assertEqual(response.status_code, 200, url)

    def test_threadreply(self):
        nb_messages = Message.objects.count()
        url = reverse("board_thread_reply", kwargs={"thread": self.threads[0].pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("board_thread_reply", kwargs={"thread": self.threads[0].pk}), {"text": "Hello World!"}, follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.count(), nb_messages + 1)

    def test_threadmarkunread(self):
        url = reverse("board_thread_mark_unread", kwargs={"thread": self.threads[0].pk})
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)

    def test_deletemessage(self):
        # Log as admin
        self.client.login(username="admin", password="admin")
        user1 = ActiveUser.objects.get(username="admin")
        user2 = ActiveUser.objects.get(username="user1")

        # Create dummy thread
        thread = Thread(title="Hello World!")
        thread.save()
        msg1 = Message(author=user1, thread=thread, text="Hello 1")
        msg2 = Message(author=user1, thread=thread, text="Hello 2")
        msg1.save()
        msg2.save()

        # Add flags
        Flag.objects.read(user=user1, message=msg1)
        Flag.objects.read(user=user2, message=msg2)

        thread.refresh_from_db()
        self.assertEqual(thread.number, 2)
        self.assertEqual(thread.last_message, msg2)
        self.assertEqual(Flag.objects.get(user=user1, thread=thread).message, msg1)
        self.assertEqual(Flag.objects.get(user=user2, thread=thread).message, msg2)

        # Remove second message
        response = self.client.get(reverse("board_message_delete", kwargs={"message": msg2.pk}), follow=True)
        self.assertEqual(response.status_code, 200)

        self.assertEqual(Flag.objects.get(user=user1, thread=thread).message, msg1)
        self.assertEqual(Flag.objects.get(user=user2, thread=thread).message, msg1)

        thread.refresh_from_db()

        self.assertEqual(thread.number, 1)
        self.assertEqual(thread.last_message, msg1)
        with self.assertRaises(Message.DoesNotExist):
            Message.objects.get(pk=msg2.pk)

        # Remove first (and last) message
        response = self.client.get(reverse("board_message_delete", kwargs={"message": msg1.pk}))
        self.assertRedirects(response, reverse("board_latests"))

        with self.assertRaises(Flag.DoesNotExist):
            Flag.objects.get(user=user1, thread=thread)
        with self.assertRaises(Flag.DoesNotExist):
            Flag.objects.get(user=user2, thread=thread)

        with self.assertRaises(Message.DoesNotExist):
            Message.objects.get(pk=msg1.pk)
        with self.assertRaises(Thread.DoesNotExist):
            Thread.objects.get(pk=thread.pk)


class MessageViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")
        self.messages = Message.objects.filter(author=ActiveUser.objects.get(username="user1"))

    def test_messageshow(self):
        url = reverse("board_message_show", kwargs={"message": self.messages[0].pk})
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)

    def test_messageedit(self):
        message = self.messages[0]

        url = reverse("board_message_edit", kwargs={"message": message.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(url, {"text": "Hello World!"}, follow=True)
        message.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(message.text, "Hello World!")

    def test_messagemoderate(self):
        message = self.messages[0]
        self.client.login(username="admin", password="admin")

        url = reverse("board_message_moderate", kwargs={"message": message.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(url, {"text": "Hello World!", "moderated": True}, follow=True)
        message.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(message.text, "Hello World!")
        self.assertEqual(message.moderated, True)

    def test_markunread(self):
        url = reverse("board_message_mark_unread", kwargs={"message": self.messages[0].pk})
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)


class APITests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        user = ActiveUser.objects.get(username="admin")

        # Create dummy thread
        thread = Thread(title="Hello World!")
        thread.save()

        self.msg1 = Message(author=user, thread=thread, text="Hello 1")
        self.msg2 = Message(author=user, thread=thread, text="Hello 2")
        self.msg1.save()
        self.msg2.save()

    def test_message_detail(self):
        response = self.client.get(reverse("board_api_message-detail", kwargs={"pk": self.msg1.pk}), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["text"], "Hello 1")
        self.assertEqual(response.data["author"]["username"], "admin")

    def test_invalid_message_detail(self):
        response = self.client.get(reverse("board_api_message-detail", kwargs={"pk": -1}), format="json")
        self.assertEqual(response.status_code, 404)


class MentionTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user("author", "author@example.com", "author")
        self.alice = User.objects.create_user("alice", "alice@example.com", "alice")
        self.bob = User.objects.create_user("bob", "bob@example.com", "bob")
        self.thread = Thread.objects.create(title="Hello World!")

    def post(self, text, author=None):
        message = Message(author=author or self.author, thread=self.thread, text=text)
        message.save()
        return message

    def notified(self, message):
        return {
            n.recipient.get_username() for n in Notification.objects.filter(app="board", key=f"mention-{message.pk}")
        }

    def test_strip_quotes(self):
        self.assertEqual(strip_bbcode_quotes("a [quote]b[/quote] c").split(), ["a", "c"])
        self.assertEqual(strip_bbcode_quotes("a [quote=x]b [quote]c[/quote] d[/quote] e").split(), ["a", "e"])
        self.assertEqual(strip_bbcode_quotes("[quote]a[/quote] b [quote=y]c[/quote]").split(), ["b"])
        self.assertEqual(strip_bbcode_quotes("a [code]b[/code] c").split(), ["a", "c"])
        # An unclosed quote is not rendered as a quote
        self.assertEqual(strip_bbcode_quotes("[quote]a"), "[quote]a")

    def test_mentions(self):
        cases = [
            ("Salut @alice !", {self.alice}),
            ("@alice @ALICE @bob", {self.alice, self.bob}),
            ("Salut @unknown et @author", set()),
            ("[quote=bob]Salut @alice[/quote]", set()),
            ("[quote][quote]@alice[/quote] @bob[/quote]", set()),
            ("[quote]@alice[/quote] Bonjour @bob", {self.bob}),
            ("[quote]@alice[/quote] [code]@bob[/code]", set()),
            ("[quote]Bonjour @alice", {self.alice}),
        ]
        for text, expected in cases:
            self.assertEqual(Message(author=self.author, thread=self.thread, text=text).parse_anchors(), expected, text)

    def test_inactive_user(self):
        self.alice.is_active = False
        self.alice.save()
        self.assertEqual(self.notified(self.post("Salut @alice")), set())

    def test_notification_on_creation(self):
        message = self.post("Salut @alice, [quote]@bob[/quote]")
        self.assertEqual(self.notified(message), {"alice"})
        notification = Notification.objects.get(recipient=self.alice, app="board")
        self.assertEqual(notification.action, message.get_absolute_url())
        self.assertIn("author", notification.description)

    def test_notification_on_edition(self):
        message = self.post("Salut @alice")
        notification = Notification.objects.get(recipient=self.alice, app="board")

        message.modify(self.author, "Salut @alice et @bob")
        self.assertEqual(self.notified(message), {"alice", "bob"})
        # The notification of alice is left untouched
        self.assertEqual(Notification.objects.get(recipient=self.alice, app="board").pk, notification.pk)

        message.modify(self.author, "Salut @bob")
        self.assertEqual(self.notified(message), {"bob"})

    def test_notification_on_deletion(self):
        message = self.post("Salut @alice")
        message.delete()
        self.assertFalse(Notification.objects.filter(app="board").exists())

    def test_notification_on_thread_deletion(self):
        self.post("Salut @alice")
        self.post("Salut @bob")
        self.thread.delete()
        self.assertFalse(Notification.objects.filter(app="board").exists())

    def test_no_conflict_with_moderation(self):
        moderator = User.objects.create_superuser("moderator", "moderator@example.com", "moderator")
        message = self.post("Salut @alice", author=self.alice)
        mention = self.post("Coucou @alice", author=moderator)
        self.client.login(username="moderator", password="moderator")
        self.client.post(
            reverse("board_message_moderate", kwargs={"message": message.pk}), {"text": "...", "moderated": True}
        )
        self.assertEqual(Notification.objects.filter(recipient=self.alice, app="board").count(), 2)
        self.assertEqual(self.notified(mention), {"alice"})

    def test_feedback_on_reply(self):
        self.post("Premier message")
        self.client.login(username="author", password="author")
        response = self.client.post(
            reverse("board_thread_reply", kwargs={"thread": self.thread.pk}), {"text": "@bob @alice"}
        )
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)], ["Une notification a été envoyée à alice et bob."]
        )

    def test_feedback_on_creation(self):
        self.client.login(username="author", password="author")
        response = self.client.post(reverse("board_create"), {"title": "Sujet", "text": "Salut @alice"})
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)], ["Une notification a été envoyée à alice."]
        )

    def test_feedback_on_edition(self):
        message = self.post("Salut @alice")
        self.client.login(username="author", password="author")
        response = self.client.post(
            reverse("board_message_edit", kwargs={"message": message.pk}), {"text": "Salut @alice et @bob"}
        )
        self.assertIn("Une notification a été envoyée à bob.", [str(m) for m in get_messages(response.wsgi_request)])

    def test_mention_input(self):
        self.post("Premier message")
        self.client.login(username="author", password="author")
        response = self.client.get(reverse("board_thread_show", kwargs={"thread": self.thread.pk}))
        self.assertContains(response, "mention-input")
        self.assertContains(response, f'data-mention-url="{reverse("profile_api_list")}"')


class FormsTests(TestCase):
    def test_moderated_is_a_boolean(self):
        for value, expected in (("True", True), ("False", False)):
            form = MessageModerateForm({"text": "Texte", "moderated": value})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertIs(form.cleaned_data["moderated"], expected)

    def test_invalid_moderated(self):
        self.assertIn("moderated", MessageModerateForm({"text": "Texte", "moderated": "yes"}).errors)
