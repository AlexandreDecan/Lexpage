from django.contrib.auth.models import User
from django.urls import reverse

from board.models import Flag, Message, Thread
from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait

SELECT_SCRIPT = """
var node = arguments[0].firstChild;
var start = node.textContent.indexOf(arguments[1]);
var range = document.createRange();
range.setStart(node, start);
range.setEnd(node, start + arguments[1].length);
var sel = window.getSelection();
sel.removeAllRanges();
sel.addRange(range);
"""

IN_VIEWPORT_SCRIPT = """
var rect = arguments[0].getBoundingClientRect();
return rect.top >= 0 && rect.bottom <= window.innerHeight;
"""


class SelectionQuoteTests(LexpageSeleniumTestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        author = User.objects.create_user(username="author", email="author@example.com", password="author")
        self.thread = Thread.objects.create(title="Hello World!")
        self.message = Message.objects.create(author=author, thread=self.thread, text="Lorem ipsum dolor sit amet")

        self.login()
        self.go(self.thread.get_absolute_url())
        # The script adds the button when it starts to listen to the selection: a text selected before that is ignored
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".board-selection-quote"))
        )

    def select(self, element, text):
        self.selenium.execute_script(SELECT_SCRIPT, element, text)

    def button(self):
        return self.selenium.find_element(By.CSS_SELECTOR, ".board-selection-quote")

    def test_quote_selection(self):
        text = self.selenium.find_element(By.CSS_SELECTOR, f"#board-message-{self.message.pk} .bbcode")
        self.select(text, "ipsum dolor")

        button = WebDriverWait(self.selenium, self.timeout).until(EC.visibility_of(self.button()))
        button.click()

        textarea = self.selenium.find_element(By.CSS_SELECTOR, ".markup-input-bbcode")
        WebDriverWait(self.selenium, self.timeout).until(
            lambda driver: "[quote=author]\nipsum dolor\n[/quote]" in textarea.get_property("value")
        )
        self.assertFalse(self.button().is_displayed())
        message = self.selenium.find_element(By.ID, f"msg-{self.message.pk}")
        self.assertIn("message-quoted", message.get_attribute("class"))

    def test_quote_selection_goes_to_message_field(self):
        # Make sure that the message field is initially out of the screen
        self.selenium.execute_script("document.querySelector('.message-text').style.minHeight = '3000px';")
        textarea = self.selenium.find_element(By.CSS_SELECTOR, ".markup-input-bbcode")
        self.assertFalse(self.selenium.execute_script(IN_VIEWPORT_SCRIPT, textarea))

        text = self.selenium.find_element(By.CSS_SELECTOR, f"#board-message-{self.message.pk} .bbcode")
        self.select(text, "ipsum dolor")
        WebDriverWait(self.selenium, self.timeout).until(EC.visibility_of(self.button())).click()

        WebDriverWait(self.selenium, self.timeout).until(
            lambda driver: driver.execute_script(IN_VIEWPORT_SCRIPT, textarea)
        )
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: textarea.get_property("value"))
        self.assertEqual(self.selenium.switch_to.active_element, textarea)
        # The user can write right after the quote
        self.assertEqual(textarea.get_property("selectionStart"), len(textarea.get_property("value")))

    def test_no_button_outside_messages(self):
        title = self.selenium.find_element(By.TAG_NAME, "h3")
        self.select(title, "Hello")
        self.sleep(0.5)
        self.assertFalse(self.button().is_displayed())


class MessageActionsTests(LexpageSeleniumTestCase):
    def setUp(self):
        super().setUp()
        admin = User.objects.create_superuser(username="admin", email="admin@example.com", password="admin")
        self.thread = Thread.objects.create(title="Hello World!")
        self.messages = [Message.objects.create(author=admin, thread=self.thread, text=text) for text in ("a", "b")]
        self.login("admin", "admin")

    def confirm_action(self, selector):
        button = self.selenium.find_element(By.CSS_SELECTOR, selector)
        self.scroll_to(button)
        button.click()
        confirm_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.ID, "confirm-action-yes"))
        )
        with self.wait_for_page_load():
            confirm_button.click()

    def test_delete_message(self):
        self.go(self.thread.get_absolute_url())
        self.confirm_action(f"#msg-{self.messages[1].pk} .message-actions .confirm-action")
        self.assertEqual(list(Message.objects.filter(thread=self.thread)), self.messages[:1])

    def test_delete_thread(self):
        self.go(reverse("board_archives"))
        self.confirm_action(".board-threadlist-actions .btn-danger")
        self.assertFalse(Thread.objects.filter(pk=self.thread.pk).exists())

    def test_mark_thread_unread(self):
        self.go(self.thread.get_absolute_url())
        self.assertTrue(Flag.objects.filter(thread=self.thread).exists())
        self.go(reverse("board_archives"))
        self.confirm_action(".board-threadlist-actions .btn-info")
        self.assertFalse(Flag.objects.filter(thread=self.thread).exists())
        self.assertTrue(Thread.objects.filter(pk=self.thread.pk).exists())

    def test_mark_message_unread(self):
        self.go(self.thread.get_absolute_url())
        self.assertEqual(Flag.objects.get(thread=self.thread).message, self.messages[1])
        button = self.selenium.find_element(By.CSS_SELECTOR, f"#msg-{self.messages[1].pk} .message-flag .btn")
        self.scroll_to(button)
        with self.wait_for_page_load():
            button.click()
        self.assertEqual(Flag.objects.get(thread=self.thread).message, self.messages[0])


class AnchorTests(LexpageSeleniumTestCase):
    def test_message_is_below_the_navbar(self):
        author = User.objects.create_user(username="author", email="author@example.com", password="author")
        thread = Thread.objects.create(title="Hello World!")
        message = Message.objects.create(author=author, thread=thread, text="Lorem ipsum " * 1000)

        self.go(reverse("board_thread_show_last", kwargs={"thread": thread.pk, "slug": thread.slug}) + "#last")
        WebDriverWait(self.selenium, self.timeout).until(lambda driver: driver.execute_script("return scrollY > 0;"))
        self.wait_for_scroll_end()
        # The navbar may be hidden by the scrolling: its height is compared, not its position
        self.assertGreaterEqual(
            self.selenium.execute_script(
                "return document.getElementById(arguments[0]).getBoundingClientRect().top"
                " - document.getElementById('navbar').offsetHeight;",
                f"msg-{message.pk}",
            ),
            0,
        )
