from django.contrib.auth.models import User
from django.urls import reverse

from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait
from messaging.models import MessageBox, Thread


class ConversationActionsTests(LexpageSeleniumTestCase):
    def setUp(self):
        super().setUp()
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        other = User.objects.create_user(username="user2", email="user2@example.com", password="user2")
        self.box = Thread.objects.create_thread(user, "Hello", "Hello World!", [other])
        self.other_box = Thread.objects.create_thread(user, "Other", "Hello World!", [other])
        self.login()

    def button(self, mark):
        url = reverse(f"messaging_mark_{mark}", kwargs={"thread": self.box.thread.pk})
        return self.selenium.find_element(By.CSS_SELECTOR, f"button[formaction^='{url}']")

    def click(self, mark):
        button = self.button(mark)
        self.scroll_to(button)
        with self.wait_for_page_load():
            button.click()
        self.box.refresh_from_db()

    def delete(self):
        button = self.button("deleted")
        # The button may be in a closed menu
        self.selenium.execute_script("arguments[0].click();", button)
        confirm_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.ID, "confirm-action-yes"))
        )
        with self.wait_for_page_load():
            confirm_button.click()
        self.box.refresh_from_db()
        self.assertEqual(self.box.status, MessageBox.STATUS_DELETED)
        self.other_box.refresh_from_db()
        self.assertEqual(self.other_box.status, MessageBox.STATUS_NORMAL)

    def test_inbox(self):
        self.go(reverse("messaging_inbox"))
        self.click("starred")
        self.assertTrue(self.box.is_starred)
        self.delete()

    def test_conversation(self):
        self.go(reverse("messaging_show", kwargs={"thread": self.box.thread.pk}))
        self.click("archived")
        self.assertTrue(self.box.is_archived)
        self.delete()
