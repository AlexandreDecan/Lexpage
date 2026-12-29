import datetime
import time

from django.contrib.auth.models import User
from django.contrib.humanize.templatetags.humanize import naturalday
from django.urls import reverse
from selenium.webdriver.common.keys import Keys

from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait, exceptions
from minichat.models import INPUT_MAX_LENGTH, MESSAGE_MAX_LENGTH, Message, split_text
from minichat.templatetags.minichat import highlight_anchor


class NaturalDayFilterTests(LexpageSeleniumTestCase):
    def test_invalid_date(self):
        """
        An invalid date should provoke an "Invalid date" message.
        :return:
        """
        self.go()
        filter_invalid_date = self.selenium.execute_script('return env.getFilter("naturalDay")("foo");')
        self.assertEqual(filter_invalid_date, "Invalid date")

    def test_feature_parity(self):
        """
        Ensure that Nunjuck's naturalDay filter has a feature parity with Django's one.
        """
        urls = [
            "",
            # See https://github.com/AlexandreDecan/Lexpage/issues/155
            reverse("search"),
        ]

        for url in urls:
            with self.subTest(url=url):
                self.go(url)
                # One year and 30 days
                for i in range(0, 365 + 30):
                    d = datetime.date.today() - datetime.timedelta(days=i)
                    filter_date = self.selenium.execute_script(
                        f'return env.getFilter("naturalDay")("{d.isoformat()}");'
                    )
                    self.assertEqual(filter_date, naturalday(d, "l j b."))


class TemplateEscapingTests(LexpageSeleniumTestCase):
    def test_values_are_escaped(self):
        """
        Only the text of a message, already escaped by the server, can contain HTML.
        """
        self.go()
        value = '"<b>&'
        user = {"username": value, "get_absolute_url": value, "profile": {"avatar": value}}
        message = {"text": "<em>texte</em>", "date": "2026-12-28T12:00:00"}
        context = {
            "dates": [{"date": message["date"], "groups": [{"user": user, "messages": [message]}]}],
            "current_username": "",
        }
        link, avatar, title, bold, text = self.selenium.execute_script(
            """
            const html = nunjucks.render("minichat/latests.html", arguments[0]);
            const page = new DOMParser().parseFromString(html, "text/html");
            const image = page.querySelector("img");
            return [
                page.querySelector("a").getAttribute("href"),
                image.getAttribute("src"),
                image.getAttribute("title"),
                page.querySelectorAll("b").length,
                page.querySelector(".minichat-text-content").innerHTML,
            ];
            """,
            context,
        )
        self.assertEqual([link, avatar, title], [value] * 3)
        self.assertEqual(bold, 0)
        self.assertEqual(text, "<em>texte</em>")


class MinichatSeleniumTests(LexpageSeleniumTestCase):
    def force_minichat_refresh(self):
        self.wait_for_minichat()
        self.selenium.execute_script("app_minichat.reset();")
        self.selenium.execute_script("app_minichat.refresh();")
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".minichat-group"))
        )

    def wait_for_minichat(self):
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".minichat-content"))
        )


class RemainingChars(MinichatSeleniumTests):
    fixtures = ["devel"]

    def setUp(self):
        super().setUp()
        self.login()
        self.wait_for_minichat()

        self.input_element = self.selenium.find_element(
            By.CSS_SELECTOR, self.selenium.execute_script("return app_minichat._input_text_selector;")
        )

        self.remaining_element = self.selenium.find_element(
            By.CSS_SELECTOR, self.selenium.execute_script("return app_minichat._remaining_chars_selector;")
        )

        self.button_element = self.selenium.find_element(
            By.CSS_SELECTOR, self.selenium.execute_script("return app_minichat._button_selector;")
        )

        self.initial = self.get_remaining_chars()

    def get_remaining_chars(self):
        return int(self.remaining_element.text.split()[0])

    def test_starts_with_300(self):
        self.assertEqual(self.initial, 300)

    def test_decreases_when_typing(self):
        for i, char in enumerate("Hello! How are you? Did you known that the minichat is currently working?"):
            self.input_element.send_keys(char)
            self.assertEqual(self.get_remaining_chars(), self.initial - i - 1)

    def test_increases_when_backspacing(self):
        text = "Hello World!"
        self.input_element.send_keys(text)
        self.assertEqual(self.get_remaining_chars(), self.initial - len(text))

        for i in range(len(text)):
            self.input_element.send_keys(Keys.BACK_SPACE)
            self.assertEqual(self.get_remaining_chars(), self.initial - len(text) + i + 1)

    def test_cannot_go_below_0(self):
        while self.get_remaining_chars() > 0:
            self.input_element.send_keys("Hello World!")

        self.assertEqual(self.get_remaining_chars(), 0)
        self.input_element.send_keys("Hello World!")

        self.assertEqual(self.get_remaining_chars(), 0)
        self.input_element.send_keys(Keys.CONTROL + "a")
        self.input_element.send_keys(Keys.DELETE)

        self.assertEqual(self.get_remaining_chars(), self.initial)

    def test_reset_after_post(self):
        self.input_element.send_keys("Hello world! This is a test!")

        # Reset to dismiss existing .minichat-text-content
        self.selenium.execute_script("app_minichat.reset();")

        self.button_element.click()
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".minichat-text-content"))
        )
        message = self.selenium.find_element(By.CSS_SELECTOR, ".minichat-text-content")
        self.assertIn("Hello world! This is a test!", message.text)

    def test_post_empty_message(self):
        """
        Empty message should display a proper error message.
        See https://github.com/AlexandreDecan/Lexpage/issues/176
        """
        self.scroll_to(self.button_element)
        self.button_element.click()

        message = self.selenium.find_element(By.CSS_SELECTOR, "#minichat_form .minichat-error:not(:empty)")
        self.assertNotIn('{"text":["Ce champ ne peut être vide."]}', message.text)
        self.assertIn("Ce champ ne peut être vide.", message.text)


class SubmitTests(MinichatSeleniumTests):
    fixtures = ["devel"]

    IDLE = "f1d8"  # paper-plane
    LOADING = "f110"  # spinner
    ERROR = "f071"  # triangle-exclamation

    def setUp(self):
        super().setUp()
        self.login()
        self.wait_for_minichat()
        Message.objects.all().delete()
        self.input_element = self.selenium.find_element(By.CSS_SELECTOR, "#minichat_form textarea")

    def icon(self):
        """Return the character that is really displayed, which depends on the order of the rules of Font Awesome."""
        return self.selenium.execute_script(
            """
            var icon = document.querySelector("#minichat_form button[type=submit] span");
            return getComputedStyle(icon, "::before").content.codePointAt(1).toString(16);
            """
        )

    def error(self):
        return self.selenium.find_element(By.CSS_SELECTOR, "#minichat_form .minichat-error").text

    def wait_until(self, condition):
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: condition())

    def assertFails(self, text, error):
        """Send given text, and check that the error is displayed and that the minichat is still refreshed."""
        self.input_element.send_keys(text, Keys.ENTER)
        self.wait_until(lambda: self.selenium.execute_script("return jQuery.active === 0;"))
        self.assertIsNotNone(self.selenium.execute_script("return app_minichat.timeout_id;"), "No more refresh")
        self.assertEqual(self.icon(), self.ERROR)
        self.assertIn(error, self.error())
        self.assertEqual(self.input_element.get_attribute("value"), text)

    def test_late_substitution(self):
        # The API returns a list of errors
        date = datetime.datetime.now() - datetime.timedelta(minutes=6)
        message = Message.objects.create(user=User.objects.get(username="user1"), text="Hello")
        Message.objects.filter(pk=message.pk).update(date=date)  # the date is always set at creation
        self.assertFails("s/Hello/Bye", "dans les 5 minutes")

    def test_expired_session(self):
        self.selenium.delete_cookie("sessionid")
        self.assertFails("Hello", "Vous êtes déconnecté.")

    def test_lost_connection(self):
        # Nothing listens on this port
        self.selenium.execute_script("$('#minichat_form').attr('action', 'http://127.0.0.1:1/');")
        self.assertFails("Hello", "Vérifiez votre connexion")

    def test_error_is_cleared_when_typing(self):
        self.assertFails(" ", "Ce champ ne peut être vide.")
        self.input_element.send_keys("Hello")
        self.assertEqual(self.icon(), self.IDLE)
        self.assertEqual(self.error(), "")

    def test_error_is_kept_when_leaving_the_field(self):
        self.assertFails(" ", "Ce champ ne peut être vide.")
        self.input_element.send_keys(Keys.TAB)
        self.assertEqual(self.icon(), self.ERROR)

    def test_success_after_error(self):
        self.assertFails(" ", "Ce champ ne peut être vide.")
        # Without any "input" event, that would clear the error
        self.selenium.execute_script("arguments[0].value = 'Hello';", self.input_element)
        self.input_element.send_keys(Keys.ENTER)
        self.wait_until(lambda: self.input_element.get_attribute("value") == "")
        self.assertEqual(self.icon(), self.IDLE)
        self.assertEqual(self.error(), "")

    def test_sent_only_once(self):
        self.input_element.send_keys("Hello")
        self.assertEqual(self.icon(), self.IDLE)
        # In a single script, so that the first request cannot end before the second click
        loading = self.selenium.execute_script(
            """
            var button = document.querySelector("#minichat_form button[type=submit]");
            button.click();
            button.click();
            return getComputedStyle(button.querySelector("span"), "::before").content.codePointAt(1).toString(16);
            """
        )
        self.wait_until(lambda: self.selenium.execute_script("return jQuery.active === 0;"))
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(loading, self.LOADING)
        self.assertEqual(self.icon(), self.IDLE)

        # The next message can be sent
        self.input_element.send_keys("World", Keys.ENTER)
        self.wait_until(lambda: Message.objects.count() == 2)


class SplitInputTests(MinichatSeleniumTests):
    fixtures = ["devel"]

    def setUp(self):
        super().setUp()
        self.login()
        self.wait_for_minichat()
        self.input_element = self.selenium.find_element(
            By.CSS_SELECTOR, self.selenium.execute_script("return app_minichat._input_text_selector;")
        )

    def set_text(self, text):
        self.selenium.execute_script(
            "arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input'));",
            self.input_element,
            text,
        )

    def marks(self):
        return self.selenium.find_elements(By.CSS_SELECTOR, "#minichat_form .minichat-split")

    def js_split(self, text):
        """Split given text using the positions computed by minichat.js."""
        positions = self.selenium.execute_script(
            "return app_minichat.split_positions(arguments[0], arguments[1]);", text, MESSAGE_MAX_LENGTH
        )
        bounds = [0, *positions, len(text)]
        parts = [text[start:end].strip() for start, end in zip(bounds, bounds[1:], strict=False)]
        return [part for part in parts if part]

    def test_is_textarea(self):
        self.assertEqual(self.input_element.tag_name, "textarea")
        self.assertEqual(self.input_element.get_attribute("maxlength"), str(INPUT_MAX_LENGTH))
        self.assertEqual(self.input_element.get_attribute("data-split-length"), str(MESSAGE_MAX_LENGTH))

    def test_same_split_as_server(self):
        texts = [
            "",
            "   ",
            "Hello World!",
            "a" * MESSAGE_MAX_LENGTH,
            "a" * (MESSAGE_MAX_LENGTH + 1),
            "a" * INPUT_MAX_LENGTH,
            "a" * MESSAGE_MAX_LENGTH + " b",
            "a" * (MESSAGE_MAX_LENGTH - 1) + " b",
            "a" * (MESSAGE_MAX_LENGTH + 1) + " b",
            "a" * (MESSAGE_MAX_LENGTH - 5) + " " * 10 + "b" * 10,
            "a " + "b" * (INPUT_MAX_LENGTH - 2),
            "  " + "word " * 60,
            "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 5,
            "é" * MESSAGE_MAX_LENGTH + " " + "x" * 10,
        ]
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(self.js_split(text), split_text(text.strip()))

    def test_no_mark_up_to_limit(self):
        self.set_text("a" * MESSAGE_MAX_LENGTH)
        self.assertEqual(len(self.marks()), 0)

    def test_marks(self):
        self.set_text("a" * (MESSAGE_MAX_LENGTH + 1))
        self.assertEqual(len(self.marks()), 1)

        self.set_text("a " + "b" * (INPUT_MAX_LENGTH - 2))
        self.assertEqual(len(self.marks()), 2)

        self.set_text("Hello")
        self.assertEqual(len(self.marks()), 0)

    def test_mark_tooltip(self):
        self.set_text("word " * 60)
        mark = self.marks()[0]
        self.assertEqual(mark.get_attribute("data-bs-original-title"), "Votre message sera scindé ici.")

    def test_mark_position(self):
        # The mark is located right after the last word of the first part
        self.set_text("word " * 60)
        text = self.selenium.execute_script("return arguments[0].previousSibling.textContent;", self.marks()[0])
        self.assertEqual(text, split_text("word " * 60)[0])

    def test_grows_and_shrinks(self):
        initial = self.input_element.size["height"]
        self.set_text("word " * 60)
        self.assertGreater(self.input_element.size["height"], initial)
        self.set_text("")
        self.assertEqual(self.input_element.size["height"], initial)

    def test_backdrop_matches_textarea(self):
        self.set_text("word " * 60)
        backdrop = self.selenium.find_element(By.CSS_SELECTOR, "#minichat_form .minichat-input-backdrop")
        self.assertEqual(backdrop.size, self.input_element.size)

    def test_no_newline(self):
        self.set_text("Hello\nWorld")
        self.assertEqual(self.input_element.get_attribute("value"), "Hello World")

    def test_enter_submits(self):
        Message.objects.all().delete()
        self.input_element.send_keys("Hello world!")
        self.input_element.send_keys(Keys.ENTER)
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: Message.objects.exists())
        self.assertEqual(list(Message.objects.values_list("text", flat=True)), ["Hello world!"])
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: self.input_element.get_attribute("value") == "")

    def test_post_split_message(self):
        Message.objects.all().delete()
        text = "word " * 59 + "end"
        self.set_text(text)
        self.input_element.send_keys(Keys.ENTER)
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: Message.objects.count() == 2)
        self.assertEqual(list(Message.objects.order_by("pk").values_list("text", flat=True)), split_text(text))


class MessageVisibilityTests(MinichatSeleniumTests):
    fixtures = ["devel"]

    def setUp(self):
        super().setUp()
        self.author = User.objects.all()[0]
        Message.objects.all().delete()
        self.go()

    def post_message(self, text_message="Hello World", timeout=0):
        """
        Ensure that given message is visible after given delay.
        """
        # Ensure message was not already visible
        text_element = f'//*[@class="minichat-text-content" and contains(.,"{text_message}")]'
        with self.assertRaises(exceptions.NoSuchElementException):
            self.selenium.find_element(By.XPATH, text_element)

        # Create new message
        Message.objects.create(user=self.author, text=text_message)

        # If bool(timeout) is False, then force refresh
        if not bool(timeout):
            self.force_minichat_refresh()
        else:
            WebDriverWait(self.selenium, timeout).until(lambda driver: driver.find_element(By.XPATH, text_element))

    def test_post_message(self):
        """
        A message should be visible if posted and minichat is refreshed.
        """
        self.wait_for_minichat()
        self.post_message("Message 1")

    def test_post_message_delay(self):
        """
        A message should be visible after maximum x seconds when posted.
        :return:
        """
        self.login()
        self.wait_for_minichat()

        timeout = self.selenium.execute_script("return app_minichat.timer_delay;")
        self.post_message("Message 2", timeout=timeout + self.timeout)

    def test_post_message_delay_logged_out(self):
        """
        Message delay is longer for logged out users.
        """
        self.login()
        timeout = self.selenium.execute_script("return app_minichat.timer_delay;")
        self.logout()
        self.wait_for_minichat()

        with self.assertRaises(exceptions.TimeoutException):
            self.post_message("Message 3", timeout=timeout + self.timeout)


class MessagesGroupingTests(MinichatSeleniumTests):
    def setUp(self):
        super().setUp()

        # Running the tests just before midnight could cause failures
        if time.strftime("%H%M") in ["2358", "2359"]:  # pragma: no cover
            self.sleep(125)

        self.users = [
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
            for username in ("user1", "user2", "user3")
        ]

        self.go()
        self.wait_for_minichat()

    def check_groups(self, groups):
        """
        Check that messages are split correctly into groups.
        *groups* is a list of list of message text. Messages should be given in chronological order!
        """
        self.force_minichat_refresh()

        displayed_groups = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-group")

        self.assertEqual(len(groups), len(displayed_groups))
        for i, group in enumerate(groups[::-1]):
            displayed_messages = displayed_groups[i].find_elements(By.CSS_SELECTOR, ".minichat-text-content")
            self.assertEqual(len(group), len(displayed_messages))
            for j, message in enumerate(group):
                self.assertEqual(message, displayed_messages[j].text)

    def test_alternating_messages(self):
        """
        Alternating authors should not be grouped.
        """
        Message.objects.all().delete()
        Message.objects.create(user=self.users[0], text="m1")
        Message.objects.create(user=self.users[1], text="m2")
        Message.objects.create(user=self.users[0], text="m3")
        Message.objects.create(user=self.users[1], text="m4")
        Message.objects.create(user=self.users[0], text="m5")

        self.check_groups([["m1"], ["m2"], ["m3"], ["m4"], ["m5"]])

    def test_group_messages_by_author(self):
        """
        Messages having the same author should be grouped if they are posted consecutively in a short period of time.
        """
        Message.objects.all().delete()
        Message.objects.create(user=self.users[0], text="m1")
        Message.objects.create(user=self.users[0], text="m2")
        Message.objects.create(user=self.users[0], text="m3")

        Message.objects.create(user=self.users[1], text="m4")
        Message.objects.create(user=self.users[1], text="m5")
        Message.objects.create(user=self.users[1], text="m6")

        self.check_groups([["m1", "m2", "m3"], ["m4", "m5", "m6"]])

    def test_split_group_after_delay(self):
        """
        Messages from a similar author should be split if they are posted after a while.
        """
        Message.objects.all().delete()
        messages = [
            Message(user=self.users[0], text="m1"),
            Message(user=self.users[0], text="m2"),
            Message(user=self.users[0], text="m3"),
            Message(user=self.users[0], text="m4"),
            Message(user=self.users[0], text="m5"),
        ]

        for i, message in enumerate(messages):
            message.save()
            # Delay m3 and m5
            if i >= 2:
                message.date += datetime.timedelta(minutes=8)
            if i >= 4:
                message.date += datetime.timedelta(minutes=8)
            message.save()

        self.check_groups([["m1", "m2"], ["m3", "m4"], ["m5"]])


class MessagesHighlightingTests(MinichatSeleniumTests):
    test_cases = [
        ("coucou @user1", 1),
        ("@user1", 1),
        ("@User1", 1),
        ("@user12", 0),
        ("x @user1 x", 1),
        ("@user1 coucou", 1),
        ("@user1 @user1", 2),
        ("@user1 @user2", 1),
        ("@ @user1", 1),
        ("@@user1", 1),
        ("@@user2", 0),
        ("@", 0),
        ("no no no no", 0),
        ("cool@user1.com", 0),
        ("salut @user1.", 1),
        ("https://masto.social/@user1", 0),
        ("cucou@user12.com", 0),
        ("coucou @user12", 0),
        ("coucou @user12 salut", 0),
        ("@user2", 0),
    ]

    def setUp(self):
        super().setUp()

        self.users = [
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
            for username in ("user1", "user2", "user3")
        ]

        # Wait for app_minichat to be loaded
        self.go()
        self.wait_for_minichat()

    def post_message(self, message):
        Message.objects.all().delete()
        Message.objects.create(user=self.users[0], text=message)
        self.force_minichat_refresh()

    def test_no_highlight_for_visitors(self):
        """
        Visitors should never see a bold anchor.
        """
        for message, _ in MessagesHighlightingTests.test_cases:
            self.post_message(message)
            highlights = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-text-content .highlight")
            self.assertEqual(len(highlights), 0, f"Failed with {message}")

    def test_no_highlight_for_user3(self):
        """
        User3 should never see a bold anchor, as it is not the target of registered anchors.
        """
        self.login("user3", "user3")
        for message, _ in MessagesHighlightingTests.test_cases:
            self.post_message(message)
            highlights = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-text-content .highlight")
            self.assertEqual(len(highlights), 0, f"Failed with {message}")

    def test_highlight_for_user1(self):
        """
        User1 should see bold anchors, as it is the target of some of them (see *test_cases*).
        """
        self.login("user1", "user1")
        for message, nb in MessagesHighlightingTests.test_cases:
            self.post_message(message)

            highlights = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-text-content .highlight")
            self.assertEqual(len(highlights), nb, f"Failed with {message}")

    def test_feature_parity(self):
        for message, _ in MessagesHighlightingTests.test_cases:
            js_result = self.selenium.execute_script(
                'return env.getFilter("highlightAnchor")("{}", "{}");'.format(message, "user1")
            )
            django_result = highlight_anchor(message, "user1")
            # Feature parity
            self.assertEqual(js_result, django_result)


class ReadingStatusTests(MinichatSeleniumTests):
    def setUp(self):
        super().setUp()

        self.users = [
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
            for username in ("user1", "user2", "user3")
        ]

        Message.objects.all().delete()
        self.go()

    def check_read_and_unread_messages(self, m_read, m_unread):
        """
        Check that messages are either read or unread according to given lists of expected read/unread
        message contents.
        """
        self.force_minichat_refresh()

        expected_read = set(m_read)
        expected_unread = set(m_unread)

        all_messages = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-text")
        unread_messages = self.selenium.find_elements(By.CSS_SELECTOR, ".minichat-text.new")

        read = set()
        unread = set()
        for message in unread_messages:
            text = message.find_element(By.CSS_SELECTOR, ".minichat-text-content").text
            unread.add(text)
        for message in all_messages:
            text = message.find_element(By.CSS_SELECTOR, ".minichat-text-content").text
            if text not in unread:
                read.add(text)

        self.assertSetEqual(expected_read, read)
        self.assertSetEqual(expected_unread, unread)

    def test_messages_are_read(self):
        Message.objects.create(user=self.users[0], text="m1")
        Message.objects.create(user=self.users[1], text="m2")
        Message.objects.create(user=self.users[1], text="m3")
        Message.objects.create(user=self.users[2], text="m4")
        Message.objects.create(user=self.users[2], text="m5")

        self.login()  # Login after to have last_visit = now()

        self.check_read_and_unread_messages(["m1", "m2", "m3", "m4", "m5"], [])

    def test_new_messages_are_unread(self):
        self.login()  # Login before to have last_visit < message.date

        Message.objects.create(user=self.users[1], text="m1")
        Message.objects.create(user=self.users[1], text="m2")
        Message.objects.create(user=self.users[1], text="m3")

        self.check_read_and_unread_messages([], ["m1", "m2", "m3"])

    def test_messages_by_self_are_read(self):
        self.login()  # Login before to have last_visit < message.date

        Message.objects.create(user=self.users[1], text="m1")
        Message.objects.create(user=self.users[0], text="m2")
        Message.objects.create(user=self.users[0], text="m3")
        Message.objects.create(user=self.users[1], text="m4")

        self.check_read_and_unread_messages(["m2", "m3"], ["m1", "m4"])

    def test_mixed_read_and_unread(self):
        Message.objects.create(user=self.users[1], text="m1")
        Message.objects.create(user=self.users[1], text="m2")
        Message.objects.create(user=self.users[2], text="m3")

        self.login()  # Login between the two groups

        Message.objects.create(user=self.users[1], text="m4")
        Message.objects.create(user=self.users[1], text="m5")
        Message.objects.create(user=self.users[2], text="m6")

        self.check_read_and_unread_messages(["m1", "m2", "m3"], ["m4", "m5", "m6"])

    def test_read_unread_for_visitors(self):
        Message.objects.create(user=self.users[0], text="m1")
        Message.objects.create(user=self.users[1], text="m2")

        self.go()

        Message.objects.create(user=self.users[1], text="m3")
        Message.objects.create(user=self.users[2], text="m4")

        self.check_read_and_unread_messages(["m1", "m2"], ["m3", "m4"])


class RefreshErrorTests(MinichatSeleniumTests):
    def test_recover_after_an_error(self):
        """
        The minichat should be refreshed again, without any action, once the server is back.
        """
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        Message.objects.create(user=user, text="Premier")
        self.login()
        self.wait_for_minichat()

        wait = WebDriverWait(self.selenium, self.timeout)
        self.selenium.execute_script(
            "window.valid_url = app_minichat.content_url;"
            "window.errors = 0;"
            "$(document).on('ajaxError', function (e, xhr, settings) {"
            "    if (settings.url.startsWith('/missing/')) window.errors++;"
            "});"
            "app_minichat.timer_delay = 0.2;"
            "app_minichat.content_url = '/missing/';"
            "app_minichat.refresh();"
        )
        wait.until(lambda driver: driver.execute_script("return window.errors >= 2;"))

        Message.objects.create(user=user, text="Second")
        self.selenium.execute_script("app_minichat.content_url = window.valid_url;")
        wait.until(EC.text_to_be_present_in_element((By.ID, "minichat_content"), "Second"))
