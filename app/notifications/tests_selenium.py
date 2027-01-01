from django.contrib.auth.models import User
from django.urls import reverse
from django.utils.timezone import now
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait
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
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notifications .list .notification"))
        )
        dropdown = self.selenium.find_element(By.CSS_SELECTOR, ".notifications .dropdown-toggle")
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
        # The bell is drawn once the notifications are loaded
        WebDriverWait(self.selenium, self.timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "#notifications_toggle .badge"))
        )
        self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, ".notifications .list .notification"), [])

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
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notifications .list .notification"))
        )
        self.open_notifications_dropdown()

        notifications = self.selenium.find_elements(By.CSS_SELECTOR, ".notification .title")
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

        notifications = self.selenium.find_elements(By.CSS_SELECTOR, ".notification .title")
        self.assertEqual([notification.text for notification in notifications], ["salut1", "salut"])

    def test_notifications_timeout(self):
        """
        Notifications list should be refreshed after a given amount of time
        """
        # Create a notification such that the list appears on page load
        notif, _ = Notification.objects.get_or_create(
            recipient=self.users[0], app="test", key="1", title="salut1", description="coucou1"
        )

        self.login()
        self.selenium.execute_script("app_notifications.timer_delay = 0.2;")
        # Force refresh such that the notification list appears
        self.force_notifications_refresh()

        # Remove the notification and wait for refresh
        notif.delete()
        WebDriverWait(self.selenium, self.timeout).until_not(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".notifications .list .notification"))
        )


class NotificationsActionsTests(NotificationsSeleniumTests):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")

        # Create several notifications
        Notification.objects.all().delete()
        for i in ("1", "2", "3"):
            Notification.objects.create(
                recipient=self.user, app="test", key=i, title=f"salut{i}", action=reverse("board_latests")
            )

        self.login()
        self.force_notifications_refresh()

    def count(self, selector=".notification"):
        return len(self.selenium.find_elements(By.CSS_SELECTOR, f".notifications .list {selector}"))

    def titles(self):
        return [element.text for element in self.selenium.find_elements(By.CSS_SELECTOR, ".notification .title")]

    def click(self, selector):
        self.selenium.find_element(By.CSS_SELECTOR, f".notifications .list {selector}").click()
        self.wait_for_notifications()

    def is_open(self):
        return self.selenium.find_element(By.CSS_SELECTOR, ".notifications .list").is_displayed()

    def bell(self):
        return self.selenium.find_element(By.CSS_SELECTOR, "#notifications_toggle .badge")

    def button(self, key, action):
        return f"#notification_{Notification.objects.get(key=key).pk}_{action}"

    def refresh_with(self, **kwargs):
        Notification.objects.update(**kwargs)
        self.force_notifications_refresh()

    def test_dismiss_notifications(self):
        """
        The list stays open while it contains notifications, even when the last one is deleted, and then disappears.
        """
        self.assertEqual(self.count(".dismiss"), 0)  # not read yet
        self.refresh_with(read_at=now())
        heading = self.selenium.find_element(By.CSS_SELECTOR, "h2")
        for remaining in (2, 1):
            button = self.selenium.find_element(By.CSS_SELECTOR, ".notification:last-child .dismiss")
            ActionChains(self.selenium).move_to_element(button).click().click().perform()
            self.wait_for_notifications()
            self.assertEqual(self.count(), remaining)
            # The pointer is now below the remaining notifications, but still in the list
            ActionChains(self.selenium).move_by_offset(1, 1).perform()
            self.assertTrue(self.is_open())
            # It closes the list when it leaves it
            ActionChains(self.selenium).move_to_element(heading).perform()
            self.assertFalse(self.is_open())
            self.open_notifications_dropdown()

        self.click(".dismiss")
        self.click(".dismiss")
        self.assertEqual(self.count(), 0)
        self.assertFalse(self.selenium.find_element(By.ID, "notifications_toggle").is_displayed())
        self.assertFalse(Notification.objects.exists())

    def test_confirm_dismiss(self):
        self.refresh_with(read_at=now())
        self.click(self.button("2", "dismiss"))
        self.assertEqual((self.count(), self.count(".confirm")), (3, 1))
        self.assertIn("Appuyer à nouveau pour supprimer", self.selenium.find_element(By.CSS_SELECTOR, ".confirm").text)

        # A click elsewhere cancels it, or asks to confirm another deletion
        self.click("footer")
        self.assertEqual(self.count(".confirm"), 0)
        self.click(self.button("2", "dismiss"))
        self.click(self.button("1", "dismiss"))
        self.assertEqual(self.count(".confirm"), 1)
        self.click(self.button("1", "dismiss"))
        self.assertEqual(self.titles(), ["salut3", "salut2"])
        self.assertEqual(Notification.objects.count(), 2)

    def test_mark_read_and_unread(self):
        """
        A notification keeps its place in the list, and its state is shown by the bell.
        """
        titles = ["salut3", "salut2", "salut1"]
        self.assertEqual(self.titles(), titles)
        self.assertEqual(self.bell().text, "3")
        for index, key in enumerate("321"):
            self.click(self.button(key, "mark"))
            self.assertEqual(self.count(".notification:not(.unread)"), index + 1)
        self.assertEqual(self.titles(), titles)

        # Faded bell without a number, but the list can still be opened
        self.assertEqual(self.bell().text.strip(), "")
        self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, ".notifications.unread"), [])
        self.assertFalse(self.selenium.title.startswith("("))
        self.assertTrue(self.is_open())

        self.click(self.button("2", "mark"))
        self.assertEqual((self.count(".unread"), self.count(".notification:not(.unread)")), (1, 2))
        self.assertEqual(self.titles(), titles)
        self.assertEqual(self.bell().text, "1")
        self.assertTrue(self.selenium.title.startswith("(1) "))

    def test_buttons(self):
        Notification.objects.filter(key="2").update(action="")
        self.force_notifications_refresh()
        labels = {}
        for read_at in (None, now()):
            self.refresh_with(read_at=read_at)
            for key in "12":
                notification = Notification.objects.get(key=key)
                buttons = self.selenium.find_elements(By.CSS_SELECTOR, f"#notification_{notification.pk} .btn")
                labels[key, notification.is_read] = [button.get_attribute("title") for button in buttons]
        self.assertEqual(
            labels,
            {
                ("1", False): ["Ouvrir", "Marquer comme lue"],
                ("2", False): ["Marquer comme lue"],
                ("1", True): ["Ouvrir", "Marquer comme non lue", "Supprimer"],
                ("2", True): ["Marquer comme non lue", "Supprimer"],
            },
        )

    def test_loading_error(self):
        """
        If the notifications cannot be loaded, the bell is faded and explains it in a tooltip, until they are loaded.
        """
        self.selenium.execute_script("app_notifications.refresh_content_with({data: null, error: true});")
        bell = self.selenium.find_element(By.CSS_SELECTOR, ".notifications.error .fa-bell-slash")
        ActionChains(self.selenium).move_to_element(bell).perform()
        tooltip = WebDriverWait(self.selenium, self.timeout).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, ".tooltip"))
        )
        self.assertIn("Erreur de chargement des notifications", tooltip.text)
        self.force_notifications_refresh()
        self.assertEqual(self.count(".tooltip"), 0)
        self.assertEqual(self.bell().text, "3")

    def test_scrolling(self):
        """
        The list scrolls when it contains more than a few notifications, but not the text below it.
        """
        for i in range(10):
            Notification.objects.create(recipient=self.user, app="test", key=f"more-{i}", title=f"more{i}")
        self.force_notifications_refresh()
        # The text is only displayed if there are notifications that were read
        self.assertEqual(self.count("footer"), 0)
        Notification.objects.get(key="1").mark_read()
        self.force_notifications_refresh()
        items = self.selenium.find_element(By.CSS_SELECTOR, ".items")
        self.assertLessEqual(items.size["height"], 600)
        self.assertGreater(items.get_property("scrollHeight"), items.size["height"])
        footer = self.selenium.find_element(By.CSS_SELECTOR, ".notifications footer")
        self.assertGreaterEqual(footer.location["y"], items.location["y"] + items.size["height"])
        # The whole list fits in the screen
        bottom = self.selenium.execute_script("return arguments[0].getBoundingClientRect().bottom;", footer)
        self.assertLess(bottom, self.selenium.execute_script("return window.innerHeight;"))
        # On a single line, inside of the list
        self.assertLess(footer.size["height"], 30)
        self.assertLessEqual(footer.get_property("scrollWidth"), footer.get_property("clientWidth"))

    def test_open(self):
        """
        The arrow marks the notification as read, and redirects.
        """
        with self.wait_for_page_load():
            self.selenium.find_element(By.CSS_SELECTOR, self.button("2", "show")).click()
        self.assertTrue(self.selenium.current_url.endswith(reverse("board_latests")))
        self.assertEqual(Notification.objects.read().get().title, "salut2")

    def test_keyboard(self):
        """
        The list can be opened and used with the keyboard, and the focus is kept when it is drawn again.
        """
        self.refresh_with(action="")
        # The pointer is moved away from the list, which closes it
        heading = self.selenium.find_element(By.CSS_SELECTOR, "h2")
        ActionChains(self.selenium).move_to_element(heading).perform()
        self.assertFalse(self.is_open())

        self.selenium.find_element(By.ID, "notifications_toggle").send_keys(Keys.ENTER)
        self.assertTrue(self.is_open())
        button = self.selenium.find_element(By.CSS_SELECTOR, self.button("3", "mark"))
        button_id = button.get_attribute("id")
        button.send_keys(Keys.ENTER)
        self.wait_for_notifications()
        self.assertTrue(self.is_open())
        self.assertEqual(self.count(".notification:not(.unread)"), 1)
        self.assertEqual(self.selenium.switch_to.active_element.get_attribute("id"), button_id)

        # The deletion is confirmed with a second key press, and canceled when the focus moves
        dismiss = self.selenium.find_element(By.CSS_SELECTOR, self.button("3", "dismiss"))
        dismiss.send_keys(Keys.ENTER)
        self.assertEqual(self.count(".confirm"), 1)
        dismiss.send_keys(Keys.SHIFT, Keys.TAB)
        self.assertEqual(self.count(".confirm"), 0)

    def test_click(self):
        """
        Opened by a click, the list stays open when it is drawn again or when one of its buttons is used.
        """
        heading = self.selenium.find_element(By.CSS_SELECTOR, "h2")
        toggle = self.selenium.find_element(By.ID, "notifications_toggle")
        toggle.click()
        ActionChains(self.selenium).move_to_element(heading).perform()
        self.assertTrue(self.is_open())
        Notification.objects.create(recipient=self.user, app="test", key="4", title="salut4")
        self.selenium.execute_script("app_notifications.refresh();")
        self.wait_for_notifications()
        self.assertEqual(self.titles(), ["salut4", "salut3", "salut2", "salut1"])
        self.click(self.button("1", "mark"))
        self.assertEqual(self.count(".unread"), 3)
        self.assertTrue(self.is_open())
        toggle.click()
        self.assertFalse(self.is_open())

    def test_error(self):
        """
        The list is drawn again after an error, without the spinner of the button.
        """
        self.refresh_with(action="")
        button = self.button("3", "mark")
        Notification.objects.get(key="3").delete()
        self.click(button)
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".contrib-messages .alert-danger")), 1)
        self.assertEqual((self.count(), self.count(".fa-spinner")), (2, 0))


class NaturalMomentTests(LexpageSeleniumTestCase):
    def test_natural_moment(self):
        self.go()
        # The clock of the browser is set, at a date close to a new year and to a change of time
        script = """
            var now = arguments[0], value = arguments[1], RealDate = Date;
            window.Date = function (...args) {
                return args.length ? new RealDate(...args) : new RealDate(now);
            };
            window.Date.prototype = RealDate.prototype;
            try {
                return env.getFilter('naturalMoment')(value);
            } finally {
                window.Date = RealDate;
            }
        """
        cases = [
            ("2026-01-05T00:10:00", "2026-01-05T00:05:00", "aujourd'hui à 00h05"),
            ("2026-01-05T00:10:00", "2026-01-04T21:40:12.345", "hier à 21h40"),
            # Calendar days, not periods of 24 hours
            ("2026-01-05T00:10:00", "2026-01-03T23:59:00", "il y a 2 jours à 23h59"),
            ("2026-01-05T00:10:00", "2025-12-30T18:23:00", "il y a 6 jours à 18h23"),
            ("2026-01-05T00:10:00", "2025-12-29T18:23:00", "le 29 déc. 2025 à 18h23"),
            ("2026-12-28T12:00:00", "2026-12-21T18:23:00", "le 21 déc. à 18h23"),
            ("2026-03-31T00:10:00", "2026-03-28T18:23:00", "il y a 3 jours à 18h23"),
            ("2026-10-27T23:50:00", "2026-10-24T18:23:00", "il y a 3 jours à 18h23"),
        ]
        for current, value, expected in cases:
            with self.subTest(current=current, value=value):
                self.assertEqual(self.selenium.execute_script(script, current, value), expected)


class NotificationsErrorTests(NotificationsSeleniumTests):
    def test_recover_after_an_error(self):
        """
        The list should be refreshed again, without any action, once the server is back.
        """
        user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")
        Notification.objects.get_or_create(recipient=user, app="test", key="1", title="salut", description="coucou")
        self.login()

        wait = WebDriverWait(self.selenium, self.timeout)
        notification = (By.CSS_SELECTOR, ".notifications .list .notification")
        wait.until(EC.presence_of_element_located(notification))

        self.selenium.execute_script(
            "window.valid_url = app_notifications.content_url;"
            "app_notifications.timer_delay = 0.2;"
            "app_notifications.content_url = '/missing/';"
            "app_notifications.refresh();"
        )
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".notifications.error")))

        # Nothing changed on the server in the meantime
        self.selenium.execute_script("app_notifications.content_url = window.valid_url;")
        wait.until(EC.presence_of_element_located(notification))
