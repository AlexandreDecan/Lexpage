from django.contrib.auth.models import User
from selenium.webdriver.common.action_chains import ActionChains

from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait, exceptions
from notifications.models import Notification


class NotificationsSeleniumTests(LexpageSeleniumTestCase):
    def force_notifications_refresh(self):
        self.selenium.execute_script("app_notifications.reset();")
        self.selenium.execute_script("app_notifications.refresh();")
        self.wait_for_notifications()

        self.open_notifications_dropdown()

    def wait_for_notifications(self):
        """
        Wait for the end of the pending requests: each of them (dismiss, refresh) draws the list again when it is done,
        which would replace the elements the test is about to use.
        """
        WebDriverWait(self.selenium, self.timeout).until(
            lambda driver: driver.execute_script("return jQuery.active === 0;")
        )

    def open_notifications_dropdown(self):
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notification_list .notification"))
        )
        dropdown = self.selenium.find_element(By.CSS_SELECTOR, "#notifications_container .dropdown-toggle")
        other_element = self.selenium.find_element(By.CSS_SELECTOR, "h2")
        ActionChains(self.selenium).move_to_element(other_element).move_to_element(dropdown).perform()


class NotificationsDisplayTests(NotificationsSeleniumTests):
    def setUp(self):
        super().setUp()

        self.users = [
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
            for username in ("user1", "user2", "user3")
        ]

        Notification.objects.all().delete()

        # Create a notification for user2 and user3, this should have NO effect for user1
        Notification.objects.get_or_create(
            recipient=self.users[1], app="test", key="1", title="hello", description="hellodesc"
        )
        Notification.objects.get_or_create(
            recipient=self.users[2], app="test", key="1", title="world", description="worlddesc"
        )

    def test_no_notification(self):
        self.login()
        with self.assertRaises(exceptions.TimeoutException):
            self.force_notifications_refresh()

    def test_notification_displayed(self):
        """
        An existing notification should be displayed.
        """
        # Create a notification that should be displayed
        Notification.objects.get_or_create(
            recipient=self.users[0], app="test", key="1", title="salut", description="coucou"
        )

        self.login()
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notification_list .notification"))
        )
        self.open_notifications_dropdown()

        notifications = self.selenium.find_elements(By.CSS_SELECTOR, ".notification_title")
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[-1].text, "salut")

        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[-1].text, "salut")

    def test_new_notification(self):
        """
        If a notification is already displayed, trigger a new one and it should be displayed too.
        """
        self.test_notification_displayed()  # Create a notification

        # Add a new one and refresh
        Notification.objects.get_or_create(
            recipient=self.users[0], app="test", key="2", title="salut1", description="coucou1"
        )
        self.force_notifications_refresh()

        notifications = self.selenium.find_elements(By.CSS_SELECTOR, ".notification_title")
        self.assertEqual(len(notifications), 2)
        self.assertEqual(notifications[-1].text, "salut1")

    def test_notifications_timeout(self):
        """
        Notifications list should be refreshed after a given amount of time
        """
        # Create a notification such that the list appears on page load
        notif, _ = Notification.objects.get_or_create(
            recipient=self.users[0], app="test", key="1", title="salut1", description="coucou1"
        )

        self.login()
        # Force refresh such that the notification list appears
        self.force_notifications_refresh()

        # Remove the notification and wait for refresh
        notif.delete()
        timeout = self.selenium.execute_script("return app_notifications.timer_delay;")
        WebDriverWait(self.selenium, timeout + self.timeout).until(
            EC.text_to_be_present_in_element((By.CSS_SELECTOR, ".notification_list"), "salut1")
        )


class NotificationsDismissTests(NotificationsSeleniumTests):
    def setUp(self):
        super().setUp()
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")

        # Create several notifications
        Notification.objects.all().delete()
        Notification.objects.get_or_create(recipient=user, app="test", key="1", title="salut1", description="coucou1")
        Notification.objects.get_or_create(recipient=user, app="test", key="2", title="salut2", description="coucou2")
        Notification.objects.get_or_create(recipient=user, app="test", key="3", title="salut3", description="coucou3")

        self.login()
        self.force_notifications_refresh()

    def test_dismiss_one_notification(self):
        """
        Notifications list shouldn't list dismissed notifications.
        """
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".notification_list .notification")), 3)
        self.open_notifications_dropdown()

        # Dismiss one of them
        self.selenium.find_element(By.CSS_SELECTOR, ".notification_list .notification .close").click()
        self.force_notifications_refresh()

        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".notification_list .notification")), 2)

    def test_dismiss_all_notifications(self):
        """
        Notifications list should disappear if we dismiss all notifications.
        """
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".notification_list .notification")), 3)
        self.open_notifications_dropdown()

        # Dismiss all of them
        element = self.selenium.find_element(By.CSS_SELECTOR, ".notification_list .close")
        element.click()
        WebDriverWait(self.selenium, self.timeout).until(EC.staleness_of(element))

        self.open_notifications_dropdown()
        element = self.selenium.find_element(By.CSS_SELECTOR, ".notification_list .close")
        element.click()
        WebDriverWait(self.selenium, self.timeout).until(EC.staleness_of(element))

        self.open_notifications_dropdown()
        self.selenium.find_element(By.CSS_SELECTOR, ".notification_list .close").click()
        WebDriverWait(self.selenium, self.timeout).until_not(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notification_list .notification"))
        )


class NotificationsErrorTests(NotificationsSeleniumTests):
    def test_recover_after_an_error(self):
        """
        The list should be refreshed again, without any action, once the server is back.
        """
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        Notification.objects.get_or_create(recipient=user, app="test", key="1", title="salut", description="coucou")
        self.login()

        wait = WebDriverWait(self.selenium, self.timeout)
        notification = (By.CSS_SELECTOR, ".notification_list .notification")
        wait.until(EC.presence_of_element_located(notification))

        self.selenium.execute_script(
            "window.valid_url = app_notifications.content_url;"
            "app_notifications.timer_delay = 0.2;"
            "app_notifications.content_url = '/missing/';"
            "app_notifications.refresh();"
        )
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#notifications_container .fa-bell-slash")))

        # Nothing changed on the server in the meantime
        self.selenium.execute_script("app_notifications.content_url = window.valid_url;")
        wait.until(EC.presence_of_element_located(notification))
