from board.models import Message, Thread
from django.contrib.auth.models import User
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


class SelectionQuoteTests(LexpageSeleniumTestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        author = User.objects.create_user(username="author", email="author@example.com", password="author")
        self.thread = Thread.objects.create(title="Hello World!")
        self.message = Message.objects.create(author=author, thread=self.thread, text="Lorem ipsum dolor sit amet")

        self.login()
        self.go(self.thread.get_absolute_url())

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

    def test_no_button_outside_messages(self):
        title = self.selenium.find_element(By.TAG_NAME, "h3")
        self.select(title, "Hello")
        self.sleep(0.5)
        self.assertFalse(self.button().is_displayed())
