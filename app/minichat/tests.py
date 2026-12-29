from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape
from django.utils.lorem_ipsum import words
from django.utils.safestring import mark_safe
from rest_framework.test import APITestCase

from minichat.models import INPUT_MAX_LENGTH, MESSAGE_MAX_LENGTH, Message, split_text
from minichat.templatetags.minichat import highlight_anchor, urlize2, urlize3
from notifications.models import Notification


class ViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_archives(self):
        response = self.client.get(reverse("minichat_archives"))
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse("minichat_archives"), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_archives_redirect_to_current_month(self):
        # The month is computed for each request, not when the URLconf is loaded
        for current in (datetime(2031, 1, 31, 23, 59), datetime(2031, 2, 1, 0, 0)):
            with mock.patch("helpers.views.now", return_value=current):
                response = self.client.get(reverse("minichat_archives"))
            self.assertRedirects(
                response,
                reverse("minichat_archives", kwargs={"year": current.year, "month": current.month}),
                fetch_redirect_response=False,
            )


class AnchorTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.users = User.objects.filter(is_active=True).order_by("pk")

    def test_single(self):
        anchored = self.users[1]
        formats = [
            "Hello @{}!",
            "Hello@{}!",
            "@{}",
            "@@{}",
            "@{}@",
        ]
        for frmt in formats:
            message = Message(user=self.users[0], text=frmt.format(anchored.get_username()))
            self.assertListEqual(message.parse_anchors(), [anchored], msg=f"format: {frmt}")

    def test_multiple(self):
        formats = [
            "Hello @{0} @{1}",
            "@{0}@{1}",
            "@{0}@{0}@{1}",
        ]
        for frmt in formats:
            message = Message(
                user=self.users[0], text=frmt.format(self.users[0].get_username(), self.users[1].get_username())
            )
            self.assertListEqual(message.parse_anchors(), [self.users[0], self.users[1]], msg=f"format: {frmt}")

    def test_invalid(self):
        anchored = self.users[:2]
        formats = [
            "@{0}abcdefghijklmnopqrstuvwxyz",  # ... and expect this is not a valid username
            "@ {0}",
        ]
        for frmt in formats:
            message = Message(
                user=self.users[0], text=frmt.format(anchored[0].get_username(), anchored[1].get_username())
            )
            self.assertListEqual(message.parse_anchors(), [], msg=f"format: {frmt}")

    def test_dotted_username_and_email(self):
        dotted = User.objects.create_user("jean.dupont", "jean@lexpage.net", "password")
        example = User.objects.create_user("example", "example@lexpage.net", "password")
        self.assertListEqual(Message(user=self.users[0], text="Hello @jean.dupont.").parse_anchors(), [dotted])
        self.assertListEqual(Message(user=self.users[0], text="jean@example.com").parse_anchors(), [])
        self.assertListEqual(Message(user=self.users[0], text="https://masto.social/@example").parse_anchors(), [])
        self.assertListEqual(Message(user=self.users[0], text="@example, salut").parse_anchors(), [example])


class FiltersTests(TestCase):
    def test_highlight_anchor(self):
        highlighted = '<span class="highlight">@a.b</span>'
        self.assertEqual(highlight_anchor("Salut @a.b.", "a.b"), f"Salut {highlighted}.")
        self.assertEqual(highlight_anchor("@axb @a.bc @a.b", "a.b"), f"@axb @a.bc {highlighted}")

    def test_highlight_anchor_ignores_case(self):
        self.assertEqual(highlight_anchor("@Bob @bobby", "bob"), '<span class="highlight">@Bob</span> @bobby')
        self.assertEqual(highlight_anchor("@bob @alice", "Bob"), '<span class="highlight">@bob</span> @alice')

    def test_highlight_anchor_ignores_html_attributes(self):
        link = '<a href="http://x.org/?u=@bob" title="@bob">'
        self.assertEqual(
            highlight_anchor(mark_safe(f"{link}@bob</a>"), "bob"),
            f'{link}<span class="highlight">@bob</span></a>',
        )

    def test_urlize_with_parentheses_and_punctuation(self):
        url = "https://en.wikipedia.org/wiki/X_(y)"
        self.assertEqual(
            urlize2(f"Voir {url}. Et https://a.com/?a=1&b=2", "lien"),
            f'Voir <a href="{url}" rel="nofollow">lien</a>. '
            'Et <a href="https://a.com/?a=1&amp;b=2" rel="nofollow">lien</a>',
        )
        self.assertEqual(
            urlize2('"https://a.com"', "lien"), '&quot;<a href="https://a.com" rel="nofollow">lien</a>&quot;'
        )

    def test_urlize_autoescape(self):
        link = '<a href="https://a.com" rel="nofollow">lien</a>'
        self.assertEqual(urlize2("<b>https://a.com</b>", "lien"), f"&lt;b&gt;{link}&lt;/b&gt;")
        self.assertEqual(urlize2("<b> https://a.com </b>", "lien", autoescape=False), f"<b> {link} </b>")

    def test_urlize3(self):
        icon = (
            '<a href="https://a.com" title="https://a.com" data-bs-toggle="tooltip" data-bs-placement="top" '
            'data-bs-container="body" class="fa-solid fa-up-right-from-square" rel="nofollow"></a>'
        )
        self.assertEqual(urlize3("<b>https://a.com</b>"), f"&lt;b&gt;{icon}&lt;/b&gt;")
        self.assertEqual(urlize3("<b> https://a.com </b>", autoescape=False), f"<b> {icon} </b>")
        self.assertEqual(urlize3("Pas de lien"), "Pas de lien")


class SplitTextTests(TestCase):
    def assertValidParts(self, parts, limit=MESSAGE_MAX_LENGTH):
        for part in parts:
            self.assertGreater(len(part), 0)
            self.assertLessEqual(len(part), limit)
            self.assertEqual(part, part.strip(" "))

    def test_limits(self):
        self.assertEqual(MESSAGE_MAX_LENGTH, Message._meta.get_field("text").max_length)
        self.assertEqual(INPUT_MAX_LENGTH, 300)

    def test_empty(self):
        self.assertEqual(split_text(""), [])
        self.assertEqual(split_text("   "), [])

    def test_short_text(self):
        self.assertEqual(split_text("Hello World!"), ["Hello World!"])

    def test_strip_spaces(self):
        self.assertEqual(split_text("  Hello World!  "), ["Hello World!"])

    def test_below_limit(self):
        text = "a" * (MESSAGE_MAX_LENGTH - 1)
        self.assertEqual(split_text(text), [text])

    def test_at_limit(self):
        text = "a" * MESSAGE_MAX_LENGTH
        self.assertEqual(split_text(text), [text])

    def test_at_limit_with_spaces(self):
        text = "a " * (MESSAGE_MAX_LENGTH // 2 - 1) + "ab"
        self.assertEqual(len(text), MESSAGE_MAX_LENGTH)
        self.assertEqual(split_text(text), [text])

    def test_above_limit_without_space(self):
        text = "a" * (MESSAGE_MAX_LENGTH + 1)
        self.assertEqual(split_text(text), ["a" * MESSAGE_MAX_LENGTH, "a"])

    def test_input_limit_without_space(self):
        text = "a" * INPUT_MAX_LENGTH
        self.assertEqual(split_text(text), ["a" * MESSAGE_MAX_LENGTH, "a" * (INPUT_MAX_LENGTH - MESSAGE_MAX_LENGTH)])

    def test_many_hard_cuts(self):
        text = "a" * (3 * MESSAGE_MAX_LENGTH)
        self.assertEqual(split_text(text), ["a" * MESSAGE_MAX_LENGTH] * 3)

    def test_space_right_after_limit(self):
        # Space at index MESSAGE_MAX_LENGTH: first part has exactly MESSAGE_MAX_LENGTH chars
        first, second = "a" * MESSAGE_MAX_LENGTH, "b" * 10
        self.assertEqual(split_text(f"{first} {second}"), [first, second])

    def test_space_at_limit(self):
        # Space at index MESSAGE_MAX_LENGTH - 1: the text exceeds the limit by one char
        first, second = "a" * (MESSAGE_MAX_LENGTH - 1), "b"
        text = f"{first} {second}"
        self.assertEqual(len(text), MESSAGE_MAX_LENGTH + 1)
        self.assertEqual(split_text(text), [first, second])

    def test_space_two_after_limit(self):
        # Space at index MESSAGE_MAX_LENGTH + 1: no space can be used, hard cut
        text = "a" * (MESSAGE_MAX_LENGTH + 1) + " b"
        self.assertEqual(split_text(text), ["a" * MESSAGE_MAX_LENGTH, "a b"])

    def test_split_on_last_space(self):
        words_ = ["word"] * 100
        text = " ".join(words_)
        parts = split_text(text)
        self.assertValidParts(parts)
        self.assertEqual(" ".join(parts), text)
        # Parts are as long as possible
        for part, following in zip(parts, parts[1:], strict=False):
            self.assertGreater(len(part) + 1 + len(following.split(" ")[0]), MESSAGE_MAX_LENGTH)

    def test_no_word_is_cut(self):
        text = "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 5
        parts = split_text(text)
        self.assertValidParts(parts)
        self.assertEqual(" ".join(parts), text.strip())

    def test_multiple_spaces_at_cut(self):
        first, second = "a" * (MESSAGE_MAX_LENGTH - 5), "b" * 10
        self.assertEqual(split_text(f"{first}{' ' * 10}{second}"), [first, second])

    def test_spaces_around_limit(self):
        first, second = "a" * (MESSAGE_MAX_LENGTH - 2), "b" * 10
        self.assertEqual(split_text(f"{first}    {second}"), [first, second])

    def test_long_word_after_short_one(self):
        # Splitting on the first space leads to a part that still needs a hard cut
        text = "a " + "b" * (INPUT_MAX_LENGTH - 2)
        parts = split_text(text)
        self.assertEqual(parts, ["a", "b" * MESSAGE_MAX_LENGTH, "b" * (INPUT_MAX_LENGTH - 2 - MESSAGE_MAX_LENGTH)])

    def test_mixed_hard_cut_and_space(self):
        text = "a" * (MESSAGE_MAX_LENGTH + 20) + " " + "b" * 50
        self.assertEqual(split_text(text), ["a" * MESSAGE_MAX_LENGTH, "a" * 20 + " " + "b" * 50])

    def test_custom_limit(self):
        self.assertEqual(split_text("ab cd ef", 5), ["ab cd", "ef"])
        self.assertEqual(split_text("abcdef", 5), ["abcde", "f"])
        self.assertEqual(split_text("abcde f", 5), ["abcde", "f"])

    def test_non_ascii(self):
        text = "é" * MESSAGE_MAX_LENGTH + " " + "😀" * 10
        self.assertEqual(split_text(text), ["é" * MESSAGE_MAX_LENGTH, "😀" * 10])


class SubstituteTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.users = User.objects.order_by("pk")
        self.author = self.users[0]
        Message(user=self.author, text="Older message").save()
        Message(user=self.author, text="Hello World!").save()

    def test_no_message(self):
        message = Message(user=self.users[1], text="s/nothing/todo")
        self.assertIsNone(message.substitute())

    def test_message_selection(self):
        # Create new message from another author
        other_message = Message(user=self.users[1], text="Another message")
        other_message.save()

        message = Message(user=self.author, text="s/nothing/todo")
        modified = message.substitute()

        self.assertEqual(modified.user, self.author)
        self.assertEqual(modified.text, "Hello World!")

        # Remove the other message
        other_message.delete()

    def test_valid_substitution(self):
        message = Message(user=self.author, text="s/World!/Universe!?")
        self.assertEqual(message.substitute().text, "Hello Universe!?")

    def test_valid_multiple_substitutions(self):
        message = Message(user=self.author, text="s/o/p")
        self.assertEqual(message.substitute().text, "Hellp World!")

    def test_empty_pattern(self):
        message = Message(user=self.author, text="s/o/")
        self.assertEqual(message.substitute().text, "Hell World!")

    def test_empty_match(self):
        message = Message(user=self.author, text="s//o")
        self.assertIsNone(message.substitute())

    def test_no_match(self):
        message = Message(user=self.author, text="s/bye/nothing")
        self.assertEqual(message.substitute().text, "Hello World!")


class ApiTests(APITestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.users = User.objects.all()
        self.author = self.users[0]

    def test_post_login_required(self):
        url = reverse("minichat_post")
        response = self.client.post(url, {"text": "foo"})
        self.assertEqual(response.status_code, 403)

    def test_unallowed_methods(self):
        """Get Delete and Put are not allowed"""
        self.client.login(username="user1", password="user1")
        for method in ("get", "put", "delete", "patch"):
            response = getattr(self.client, method)(reverse("minichat_post"))
            self.assertEqual(response.status_code, 405)

    def test_old_message_cant_be_modified(self):
        self.client.login(username="user1", password="user1")
        Message.objects.all().delete()
        self.assertEqual(len(Message.objects.all()), 0)
        response = self.client.post(reverse("minichat_post"), {"text": "Hello World!"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["text"], "Hello World!")
        self.assertEqual(len(Message.objects.all()), 1)

        latest_message = Message.objects.latest()
        latest_message.date = latest_message.date - timedelta(minutes=6)
        latest_message.save()

        response = self.client.post(reverse("minichat_post"), {"text": "s/hello/world"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(Message.objects.all()), 1)
        latest_message.refresh_from_db()
        self.assertEqual(latest_message.text, "Hello World!")

    def test_substitute(self):
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("minichat_post"), {"text": "Hello World!"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["text"], "Hello World!")
        self.assertEqual(Message.objects.last().text, "Hello World!")
        response = self.client.post(reverse("minichat_post"), {"text": "s/World/John"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.last().text, "Hello John!")
        self.client.logout()

    def test_notifications_after_message_update(self):
        users = [
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
            for username in ("fake1", "fake2", "fake3")
        ]
        for user in users:
            user.save()
        self.client.login(username="user1", password="user1")
        Notification.objects.all().delete()

        response = self.client.post(reverse("minichat_post"), {"text": "hello @fake1 @fake2"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(Notification.objects.all()), 2)

        response = self.client.post(reverse("minichat_post"), {"text": "s/hello/world"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(Notification.objects.all()), 2)

        # Check that fake1 and fake2 have a notification with NEW text
        self.assertIn("world", Notification.objects.get(recipient=users[0]).description)
        self.assertIn("world", Notification.objects.get(recipient=users[1]).description)

        response = self.client.post(reverse("minichat_post"), {"text": "s/@fake1/@fake3"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(Notification.objects.all()), 2)

        # Check that fake1 has no notification
        self.assertEqual(len(Notification.objects.filter(recipient=users[0])), 0)

        # Check that fake2 has a notification with NEW text
        self.assertIn("world", Notification.objects.get(recipient=users[1]).description)

        # Check that fake3 has a notification
        self.assertIn("world", Notification.objects.get(recipient=users[2]).description)

    def test_notification_state_after_message_update(self):
        users = [User.objects.create_user(username) for username in ("fake1", "fake2", "fake3")]
        self.client.login(username="user1", password="user1")
        self.client.post(reverse("minichat_post"), {"text": "hello @fake1 @fake2 @fake3"})
        read, unread, deleted = (Notification.objects.get(recipient=user) for user in users)
        read.mark_read()
        deleted.delete()

        self.client.post(reverse("minichat_post"), {"text": "s/hello/<world>"})
        for notification, text in ((read, "hello @fake1"), (unread, "&lt;world&gt; @fake1")):
            before = (notification.date, notification.read_at)
            notification.refresh_from_db()
            self.assertEqual((notification.date, notification.read_at), before)
            self.assertIn(text, notification.description)
        self.assertFalse(Notification.objects.filter(recipient=users[2]).exists())

        # Only the unread notifications are removed with the mention
        self.client.post(reverse("minichat_post"), {"text": "s/@fake1 @fake2/personne"})
        self.assertEqual(Notification.objects.get(app="minichat"), read)

    def test_notification_of_long_message_with_escaped_characters(self):
        # Once escaped, an apostrophe takes 6 characters in the description
        user = User.objects.create_user("fake1")
        self.client.login(username="user1", password="user1")
        text = "@fake1 " + "'" * (MESSAGE_MAX_LENGTH - 10)
        response = self.client.post(reverse("minichat_post"), {"text": text})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Message.objects.last().text, text)
        self.assertIn(escape(text), Notification.objects.get(recipient=user).description)

        # Same thing when the message is modified
        self.client.post(reverse("minichat_post"), {"text": "s/@fake1/@fake1 &"})
        self.assertIn("@fake1 &amp;", Notification.objects.get(recipient=user).description)

    def test_multiple_notifications(self):
        for username in ("user2", "user3"):
            User.objects.create_user(username=username, email=f"{username}@example.com", password="top_secret")
        Notification.objects.all().delete()
        self.assertEqual(len(Notification.objects.all()), 0)
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("minichat_post"), {"text": "@admin hello @user2 @user3"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["text"], "@admin hello @user2 @user3")
        self.assertEqual(Message.objects.last().text, "@admin hello @user2 @user3")
        self.assertEqual(len(Notification.objects.all()), 3)
        self.client.logout()

    def test_post_login(self):
        self.client.login(username="user1", password="user1")
        response = self.client.post(reverse("minichat_post"), {"text": "Hello World!"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["text"], "Hello World!")
        self.assertEqual(Message.objects.last().text, "Hello World!")
        self.client.logout()

    def post(self, text):
        self.client.login(username="user1", password="user1")
        Message.objects.all().delete()
        return self.client.post(reverse("minichat_post"), {"text": text})

    def stored_texts(self):
        return list(Message.objects.order_by("pk").values_list("text", flat=True))

    def test_post_at_message_limit(self):
        text = "a" * MESSAGE_MAX_LENGTH
        response = self.post(text)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.stored_texts(), [text])
        self.assertEqual(len(response.data["messages"]), 1)

    def test_post_above_message_limit(self):
        text = "a" * MESSAGE_MAX_LENGTH + " b"
        response = self.post(text)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.stored_texts(), ["a" * MESSAGE_MAX_LENGTH, "b"])
        self.assertEqual(len(response.data["messages"]), 2)

    def test_post_above_message_limit_without_space(self):
        text = "a" * (MESSAGE_MAX_LENGTH + 1)
        response = self.post(text)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.stored_texts(), ["a" * MESSAGE_MAX_LENGTH, "a"])

    def test_post_at_input_limit(self):
        text = " ".join(["word"] * 60)[:INPUT_MAX_LENGTH]
        self.assertEqual(len(text), INPUT_MAX_LENGTH - 1)
        text = text + "s"
        response = self.post(text)
        self.assertEqual(response.status_code, 201)
        texts = self.stored_texts()
        self.assertEqual(len(texts), 2)
        self.assertEqual(" ".join(texts), text)
        for stored in texts:
            self.assertLessEqual(len(stored), MESSAGE_MAX_LENGTH)

    def test_post_at_input_limit_without_space(self):
        response = self.post("a" * INPUT_MAX_LENGTH)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.stored_texts(), ["a" * MESSAGE_MAX_LENGTH, "a" * (INPUT_MAX_LENGTH - MESSAGE_MAX_LENGTH)])

    def test_post_above_input_limit(self):
        response = self.post("a" * (INPUT_MAX_LENGTH + 1))
        self.assertEqual(response.status_code, 400)
        self.assertIn("text", response.data)
        self.assertEqual(self.stored_texts(), [])

    def test_post_split_notifications(self):
        User.objects.create_user(username="fake1", email="fake1@example.com", password="fake1")
        User.objects.create_user(username="fake2", email="fake2@example.com", password="fake2")
        Notification.objects.all().delete()
        text = "@fake1 " + "a" * (MESSAGE_MAX_LENGTH - 10) + " @fake2 @fake1"
        response = self.post(text)
        self.assertEqual(response.status_code, 201)
        texts = self.stored_texts()
        self.assertEqual(len(texts), 2)
        self.assertEqual(response.data["anchors"], ["fake1", "fake2"])
        # One notification per message mentioning the user
        self.assertEqual(Notification.objects.filter(recipient__username="fake1").count(), 2)
        self.assertEqual(Notification.objects.filter(recipient__username="fake2").count(), 1)

    def test_substitute_above_message_limit(self):
        self.post("Hello World!")
        response = self.client.post(reverse("minichat_post"), {"text": "s/World/" + "a" * MESSAGE_MAX_LENGTH})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stored_texts(), ["Hello World!"])

    def test_substitute_at_message_limit(self):
        self.post("Hello World!")
        new_text = "a" * (MESSAGE_MAX_LENGTH - len("Hello !"))
        response = self.client.post(reverse("minichat_post"), {"text": f"s/World/{new_text}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stored_texts(), [f"Hello {new_text}!"])

    def test_latest_minichat(self):
        Message.objects.all().delete()
        for _ in range(0, 57):
            Message(user=self.author, text=words(5, False)).save()
        Message(user=self.author, text="Last message").save()

        response = self.client.get(reverse("minichat_latest_view"), format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 20)

        first_message = response.data["results"][0]
        # Striclty check the fields to avoir extra disclosure (field id is not sent)
        self.assertEqual(set(first_message.keys()), {"user", "text", "date"})

        # Striclty check the fields to avoir extra disclosure (we should only send username
        # and profile, not password, email, ...)
        self.assertEqual(set(first_message["user"].keys()), {"username", "profile", "get_absolute_url"})

        # Striclty check the fields to avoir extra disclosure (we should only send avatar,
        # not last_visit, ...)
        self.assertEqual(set(first_message["user"]["profile"].keys()), {"avatar"})

        self.assertEqual(first_message["text"], "Last message")


# Cache local au processus : en CI, les tests tournent en parallèle (--parallel) et partageraient sinon le même Redis.
# Le cache.clear() d'un autre processus, ou un message créé ailleurs (le signal supprime la clé), invaliderait le hash
# entre setUp et l'assertion.
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "minichat-tests"}}
)
class MinichatCachingTests(APITestCase):
    def setUp(self):
        cache.clear()

        self.url = reverse("minichat_latest_view")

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
        An hash should be invalidated if a new message is posted on the minichat, or edited, or deleted.
        """
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")

        # After new message
        message = Message.objects.create(user=user, text="Hello world")
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        last_hash = response.data["hash"]

        # After modification
        message.text = "Hello universe"
        message.save()
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        self.assertNotEqual(last_hash, response.data["hash"])
        last_hash = response.data["hash"]

        # After deletion
        message.delete()
        response = self.client.get(self.url + "?hash=" + self.last_hash)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(self.last_hash, response.data["hash"])
        self.assertNotEqual(last_hash, response.data["hash"])
