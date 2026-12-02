import os
import shutil
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from PIL import Image, ImageChops

from helpers.selenium import By, EC, LexpageSeleniumTestCase, WebDriverWait


REFERENCE_DIR = Path(__file__).with_name('tests_visual_reference')
ARTIFACT_DIR = Path(os.environ.get('VISUAL_ARTIFACTS_DIR', 'artifacts/visual'))
PIXEL_DELTA = 24
MAX_DIFFERENT_PIXEL_RATIO = 0.01


def remote_firefox():
    from selenium.webdriver import Remote
    from selenium.webdriver.firefox.options import Options

    return Remote(
        command_executor=os.environ.get('SELENIUM_REMOTE_URL', 'http://127.0.0.1:4444'),
        options=Options(),
    )


class VisualRegressionTests(LexpageSeleniumTestCase, StaticLiveServerTestCase):
    fixtures = ['devel']
    host = '127.0.0.1'

    def setUp(self):
        super().setUp()
        self.selenium.set_window_size(1024, 768)
        self.selenium.set_page_load_timeout(30)
        self.login()

    def test_theme_pages_match_reference(self):
        pages = {
            'homepage': reverse('homepage'),
            'blog': reverse('blog_tags'),
            'board': reverse('board_latests'),
            'profile': reverse('profile_show', kwargs={'username': 'user1'}),
            'datepicker': reverse('profile_edit'),
        }
        update_references = os.environ.get('VISUAL_UPDATE_REFERENCES') == '1'
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

        for theme, _ in settings.THEMES['ALL']:
            with self.subTest(theme=theme):
                forced_themes = {**settings.THEMES, 'FORCED': theme}
                with override_settings(THEMES=forced_themes):
                    for page_name, url in pages.items():
                        with self.subTest(page=page_name):
                            self.selenium.get(self.live_server_url + url)
                            self.selenium.find_element(By.TAG_NAME, 'body')
                            WebDriverWait(self.selenium, self.timeout).until(
                                EC.presence_of_element_located(
                                    (By.CSS_SELECTOR, '.minichat-text-content')
                                )
                            )
                            self.selenium.execute_async_script(
                                'const done = arguments[0]; '
                                'if (document.fonts && document.fonts.ready) '
                                'document.fonts.ready.then(() => setTimeout(done, 250)); '
                                'else setTimeout(done, 250);'
                            )

                            filename = '{}__{}.png'.format(theme, page_name)
                            artifact = ARTIFACT_DIR / filename
                            self.selenium.save_screenshot(str(artifact))

                            reference = REFERENCE_DIR / filename
                            if update_references:
                                REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
                                shutil.copyfile(artifact, reference)
                                continue

                            self.assertTrue(reference.exists(), 'Missing visual reference: {}'.format(reference))
                            self.assert_images_match(reference, artifact)

    def assert_images_match(self, reference_path, actual_path):
        with Image.open(reference_path) as reference, Image.open(actual_path) as actual:
            self.assertEqual(actual.size, reference.size, 'Screenshot dimensions changed')
            difference = ImageChops.difference(reference.convert('RGB'), actual.convert('RGB'))
            changed_pixels = sum(
                max(pixel) > PIXEL_DELTA
                for pixel in difference.getdata()
            )
            total_pixels = reference.width * reference.height
            changed_ratio = changed_pixels / total_pixels

        self.assertLessEqual(
            changed_ratio,
            MAX_DIFFERENT_PIXEL_RATIO,
            'Visual difference {:.2%} exceeds {:.2%}'.format(
                changed_ratio,
                MAX_DIFFERENT_PIXEL_RATIO,
            ),
        )
