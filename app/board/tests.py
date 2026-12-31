from datetime import timedelta

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils.timezone import now

from blog.models import BlogPost
from board.forms import MessageModerateForm
from board.models import BlogBoardLink, Flag, Message, Thread
from helpers.mentions import strip_bbcode_quotes
from notifications.models import Notification
from profile.models import ActiveUser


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

    def test_threadlist_sends_ten_authors(self):
        # The CSS chooses how many avatars are displayed, and computes the number of hidden ones from --total
        thread = Thread.objects.create(title="Crowded", slug="crowded")
        authors = [User.objects.create_user(f"author{i}") for i in range(15)]
        for author in authors:
            Message.objects.create(author=author, thread=thread, text="Hello")

        response = self.client.get(reverse("board_latests"))
        self.assertContains(response, 'style="--total: 15"', count=1)
        for i, author in enumerate(authors):
            count = 1 if i < 10 else 0
            self.assertContains(response, f'title="{author.username}" class="avatar verysmallavatar"', count=count)

    def test_most_active_authors_loads_the_profiles(self):
        thread = Thread.objects.create(title="Crowded", slug="crowded")
        authors = [User.objects.create_user(f"author{i}") for i in range(5)]
        for author in [*authors, authors[3]]:
            Message.objects.create(author=author, thread=thread, text="Hello")

        with self.assertNumQueries(2):
            most_active = thread.most_active_authors()
            self.assertEqual([author.profile.user_id for author in most_active], [author.pk for author in most_active])
        # The author of the thread, then the most active ones
        self.assertEqual(most_active, [authors[0], authors[3], authors[1], authors[2], authors[4]])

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

    def test_threadshow_linked_post(self):
        thread = self.threads[0]
        BlogBoardLink.objects.filter(thread=thread).delete()
        url = reverse("board_thread_show", kwargs={"thread": thread.pk, "slug": thread.slug})
        self.assertNotContains(self.client.get(url), 'class="board-post"')

        post = BlogPost.objects.published().latest()
        BlogBoardLink.objects.filter(post=post).delete()
        BlogBoardLink.objects.create(thread=thread, post=post)
        response = self.client.get(url)
        self.assertContains(response, 'class="board-post"', count=1)
        self.assertContains(response, reverse("blog_post_show", kwargs={"pk": post.pk, "slug": post.slug}))

    def test_threadshow_highlights_mentions(self):
        thread = self.threads[0]
        author = User.objects.get(username="admin")
        message = Message.objects.create(author=author, thread=thread, text="Salut @user1 et @admin")
        url = reverse("board_message_show", kwargs={"message": message.pk})
        highlighted = 'Salut <span class="highlight">@user1</span> et @admin'
        self.assertContains(self.client.get(url, follow=True), highlighted, count=1)
        self.client.logout()
        self.assertContains(self.client.get(url, follow=True), "Salut @user1 et @admin", count=1)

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
        response = self.client.post(url, follow=True)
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
        response = self.client.post(reverse("board_message_delete", kwargs={"message": msg2.pk}), follow=True)
        self.assertEqual(response.status_code, 200)

        self.assertEqual(Flag.objects.get(user=user1, thread=thread).message, msg1)
        self.assertEqual(Flag.objects.get(user=user2, thread=thread).message, msg1)

        thread.refresh_from_db()

        self.assertEqual(thread.number, 1)
        self.assertEqual(thread.last_message, msg1)
        with self.assertRaises(Message.DoesNotExist):
            Message.objects.get(pk=msg2.pk)

        # Remove first (and last) message
        response = self.client.post(reverse("board_message_delete", kwargs={"message": msg1.pk}))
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
        response = self.client.post(url, follow=True)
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

        # Once read, it is only removed with the message
        Notification.objects.get(recipient=self.bob, app="board").mark_read()
        message.modify(self.author, "Salut")
        self.assertEqual(self.notified(message), {"bob"})
        message.delete()
        self.assertFalse(Notification.objects.filter(app="board").exists())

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

    def test_moderation_notification(self):
        User.objects.create_superuser("moderator", "moderator@example.com", "moderator")
        first, second = self.post("Premier", author=self.alice), self.post("Second", author=self.alice)
        self.client.login(username="moderator", password="moderator")
        form = {"text": "...", "moderated": True}
        self.client.post(reverse("board_message_moderate", kwargs={"message": first.pk}), form)
        # Another moderation in the same thread
        self.client.post(reverse("board_message_moderate", kwargs={"message": second.pk}), form)
        notifications = Notification.objects.filter(recipient=self.alice)
        self.assertEqual(
            [notification.action for notification in notifications],
            [first.get_absolute_url(), second.get_absolute_url()],
        )

        # Removed with the message it is about
        first.delete()
        self.assertEqual(notifications.get().action, second.get_absolute_url())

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
        self.assertContains(response, f'data-mention-url="{reverse("profile_api_list")}"')


class FormsTests(TestCase):
    def test_moderated_is_a_boolean(self):
        for value, expected in (("True", True), ("False", False)):
            form = MessageModerateForm({"text": "Texte", "moderated": value})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertIs(form.cleaned_data["moderated"], expected)

    def test_invalid_moderated(self):
        self.assertIn("moderated", MessageModerateForm({"text": "Texte", "moderated": "yes"}).errors)


class BoardViewsBehaviourTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.admin = User.objects.get(username="admin")
        self.user1 = User.objects.get(username="user1")
        self.thread = Thread.objects.create(title="Sujet de test")
        self.messages = []
        base = now() - timedelta(hours=1)
        for i in range(11):
            message = Message.objects.create(author=self.admin, thread=self.thread, text=f"Message {i}")
            Message.objects.filter(pk=message.pk).update(date=base + timedelta(minutes=i))
            message.refresh_from_db()
            self.messages.append(message)
        self.thread.refresh_from_db()

    def thread_url(self, page):
        kwargs = {"thread": self.thread.pk, "slug": self.thread.slug, "page": page}
        return reverse("board_thread_show", kwargs=kwargs) + "#new"

    def message_url(self, message):
        return reverse("board_message_show", kwargs={"message": message.pk})

    def test_unread_redirect(self):
        self.client.login(username="user1", password="user1")
        url = reverse("board_thread_show_unread", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
        # Position of the last read message, and page of the first unread one (or of the last message)
        for index, page in [(0, 1), (8, 1), (9, 2), (10, 2)]:
            Flag.objects.read(self.user1, self.messages[index], force=True)
            response = self.client.get(url)
            self.assertRedirects(response, self.thread_url(page), fetch_redirect_response=False, msg_prefix=str(index))

    def test_delete_redirects_to_previous_message(self):
        self.client.login(username="admin", password="admin")
        response = self.client.post(reverse("board_message_delete", kwargs={"message": self.messages[5].pk}))
        self.assertRedirects(response, self.message_url(self.messages[4]), fetch_redirect_response=False)
        self.assertFalse(Message.objects.filter(pk=self.messages[5].pk).exists())

    def test_delete_redirects_to_next_message(self):
        self.client.login(username="admin", password="admin")
        response = self.client.post(reverse("board_message_delete", kwargs={"message": self.messages[0].pk}))
        self.assertRedirects(response, self.message_url(self.messages[1]), fetch_redirect_response=False)
        self.assertFalse(Message.objects.filter(pk=self.messages[0].pk).exists())

    def test_delete_own_recent_message(self):
        message = Message.objects.create(author=self.user1, thread=self.thread, text="Récent")
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("board_message_delete", kwargs={"message": message.pk}))
        self.assertRedirects(response, self.message_url(self.messages[-1]), fetch_redirect_response=False)
        self.assertFalse(Message.objects.filter(pk=message.pk).exists())

    def test_delete_own_old_message(self):
        message = self.messages[-1]
        Message.objects.filter(pk=message.pk).update(author=self.user1)
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("board_message_delete", kwargs={"message": message.pk}))
        self.assertRedirects(response, self.message_url(message), fetch_redirect_response=False)
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)],
            ["Vous ne disposez que de 5 minutes pour supprimer ce message, et elles sont malheureusement écoulées."],
        )

    def test_delete_message_of_someone_else(self):
        message = self.messages[-1]
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("board_message_delete", kwargs={"message": message.pk}))
        self.assertRedirects(response, self.message_url(message), fetch_redirect_response=False)
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())

    def test_delete_thread(self):
        url = reverse("board_thread_delete", kwargs={"thread": self.thread.pk})
        self.client.login(username="user1", password="user1")
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Thread.objects.filter(pk=self.thread.pk).exists())

        self.client.login(username="admin", password="admin")
        self.assertRedirects(self.client.post(url), reverse("board_latests"), fetch_redirect_response=False)
        self.assertFalse(Thread.objects.filter(pk=self.thread.pk).exists())

    def test_delete_several_messages(self):
        # Several messages are deleted at once by the admin, or with their author
        user2 = User.objects.create_user("user2")
        Flag.objects.read(self.user1, self.messages[-1])
        Flag.objects.read(user2, self.messages[0])
        deleted = [self.messages[0], *self.messages[-3:]]
        Message.objects.filter(pk__in=[message.pk for message in deleted]).delete()
        connection.check_constraints()
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.last_message, self.messages[-4])
        self.assertEqual(self.thread.number, len(self.messages) - 4)
        # The members keep following the thread, except if they have not read any of the remaining messages
        flag = Flag.objects.get(thread=self.thread)
        self.assertEqual((flag.user, flag.message), (self.user1, self.messages[-4]))
        self.assertIn(self.thread, self.client.get(reverse("board_latests")).context["thread_list"])

        Message.objects.filter(thread=self.thread).delete()
        self.assertFalse(Thread.objects.filter(pk=self.thread.pk).exists())
        connection.check_constraints()

    def test_admin_does_not_edit_messages(self):
        self.client.login(username="admin", password="admin")
        message = self.messages[0]
        self.assertEqual(self.client.get(reverse("admin:board_message_add")).status_code, 403)
        url = reverse("admin:board_message_change", args=[message.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"author": self.user1.pk, "thread": 1, "text": "Modifié", "moderated": "on"})
        message.refresh_from_db()
        self.assertEqual(message.author, self.user1)
        self.assertEqual((message.thread, message.text, message.moderated), (self.thread, "Message 0", False))

    def test_actions_require_post_and_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.login(username="admin", password="admin")
        Flag.objects.read(self.admin, self.messages[-1])
        for url in (
            reverse("board_thread_delete", kwargs={"thread": self.thread.pk}),
            reverse("board_thread_mark_read", kwargs={"thread": self.thread.pk}),
            reverse("board_thread_mark_unread", kwargs={"thread": self.thread.pk}),
            reverse("board_message_delete", kwargs={"message": self.messages[0].pk}),
            reverse("board_message_mark_unread", kwargs={"message": self.messages[0].pk}),
        ):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 405)
                self.assertEqual(client.post(url).status_code, 403)
        self.assertEqual(Message.objects.filter(thread=self.thread).count(), len(self.messages))
        self.assertEqual(Flag.objects.get(user=self.admin, thread=self.thread).message, self.messages[-1])

    def test_create_thread(self):
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("board_create"), {"title": "Nouveau sujet", "text": "Premier message"})
        thread = Thread.objects.latest()
        self.assertEqual(thread.title, "Nouveau sujet")
        self.assertEqual(thread.number, 1)
        self.assertEqual(thread.last_message.text, "Premier message")
        self.assertEqual(thread.last_message.author, self.user1)
        self.assertFalse(BlogBoardLink.objects.filter(thread=thread).exists())
        self.assertRedirects(
            response,
            reverse("board_thread_show_last", kwargs={"thread": thread.pk, "slug": thread.slug}),
            fetch_redirect_response=False,
        )

    def test_create_thread_for_post(self):
        post = BlogPost.objects.published().latest()
        BlogBoardLink.objects.filter(post=post).delete()
        self.client.login(username="user1", password="user1")
        response = self.client.post(
            reverse("board_create_for_post", kwargs={"post": post.pk}), {"title": "Commentaire", "text": "Salut @admin"}
        )
        thread = Thread.objects.latest()
        self.assertEqual(thread.title, "Commentaire")
        self.assertEqual(thread.number, 1)
        self.assertEqual(thread.last_message.text, "Salut @admin")
        self.assertEqual(thread.last_message.author, self.user1)
        self.assertEqual(BlogBoardLink.objects.get(thread=thread).post, post)
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)], ["Une notification a été envoyée à admin."]
        )
        self.assertRedirects(
            response,
            reverse("board_thread_show_last", kwargs={"thread": thread.pk, "slug": thread.slug}),
            fetch_redirect_response=False,
        )

    def test_thread_lists_are_annotated(self):
        Flag.objects.read(self.user1, self.messages[3])
        self.client.login(username="user1", password="user1")
        for url in ["board_latests", "board_archives"]:
            response = self.client.get(reverse(url))
            for thread in response.context["thread_list"]:
                self.assertIn(thread.status, (Thread.STATUS_UNREAD, Thread.STATUS_READ, Thread.STATUS_UPDATED), url)
        response = self.client.get(reverse("board_latests"))
        thread = next(thread for thread in response.context["thread_list"] if thread.pk == self.thread.pk)
        self.assertEqual(thread.status, Thread.STATUS_UPDATED)
        self.assertEqual(thread.flag.message, self.messages[3])

    def test_thread_list_actions(self):
        read = reverse("board_thread_mark_read", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
        unread = reverse("board_thread_mark_unread", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
        delete = reverse("board_thread_delete", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
        lists = ["board_latests", "board_archives", "board_followed"]

        for name in lists[:2]:
            self.assertNotContains(self.client.get(reverse(name)), "board-threadlist-actions")

        for username, can_delete in (("user1", False), ("admin", True)):
            self.client.login(username=username, password=username)
            user = User.objects.get(username=username)
            for index, shown, hidden in ((3, read, unread), (-1, unread, read)):
                Flag.objects.read(user, self.messages[index], force=True)
                for name in lists:
                    with self.subTest(username=username, index=index, name=name):
                        response = self.client.get(reverse(name))
                        self.assertContains(response, f'formaction="{shown}"', count=1)
                        self.assertNotContains(response, f'formaction="{hidden}"')
                        self.assertContains(response, f'formaction="{delete}"', count=int(can_delete))

        self.assertNotContains(self.client.get(reverse("homepage")), "board-threadlist-actions")

    def test_mark_thread_read(self):
        Flag.objects.read(self.user1, self.messages[3])
        self.client.login(username="user1", password="user1")
        self.client.post(reverse("board_thread_mark_read", kwargs={"thread": self.thread.pk}))
        self.assertEqual(Flag.objects.get(user=self.user1, thread=self.thread).message, self.messages[-1])

    def test_thread_actions_redirect_to_the_list(self):
        self.client.login(username="admin", password="admin")
        latests = reverse("board_latests")
        followed = reverse("board_followed_unread", kwargs={"page": 2})
        for name in ("board_thread_mark_read", "board_thread_mark_unread", "board_thread_delete"):
            url = reverse(name, kwargs={"thread": self.thread.pk})
            data = {"next": followed}
            if name != "board_thread_delete":
                for unsafe in ("https://example.com/", "//example.com/", ""):
                    response = self.client.post(url, {"next": unsafe})
                    self.assertRedirects(response, latests, fetch_redirect_response=False)
            self.assertRedirects(self.client.post(url, data), followed, fetch_redirect_response=False)
        # The page may no longer exist
        self.assertEqual(self.client.get(followed).status_code, 200)

    def reply(self, text="Ma réponse"):
        return self.client.post(reverse("board_thread_reply", kwargs={"thread": self.thread.pk}), {"text": text})

    def last_page(self):
        return self.client.get(reverse("board_thread_show_last", kwargs={"thread": self.thread.pk}))

    def test_reply_warns_about_unread_messages(self):
        self.client.login(username="user1", password="user1")
        Flag.objects.read(self.user1, self.messages[8], force=True)

        response = self.reply()
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)],
            ["2 messages que vous n'aviez pas lus ont été postés avant le vôtre."],
        )

        reply = Message.objects.filter(thread=self.thread).latest()
        response = self.last_page()
        self.assertEqual(response.context["missed"], {"message": reply.pk, "first": self.messages[9].pk, "count": 2})
        self.assertContains(response, "2 messages que vous n&#x27;aviez pas lus ont été postés avant le vôtre.")
        self.assertContains(response, reverse("board_message_show", kwargs={"message": self.messages[9].pk}))

        # The banner is only displayed once
        response = self.last_page()
        self.assertNotIn("missed", response.context)

    def test_reply_warns_about_message_posted_while_writing(self):
        self.client.login(username="user1", password="user1")
        self.last_page()
        other = Message.objects.create(author=self.admin, thread=self.thread, text="Réponse concurrente")

        response = self.reply()
        self.assertEqual(
            [str(m) for m in get_messages(response.wsgi_request)],
            ["Un message que vous n'aviez pas lu a été posté avant le vôtre."],
        )
        response = self.last_page()
        self.assertEqual(response.context["missed"]["first"], other.pk)
        self.assertContains(response, "Un message que vous n&#x27;aviez pas lu a été posté avant le vôtre.")

    def test_reply_without_unread_messages(self):
        self.client.login(username="user1", password="user1")
        self.last_page()

        response = self.reply()
        self.assertEqual(list(get_messages(response.wsgi_request)), [])
        self.assertNotIn("missed", self.last_page().context)

    def test_reply_without_flag(self):
        self.client.login(username="user1", password="user1")

        response = self.reply()
        self.assertEqual(list(get_messages(response.wsgi_request)), [])
        self.assertNotIn("missed", self.last_page().context)
