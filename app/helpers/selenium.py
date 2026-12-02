from contextlib import contextmanager
from unittest import skipIf

from django.conf import settings
from django.core.cache import cache
from django.urls import reverse

from time import sleep
from django.utils.module_loading import import_string
from django.test import LiveServerTestCase
from selenium.webdriver.support.wait import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By
from selenium.common import exceptions

__all__ = ['LexpageSeleniumTestCase', 'WebDriverWait', 'EC', 'By', 'exceptions']


@skipIf(not getattr(settings, 'SELENIUM_WEBDRIVER', None), 'Selenium webdriver is not defined')
class LexpageSeleniumTestCase(LiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.selenium = import_string(settings.SELENIUM_WEBDRIVER)()
        cls.selenium.implicitly_wait(1)
        cls.selenium.set_window_size(1024, 768)
        cls.timeout = 10

        # Reset cache
        cache.clear()

    @classmethod
    def tearDownClass(cls):
        cls.selenium.quit()
        super(LexpageSeleniumTestCase, cls).tearDownClass()

    def sleep(self, duration):
        return sleep(duration)

    def go(self, url=''):
        self.selenium.get(self.live_server_url + url)

    def logout(self):
        account_menu = self.selenium.find_element(
            By.CSS_SELECTOR,
            '.navbar-right > li.dropdown:last-child',
        )
        self.selenium.execute_script('arguments[0].classList.add("open");', account_menu)
        logout_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, 'form.logout-form .confirm-action'))
        )
        logout_button.click()
        confirm_button = WebDriverWait(self.selenium, self.timeout).until(
            EC.element_to_be_clickable((By.ID, 'confirm-action-yes'))
        )
        with self.wait_for_page_load():
            confirm_button.click()

    def login(self, username='user1', password='user1', incognito=False):
        self.go(reverse('auth_login'))
        username_input = self.selenium.find_element(By.NAME, "username")
        username_input.send_keys(username)
        password_input = self.selenium.find_element(By.NAME, "password")
        password_input.send_keys(password)

        if incognito:
            self.selenium.find_element(By.NAME, 'incognito').click()

        with self.wait_for_page_load():
            self.selenium.find_element(By.XPATH, '//button[text()="S\'identifier"]').click()

        try:
            element = self.selenium.find_element(By.CSS_SELECTOR, '.alert.alert-danger')
            raise AssertionError('Cannot login: ' + element.text)
        except exceptions.NoSuchElementException:
            pass

        #WebDriverWait(self.selenium, self.timeout).until(
        #    EC.text_to_be_present_in_element((By.CSS_SELECTOR, '.contrib-messages .alert'), 'Bienvenue')
        #)

    @contextmanager
    def wait_for_page_load(self, timeout=None):
        old_page = self.selenium.find_element(By.TAG_NAME, 'html')
        yield
        WebDriverWait(self.selenium, timeout or self.timeout).until(
            EC.staleness_of(old_page)
        )