from contextlib import contextmanager
from time import sleep
from unittest import skipIf

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.cache import cache
from django.test import LiveServerTestCase, override_settings
from django.urls import reverse
from django.utils.module_loading import import_string
from selenium.common import exceptions
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait

__all__ = ["LexpageSeleniumTestCase", "WebDriverWait", "EC", "By", "exceptions"]

# With the manifest (see settings_dev), the live server serves the collected files; otherwise, the source files.
LiveServerBase = LiveServerTestCase if settings.STATIC_MANIFEST else StaticLiveServerTestCase


@override_settings(
    # Redis would be shared by the processes of "test --parallel", unlike the local memory
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    # Users are created and logged in by almost every test: the default algorithm is slow on purpose
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher", *settings.PASSWORD_HASHERS],
)
@skipIf(not getattr(settings, "SELENIUM_WEBDRIVER", None), "Selenium webdriver is not defined")
class LexpageSeleniumTestCase(LiveServerBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.selenium = import_string(settings.SELENIUM_WEBDRIVER)()
        cls.selenium.set_window_size(1024, 768)
        cls.timeout = 10

        # Reset cache
        cache.clear()

    @classmethod
    def tearDownClass(cls):
        cls.selenium.quit()
        super().tearDownClass()

    def sleep(self, duration):
        return sleep(duration)

    def scroll_to(self, element):
        """
        Scroll to the element and wait for the end of the (smooth) scrolling. Otherwise, the element may still be
        moving when it is clicked, which Chrome reports as an intercepted click.
        """
        self.selenium.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        self.wait_for_scroll_end()

    def wait_for_scroll_end(self):
        positions = [None]

        def is_still(driver):
            positions.append(driver.execute_script("return window.scrollY;"))
            return positions[-1] == positions[-2]

        WebDriverWait(self.selenium, self.timeout, poll_frequency=0.1).until(is_still)

    def go(self, url=""):
        self.selenium.get(self.live_server_url + url)

    def logout(self):
        account_toggle = self.selenium.find_element(By.CSS_SELECTOR, ".account .dropdown-toggle")
        self.selenium.execute_script("bootstrap.Dropdown.getOrCreateInstance(arguments[0]).show();", account_toggle)
        logout_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "form.logout-form .confirm-action"))
        )
        logout_button.click()
        confirm_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.ID, "confirm-action-yes"))
        )
        with self.wait_for_page_load():
            confirm_button.click()

    def login(self, username="user1", password="user1"):
        self.go(reverse("auth_login"))
        username_input = self.selenium.find_element(By.NAME, "username")
        username_input.send_keys(username)
        password_input = self.selenium.find_element(By.NAME, "password")
        password_input.send_keys(password)

        with self.wait_for_page_load():
            self.selenium.find_element(By.XPATH, '//button[text()="S\'identifier"]').click()

        try:
            element = self.selenium.find_element(By.CSS_SELECTOR, ".alert.alert-danger")
            raise AssertionError("Cannot login: " + element.text)
        except exceptions.NoSuchElementException:
            pass

        # WebDriverWait(self.selenium, self.timeout).until(
        #    EC.text_to_be_present_in_element((By.CSS_SELECTOR, '.contrib-messages .alert'), 'Bienvenue')
        # )

    @contextmanager
    def wait_for_page_load(self, timeout=None):
        old_page = self.selenium.find_element(By.TAG_NAME, "html")
        yield
        # While the page is being replaced, Chrome may answer with an internal error ("Node with given id does not
        # belong to the document") instead of reporting a stale element: ignore it and try again.
        WebDriverWait(self.selenium, timeout or self.timeout, ignored_exceptions=[exceptions.WebDriverException]).until(
            EC.staleness_of(old_page)
        )
