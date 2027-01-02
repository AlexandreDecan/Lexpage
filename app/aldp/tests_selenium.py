import datetime

from django.contrib.auth.models import User
from django.urls import reverse
from selenium.webdriver.common.by import By

from aldp import game
from aldp.models import Round, Season
from helpers.dates import local_now
from helpers.selenium import LexpageSeleniumTestCase

SITE = "https://example.org"


class AldpTests(LexpageSeleniumTestCase):
    fixtures = ["devel"]

    def setUp(self):
        super().setUp()
        self.admin = User.objects.get(username="admin")
        game.start_season(Season(title="Essai", description="Texte", round_count=2, question_count=1), self.admin, SITE)
        self.players = [game.invite(name, self.admin) for name in ("Ann", "Bob", "Cid")]
        round = Round.objects.get(number=1)
        question = round.questions.get()
        game.prepare_round(1, "Introduction", {question.pk: "Un animal ?"})
        game.launch_round(1, local_now() + datetime.timedelta(days=1), self.admin, SITE)
        for player, text in zip(self.players, ("chat", "chien", "chien"), strict=True):
            game.save_answers(player, {question.pk: text})
        Round.objects.filter(pk=round.pk).update(deadline=local_now())
        question.is_counted = True
        question.save()

    def find(self, selector):
        return self.selenium.find_element(By.CSS_SELECTOR, selector)

    def test_message_floats(self):
        self.login("admin", "admin")
        self.go(reverse("aldp_round_publish"))
        message, button = self.find(".aldp-message"), self.find(".aldp-message .float")
        self.assertFalse(self.find(".aldp-message .fold").is_displayed())
        self.scroll_to(button)
        button.click()
        self.assertEqual(message.value_of_css_property("position"), "fixed")

        self.find(".aldp-message .fold").click()
        self.assertFalse(message.find_element(By.TAG_NAME, "textarea").is_displayed())
        button.click()
        self.assertEqual(message.value_of_css_property("position"), "static")
        self.assertTrue(message.find_element(By.TAG_NAME, "textarea").is_displayed())

    def test_ranking_is_sorted(self):
        game.publish_round("Résumé", self.admin)
        self.go(reverse("aldp_ranking", args=[1]))

        def names():
            return [
                cell.get_attribute("textContent").split()[-1]
                for cell in self.selenium.find_elements(By.CSS_SELECTOR, ".aldp-ranking tbody th")
            ]

        self.assertEqual(names(), ["Bob", "Cid", "Ann"])
        button = self.find(".aldp-ranking .total button")
        self.scroll_to(button)
        button.click()
        self.assertEqual(names(), ["Ann", "Bob", "Cid"])
        self.find(".aldp-ranking thead .rank button").click()
        self.assertEqual(names(), ["Bob", "Cid", "Ann"])
