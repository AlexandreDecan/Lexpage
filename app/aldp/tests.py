import datetime
import re
from io import StringIO
from threading import Barrier, Thread
from unittest import mock

from django.contrib.admin.sites import site as admin_site
from django.contrib.auth.models import Permission, User
from django.contrib.messages import get_messages
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.template import Context, Template
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.dateformat import format

from aldp import counting, game, texts
from aldp.models import Answer, Player, Round, Season
from aldp.results import Results
from board.models import Flag, Message
from board.models import Thread as BoardThread
from helpers.dates import local_now
from notifications.models import Notification

SITE = "https://example.org"
DAY = datetime.timedelta(days=1)


class SeasonMixin:
    """
    A season of 2 rounds of 2 questions, run by Boss (its creator) and Helper, with three members (Ann, Bob and Cid) and
    a guest (Gus).
    """

    def setUp(self):
        self.boss, self.helper, self.ann, self.bob, self.cid, self.dan = (
            User.objects.create_user(name) for name in ("Boss", "Helper", "Ann", "Bob", "Cid", "Dan")
        )
        for user in (self.boss, self.helper):
            user.user_permissions.set(Permission.objects.filter(codename__in=("can_create", "can_manage")))
        self.season = Season(title="Essai", description="Une description.", round_count=2, question_count=2)
        game.start_season(self.season, self.boss, SITE)
        self.players = {user.username: game.join(user) for user in (self.ann, self.bob, self.cid)}
        self.players["Gus"] = self.guest = game.invite("Gus", self.boss)

    def prepare(self, number=1):
        round = self.season.rounds.get(number=number)
        questions = {question.pk: f"Question {question.position} ?" for question in round.questions.all()}
        game.prepare_round(number, "Une introduction.", questions)
        return round

    def launch(self, number=1, delay=4 * DAY):
        self.prepare(number)
        game.launch_round(number, local_now() + delay, self.boss, SITE)
        return self.season.rounds.get(number=number)

    def answer(self, round, **answers):
        """
        Save the answers, given as name="first answer|second answer".
        """
        for name, text in answers.items():
            game.save_answers(
                self.players[name],
                dict(zip(round.questions.values_list("pk", flat=True), text.split("|"), strict=False)),
            )

    def close(self, round):
        Round.objects.filter(pk=round.pk).update(deadline=local_now())
        round.refresh_from_db()

    @transaction.atomic
    def count(self):
        """
        Group the identical answers of the closed round, and validate its questions.
        """
        round = game.lock_closed_round()
        round.questions.update(is_counted=True)
        return round

    def play(self, number=1, **answers):
        """
        Play a round until its results are published.
        """
        round = self.launch(number)
        self.answer(round, **answers)
        self.close(round)
        self.count()
        game.publish_round("Un résumé.", self.boss)
        round.refresh_from_db()
        return round

    def url(self, name, **kwargs):
        return reverse(f"aldp_{name}", kwargs=kwargs)

    def guest_url(self):
        return self.url("guest", key=self.guest.key)

    def messages(self, response):
        return [str(message) for message in get_messages(response.wsgi_request)]


class RulesTests(SeasonMixin, TestCase):
    def test_single_current_season(self):
        with self.assertRaises(game.Refused):
            game.start_season(Season(title="Autre", description="Texte"), self.boss, SITE)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Season.objects.create(number=9, title="Autre", description="Texte")
        self.assertEqual(Season.objects.count(), 1)

        game.end_season("Fin.", self.boss)
        game.start_season(Season(title="Autre", description="Texte"), self.boss, SITE)
        self.assertEqual(Season.objects.current().number, 2)

    def test_launch_requires_questions_and_a_future_deadline(self):
        with self.assertRaisesMessage(game.Refused, "Il manque l'introduction ou des questions"):
            game.launch_round(1, local_now() + DAY, self.boss, SITE)
        game.prepare_round(1, " ", {question.pk: "?" for question in self.season.rounds.first().questions.all()})
        with self.assertRaisesMessage(game.Refused, "Il manque l'introduction"):
            game.launch_round(1, local_now() + DAY, self.boss, SITE)
        self.prepare()
        with self.assertRaisesMessage(game.Refused, "La clôture est déjà passée"):
            game.launch_round(1, local_now() - DAY, self.boss, SITE)
        self.assertFalse(self.season.rounds.running().exists())
        self.assertEqual(self.season.thread.number, 1)

    def test_one_round_at_a_time(self):
        round = self.launch()
        self.prepare(2)
        for closed in (False, True):
            with self.subTest(closed=closed), self.assertRaisesMessage(game.Refused, "Une manche est en cours"):
                if closed:
                    self.close(round)
                game.launch_round(2, local_now() + DAY, self.boss, SITE)
        with self.assertRaises(game.Refused):
            game.prepare_round(1, "Trop tard", {})
        with self.assertRaises(game.Refused):
            game.end_season("Fin.", self.boss)

    def test_answers(self):
        round = self.launch()
        self.answer(round, Ann="  deux   mots |chat", Bob="   |")
        self.assertEqual(
            list(self.players["Ann"].answers.order_by("pk").values_list("text", flat=True)), ["deux mots", "chat"]
        )
        self.assertEqual(round.answer_counts(), {self.players["Ann"].pk: 2})

        # An answer can be changed or removed
        self.answer(round, Ann="chien|  ")
        self.assertEqual([answer.text for answer in self.players["Ann"].answers.all()], ["chien"])

    def test_no_answer_from_the_deadline(self):
        round = self.launch()
        for now, accepted in ((round.deadline - datetime.timedelta(microseconds=1), True), (round.deadline, False)):
            with self.subTest(accepted=accepted), mock.patch("django.utils.timezone.now", return_value=now):
                if accepted:
                    self.answer(round, Ann="chat|chien")
                else:
                    with self.assertRaises(game.Refused):
                        self.answer(round, Ann="trop|tard")
        self.assertEqual(Answer.objects.filter(text="chat").count(), 1)

    def test_default_deadline(self):
        date = local_now().date() + 4 * DAY
        self.assertEqual(self.season.default_deadline(), datetime.datetime.combine(date, datetime.time()))
        # At the same time as the previous round, even if it was extended
        round = self.play(Ann="chat|chat")
        Round.objects.filter(pk=round.pk).update(deadline=datetime.datetime(2026, 1, 5, 18, 30))
        self.assertEqual(self.season.default_deadline(), datetime.datetime.combine(date, datetime.time(18, 30)))

    def test_start_is_the_launch_of_the_first_round(self):
        self.assertIsNone(self.season.start)
        round = self.launch()
        self.assertEqual(Season.objects.get(pk=self.season.pk).start, round.date_launched)

    def test_extend(self):
        round = self.launch()
        with self.assertRaises(game.Refused):
            game.extend_round(round.deadline)
        game.extend_round(round.deadline + DAY)
        self.close(round)
        with self.assertRaisesMessage(game.Refused, "La manche est close"):
            game.extend_round(local_now() + DAY)

    def test_join_with_the_name_of_a_guest(self):
        gus = User.objects.create_user("gus")
        with self.assertRaisesMessage(game.Refused, "Un invité s'appelle déjà gus"):
            game.join(gus)

    def test_link_to_the_thread_with_the_name_of_a_guest(self):
        self.client.force_login(User.objects.create_user("gus"))
        self.client.post(self.url("play"), {"join": ""})
        content = self.client.get(self.url("play")).content.decode()
        url = self.season.thread.get_absolute_url()
        self.assertIn(f"demandez <a class='alert-link' href='{url}'>dans la discussion de la saison</a> qu", content)

        self.season.thread.delete()
        with self.assertRaisesMessage(game.Refused, "demandez dans la discussion de la saison qu"):
            game.join(User.objects.get(username="gus"))

    def test_invite_requires_an_unused_name(self):
        for name in ("GUS", "ann", " dan "):
            with self.subTest(name=name), self.assertRaises(game.Refused):
                game.invite(name, self.boss)

    def test_deleted_account_and_thread(self):
        round = self.play(Ann="chat|chat", Bob="chat|chien")
        self.ann.delete()
        self.boss.delete()  # with the messages of the season
        self.season.refresh_from_db()
        round.refresh_from_db()
        self.assertEqual((self.season.creator, self.season.thread, round.summary), (None, None, None))

        self.client.force_login(self.bob)
        for url in (self.url("play"), self.season.get_absolute_url(), round.get_absolute_url()):
            self.assertContains(self.client.get(url), "Ann")

        # The next message creates another thread
        self.prepare(2)
        game.launch_round(2, local_now() + DAY, self.helper, SITE)
        self.assertEqual(BoardThread.objects.count(), 1)

    def test_delete_player_and_season(self):
        self.play(Ann="chat|chat")
        self.client.force_login(User.objects.create_superuser("root"))
        self.client.post(reverse("admin:aldp_player_delete", args=(self.players["Ann"].pk,)), {"post": "yes"})
        self.assertTrue(self.season.players.filter(user=self.ann).exists())  # the scores of the others would change
        self.client.post(reverse("admin:aldp_season_delete", args=(self.season.pk,)), {"post": "yes"})
        self.assertFalse(Season.objects.exists())

    def test_renamed_account(self):
        self.ann.username = "Anna"
        self.ann.save()
        self.assertEqual(str(Player.objects.get(user=self.ann)), "Anna")

    def test_link_guest_to_account(self):
        round = self.play(Gus="chat|chat", Ann="chat|chien")
        key = self.guest.key
        self.client.force_login(User.objects.create_superuser("root"))
        self.client.post(
            reverse("admin:aldp_player_change", args=(self.guest.pk,)),
            {"season": self.season.pk, "name": "Gus", "user": self.dan.pk},
        )
        self.guest.refresh_from_db()
        self.assertEqual((str(self.guest), self.guest.is_guest, self.guest.answers.count()), ("Dan", False, 2))
        self.assertEqual(self.client.get(self.url("guest", key=key)).status_code, 404)
        self.assertContains(self.client.get(round.get_absolute_url()), 'title="Dan"')

        # An account cannot play twice
        response = self.client.post(
            reverse("admin:aldp_player_change", args=(self.guest.pk,)),
            {"season": self.season.pk, "name": "Gus", "user": self.ann.pk},
        )
        self.assertContains(response, "Ce compte joue déjà dans cette saison.")


class CountingTests(SeasonMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.round = self.launch()
        self.answer(self.round, Ann="Épinards|x", Bob="epinards|x", Cid="Les épinards|x", Gus="???|x")
        self.close(self.round)
        with transaction.atomic():
            self.question = game.lock_closed_round().questions.first()

    def groups(self):
        return [
            ("trash" if group.is_trash else group.label, group.size) for group in counting.sorted_groups(self.question)
        ]

    def pk(self, label):
        return self.question.groups.get(label=label).pk

    def test_identical_answers_are_grouped(self):
        self.assertEqual(self.groups(), [("Épinards", 2), ("???", 1), ("Les épinards", 1)])

    def test_merge_then_detach(self):
        counting.merge(self.question, [self.pk("Épinards"), self.pk("Les épinards")])
        self.assertEqual(self.groups(), [("Épinards", 3), ("???", 1)])
        counting.detach(self.question, Answer.objects.get(text="Les épinards").pk)
        self.assertEqual(self.groups(), [("Épinards", 2), ("???", 1), ("Les épinards", 1)])

    def test_label(self):
        pk = self.pk("Épinards")
        counting.set_labels(self.question, {pk: "epinards"})
        self.assertEqual(self.groups()[0], ("epinards", 2))
        # Only an answer of the group can be chosen
        counting.set_labels(self.question, {pk: "Autre chose"})
        self.assertEqual(self.groups()[0], ("Épinards", 2))

    def test_discard_then_restore(self):
        counting.discard(self.question, [self.pk("???"), self.pk("Les épinards")])
        self.assertEqual(self.groups(), [("Épinards", 2), ("trash", 2)])
        for text in ("???", "Les épinards"):
            counting.detach(self.question, Answer.objects.get(text=text).pk)
        self.assertEqual(self.groups(), [("Épinards", 2), ("???", 1), ("Les épinards", 1)])

    def test_page(self):
        url = self.url("round_count", question=self.question.pk)
        self.client.force_login(self.helper)
        self.assertRedirects(self.client.get(self.url("round_end")), url)
        response = self.client.get(url)
        for name in ("Ann", "Bob", "Cid", "Gus"):  # anonymous
            self.assertNotContains(response, name)

        self.client.post(url, {"merge": "", "group": [self.pk("Épinards"), self.pk("Les épinards")]})
        self.client.post(url, {"discard": "", "group": [self.pk("???")]})
        self.assertEqual(self.groups(), [("Épinards", 3), ("trash", 1)])

        # The confirmation needs every question
        self.assertRedirects(self.client.get(self.url("round_publish")), self.url("round_end"), target_status_code=302)
        self.client.post(url, {"next": ""})
        second = self.round.questions.last()
        response = self.client.post(self.url("round_count", question=second.pk), {"next": ""}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], self.url("round_publish"))
        self.assertContains(response, "<strong>Cid</strong> « Les épinards »")

    def test_question_of_another_round(self):
        self.client.force_login(self.boss)
        other = self.season.rounds.get(number=2).questions.first()
        self.assertEqual(self.client.get(self.url("round_count", question=other.pk)).status_code, 404)


class PlayTests(SeasonMixin, TestCase):
    def data(self, round, *answers):
        return {f"question-{question.pk}": text for question, text in zip(round.questions.all(), answers, strict=False)}

    def test_member_joins_with_the_button(self):
        self.client.force_login(self.dan)
        self.assertContains(self.client.get(self.url("play")), "Rejoignez la partie")
        self.client.post(self.url("play"), {"join": ""})
        self.assertTrue(self.season.players.filter(user=self.dan).exists())
        self.assertContains(self.client.get(self.url("play")), "Vous participez")

    def test_leave(self):
        round = self.launch()
        self.client.force_login(self.ann)
        self.assertContains(self.client.get(self.url("play")), 'name="leave"')
        self.assertTrue(Notification.objects.filter(recipient=self.ann, app="aldp").exists())
        response = self.client.post(self.url("play"), {"leave": ""})
        self.assertEqual(self.messages(response), ["Vous avez quitté la partie."])
        self.assertFalse(self.season.players.filter(user=self.ann).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.ann, app="aldp").exists())

        # It is possible to come back, but not to leave after an answer
        self.client.post(self.url("play"), {"join": ""})
        self.client.post(self.url("play"), self.data(round, "chat", ""))
        self.assertNotContains(self.client.get(self.url("play")), 'name="leave"')
        response = self.client.post(self.url("play"), {"leave": ""})
        self.assertIn("vous ne pouvez plus quitter la partie", self.messages(response)[-1])
        self.assertTrue(self.season.players.filter(user=self.ann).exists())

    def test_guest_cannot_leave(self):
        round = self.launch()
        self.assertNotContains(self.client.get(self.guest_url()), 'name="leave"')
        self.client.post(self.guest_url(), self.data(round, "chat", ""))
        self.client.post(self.guest_url(), {"leave": ""})
        self.assertEqual(Answer.objects.get().text, "chat")

    def test_member_joins_before_answering(self):
        round = self.launch()
        self.client.force_login(self.dan)
        response = self.client.get(self.url("play"))
        self.assertNotIn("form", response.context)
        for question in round.questions.all():
            self.assertContains(response, f"<li>{question}</li>", html=True)
        self.assertNotContains(response, "Envie de jouer")
        response = self.client.post(self.url("play"), self.data(round, "chat", ""))
        self.assertIn("Rejoignez d'abord la partie", self.messages(response)[0])
        self.assertFalse(self.season.players.filter(user=self.dan).exists())

        self.client.post(self.url("play"), {"join": ""})
        self.assertIn("form", self.client.get(self.url("play")).context)
        self.client.post(self.url("play"), self.data(round, "chat", ""))
        self.assertEqual(self.season.players.get(user=self.dan).answers.get().text, "chat")
        self.assertContains(self.client.get(self.url("play")), 'value="chat"')

    def test_answers_after_the_deadline(self):
        round = self.launch()
        self.close(round)
        self.client.force_login(self.ann)
        response = self.client.post(self.url("play"), self.data(round, "chat", ""))
        self.assertIn("La manche est close : vos réponses n'ont pas été enregistrées.", self.messages(response))
        self.assertFalse(Answer.objects.exists())

    def test_too_long_answer(self):
        round = self.launch()
        self.client.force_login(self.ann)
        response = self.client.post(self.url("play"), self.data(round, "x" * 101, "chat"))
        self.assertIn("100 caractères", self.messages(response)[0])
        self.assertEqual(Answer.objects.count(), 0)

    def test_visitor(self):
        round = self.launch()
        response = self.client.get(self.url("play"))
        self.assertContains(response, "Question 1 ?")
        self.assertContains(response, "demandez un lien à Boss")
        self.assertNotContains(response, "question-")
        response = self.client.post(self.url("play"), self.data(round, "chat", ""))
        self.assertRedirects(response, f"{reverse('auth_login')}?next={self.url('play')}")
        self.assertEqual(Answer.objects.count(), 0)

    def test_guest(self):
        round = self.launch()
        self.client.post(self.guest_url(), self.data(round, "chat", ""))
        self.assertEqual(self.guest.answers.get().text, "chat")
        response = self.client.get(self.guest_url())
        self.assertContains(response, 'value="chat"')
        # He is a mere visitor everywhere else
        self.assertNotContains(self.client.get(self.url("play")), "Gus")
        # He already plays, and has no account to join the season with
        self.assertRedirects(self.client.post(self.guest_url(), {"join": ""}), self.guest_url())

    @override_settings(ANALYTICS=True)
    def test_guest_key_does_not_leak(self):
        self.launch()
        response = self.client.get(self.guest_url())
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertEqual(response["X-Robots-Tag"], "noindex")
        self.assertNotContains(response, "analytics")
        self.assertContains(self.client.get(self.url("play")), "analytics")

        for user in (None, self.ann):
            if user:
                self.client.force_login(user)
            for url in (self.url("play"), self.season.get_absolute_url(), self.season.thread.get_absolute_url()):
                self.assertNotContains(self.client.get(url, follow=True), self.guest.key)

    def test_changed_link(self):
        old = self.guest_url()
        self.client.force_login(self.helper)
        self.client.post(self.url("guest_link", pk=self.guest.pk))
        self.guest.refresh_from_db()
        self.assertEqual(self.client.get(old).status_code, 404)
        self.assertEqual(self.client.get(self.guest_url()).status_code, 200)

        # Members have no link
        self.assertEqual(self.client.post(self.url("guest_link", pk=self.players["Ann"].pk)).status_code, 404)

    def test_guest_of_a_past_season(self):
        self.play(Gus="chat|chat")
        game.end_season("Fin.", self.boss)
        self.season = Season(title="Autre", description="Texte", round_count=2, question_count=2)
        game.start_season(self.season, self.boss, SITE)
        round = self.launch()
        self.assertContains(self.client.get(self.guest_url()), "Cette saison est terminée")
        self.client.post(self.guest_url(), self.data(round, "tricheur", ""))
        self.assertFalse(Answer.objects.filter(text="tricheur").exists())

    def test_pages_without_season(self):
        Season.objects.all().delete()
        for name in ("play", "rules", "seasons", "latest_ranking", "latest_round"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(self.url(name), follow=True).status_code, 200)
        self.assertEqual(self.client.get(self.url("ranking", season=1)).status_code, 404)


class VisibilityTests(SeasonMixin, TestCase):
    def test_nobody_sees_the_answers_before_the_publication(self):
        round = self.launch()
        self.answer(round, Ann="secretann|x", Gus="secretgus|x")
        urls = ["play", "rules", "seasons", "latest_ranking", "latest_round", "players", "round_end", "round_prepare"]
        urls = [self.url(name) for name in urls] + [
            round.get_absolute_url(),
            reverse("board_rss"),
            reverse("admin:aldp_round_change", args=(round.pk,)),
            reverse("admin:aldp_player_change", args=(self.guest.pk,)),
        ]
        users = (None, self.bob, self.boss, User.objects.create_superuser("root"))
        for closed in (False, True):
            if closed:
                self.close(round)
                urls.remove(self.url("round_end"))  # anonymous answers, for those who count them
            for user in users:
                if user:
                    self.client.force_login(user)
                for url in urls:
                    with self.subTest(closed=closed, user=user, url=url):
                        content = self.client.get(url, follow=True).content.decode()
                        self.assertNotIn("secretann", content)
                        self.assertNotIn("secretgus", content)
            self.client.logout()
        self.assertNotIn(Answer, admin_site._registry)

    def test_visitors_do_not_know_who_answered(self):
        round = self.play(Ann="chat|chat", Bob="chat|chien", Cid="chien|oiseau", Gus="chat|chien")

        content = self.client.get(round.get_absolute_url()).content.decode()
        for name in ("Ann", "Bob", "Cid"):
            self.assertNotIn(name, content)
        self.assertInHTML(
            '<span class="avatars"><span class="avatar verysmallavatar guest" data-name="Gus" title="Gus" '
            'role="img" aria-label="Gus">G</span> + 2 lexpagiens</span>',
            content,
        )

        # The names of the members are not hidden elsewhere
        self.assertContains(self.client.get(self.season.get_absolute_url()), "Cid")

        self.client.force_login(self.dan)
        response = self.client.get(round.get_absolute_url())
        for name in ("Ann", "Bob", "Cid", "Gus"):
            self.assertContains(response, f'title="{name}"')

    def test_avatars_lead_to_the_profiles(self):
        round = self.play(Ann="chat|chat", Gus="chat|chat")
        self.client.force_login(self.bob)
        for url in (self.url("play"), self.season.get_absolute_url(), round.get_absolute_url()):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, f'<a href="{reverse("profile_show", args=["Ann"])}"><img')
                self.assertNotContains(response, reverse("profile_show", args=["Gus"]))

    def test_raw_and_discarded_answers_are_not_displayed(self):
        round = self.launch()
        self.answer(round, Ann="Chat|x", Bob="CHAT|x", Cid="grossier|x")
        self.close(round)
        with transaction.atomic():
            question = game.lock_closed_round().questions.first()
            counting.discard(question, question.groups.filter(label="grossier"))
        self.count()
        game.publish_round("Un résumé.", self.boss)
        self.client.force_login(self.dan)
        response = self.client.get(round.get_absolute_url())
        self.assertContains(response, "Réponses écartées")
        self.assertNotContains(response, "grossier")
        self.assertNotContains(response, "CHAT")  # "Chat" is displayed


class PermissionsTests(SeasonMixin, TestCase):
    def test_management_pages(self):
        question = self.season.rounds.first().questions.first()
        urls = [
            self.url(name)
            for name in ("season_create", "round_prepare", "players", "round_end", "round_publish", "season_end")
        ]
        urls += [self.url("round_count", question=question.pk), self.url("guest_link", pk=self.guest.pk)]
        for url in urls:
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    self.client.force_login(self.ann)
                    self.assertEqual(getattr(self.client, method)(url).status_code, 404)

    def test_each_permission(self):
        self.ann.user_permissions.set(Permission.objects.filter(codename="can_manage"))
        self.client.force_login(self.ann)
        self.assertEqual(self.client.get(self.url("players")).status_code, 200)
        self.assertEqual(self.client.get(self.url("season_create")).status_code, 404)

    def test_menu(self):
        def menu():
            perms = self.client.get(self.url("rules")).context["perms"]
            return Template("{% include 'aldp/_menu.html' %}").render(Context({"perms": perms}))

        self.assertNotIn("Administrer", menu())
        self.assertNotIn("Pas de saison en cours", menu())
        self.client.force_login(self.boss)
        self.assertIn("Administrer", menu())
        self.assertIn(f'disabled" href="{self.url("season_create")}"', menu())
        self.assertIn(f'disabled" href="{self.url("latest_ranking")}"', menu())
        self.play(Ann="chat|chat")
        self.assertNotIn(f'disabled" href="{self.url("latest_ranking")}"', menu())
        game.end_season("Fin.", self.boss)
        self.assertNotIn(f'disabled" href="{self.url("season_create")}"', menu())
        self.assertIn("Pas de saison en cours", menu())
        self.assertIn(f'disabled" href="{self.url("play")}"', menu())


class ManagementTests(SeasonMixin, TestCase):
    def assertConfirmed(self, response, *links):
        """
        The last page tells what was done, with these links.
        """
        self.assertEqual(
            re.findall(r"<a class='alert-link' href='(.*?)'>(.*?)</a>", self.messages(response)[-1]),
            [(url, text) for url, text in links],
        )

    def test_confirmation_links(self):
        self.client.force_login(self.boss)
        thread = self.season.thread

        def launch(number):
            round = self.prepare(number)
            data = {f"question-{question.pk}": "?" for question in round.questions.all()}
            data |= {"introduction": "!", "launch": "", "deadline": "2099-01-01T00:00"}
            response = self.client.post(self.url("round_prepare", number=number), data)
            self.assertRedirects(response, self.url("round_end"))
            return response, Message.objects.last().get_absolute_url()

        def publish(number):
            self.close(self.season.rounds.get(number=number))
            self.count()
            return self.client.post(self.url("round_publish"), self.publish_data())

        # Nobody else wrote in the thread, which was never read
        response, url = launch(1)
        self.assertConfirmed(response, (url, "Voir le message généré"))

        # Someone did: from the beginning of the thread, as it was never read
        Message.objects.create(author=self.ann, thread=thread, text="Chouette !")
        response = publish(1)
        url = Message.objects.last().get_absolute_url()
        both = "Lire à partir du premier non lu", "Voir directement le message généré"
        self.assertConfirmed(response, (thread.get_absolute_url(), both[0]), (url, both[1]))
        self.assertFalse(Flag.objects.exists())  # reading or following the thread is up to the user

        # Everything was read until the message of Bob
        flag = Flag.objects.create(user=self.boss, thread=thread, message=Message.objects.last())
        Message.objects.create(author=self.bob, thread=thread, text="Bien joué !")
        response, url = launch(2)
        self.assertConfirmed(response, (reverse("board_thread_show_unread", args=[thread.pk]), both[0]), (url, both[1]))

        # Everything was read: our own message is the only new one
        flag.message = Message.objects.last()
        flag.save()
        response = publish(2)
        self.assertConfirmed(response, (Message.objects.last().get_absolute_url(), "Voir le message généré"))

        # The links are usable in the page
        content = self.client.get(self.url("round_end")).content.decode()
        self.assertIn("""contrib_message("success", "Les résultats sont publiés. <a class='alert-link'""", content)

    def test_start_season(self):
        game.end_season("Fin.", self.boss)
        self.client.force_login(self.helper)
        data = {"title": "Deux", "description": "Texte", "round_count": 3, "question_count": 4, "round_days": 5}
        yesterday = local_now().date() - DAY
        response = self.client.post(self.url("season_create"), data | {"first_round_date": yesterday})
        self.assertContains(response, "Cette date est déjà passée.")
        data["first_round_date"] = yesterday + 3 * DAY
        response = self.client.post(self.url("season_create"), data)
        season = Season.objects.current()
        message = season.thread.last_message
        self.assertRedirects(response, self.url("round_prepare"))
        self.assertEqual((season.number, season.creator, message.author), (2, self.helper, self.helper))
        self.assertEqual([round.questions.count() for round in season.rounds.all()], [4, 4, 4])

    def test_prepare_and_launch(self):
        round = self.season.rounds.first()
        first, second = round.questions.all()
        url = self.url("round_prepare", number=1)
        self.client.force_login(self.helper)
        self.client.post(url, {"introduction": "", f"question-{first.pk}": "Un ?", f"question-{second.pk}": ""})
        response = self.client.get(url)
        self.assertContains(response, "Il manque l'introduction et 1 question.")
        # Today at midnight, plus the usual length
        expected = datetime.datetime.combine(local_now().date() + 4 * DAY, datetime.time())
        self.assertContains(response, f'value="{expected:%Y-%m-%dT%H:%M}"')

        data = {
            "introduction": "Bonjour",
            f"question-{first.pk}": "Un ?",
            f"question-{second.pk}": "Deux ?",
            "launch": "",
            "deadline": expected.isoformat(),
        }
        response = self.client.post(url, data)
        round.refresh_from_db()
        message = Message.objects.last()
        self.assertRedirects(response, self.url("round_end"))
        self.assertEqual((round.deadline, message.author), (expected, self.helper))
        self.assertIn("2. Deux ?", message.text)

    def test_extend(self):
        round = self.launch()
        self.client.force_login(self.helper)
        self.assertContains(self.client.get(self.url("round_end")), "0 joueur sur 4 a répondu")
        self.client.post(self.url("round_end"), {"deadline": (round.deadline + DAY).isoformat()})
        self.assertGreater(self.season.rounds.get(number=1).deadline, round.deadline)

    def test_players(self):
        round = self.launch()
        self.answer(round, Ann="chat|chat", Bob="chat|")
        self.client.force_login(self.helper)
        response = self.client.get(self.url("players"))
        self.assertContains(response, "1/2")
        self.assertContains(response, self.guest_url())
        self.client.post(self.url("players"), {"name": "Lea"})
        self.assertEqual(self.season.players.get(name="Lea").invited_by, self.helper)

    def publish_data(self):
        response = self.client.get(self.url("round_publish"))
        return {"fingerprint": response.context["fingerprint"], "text": "Mon résumé"}

    def test_publish(self):
        round = self.launch()
        self.answer(round, Ann="chat|chat")
        self.close(round)
        self.count()
        self.client.force_login(self.helper)
        data = self.publish_data()
        response = self.client.post(self.url("round_publish"), data)
        self.assertRedirects(response, self.url("round_end"))
        round.refresh_from_db()
        self.assertEqual((round.summary.text, round.summary.author), ("Mon résumé", self.helper))

        # Same form sent twice
        count = Message.objects.count()
        self.client.post(self.url("round_publish"), data)
        self.assertEqual(Message.objects.count(), count)

    def test_publish_after_a_change(self):
        round = self.launch()
        self.answer(round, Ann="chat|chat", Bob="chien|chat")
        self.close(round)
        question = self.count().questions.first()
        self.client.force_login(self.helper)
        data = self.publish_data()
        counting.merge(question, question.groups.values_list("pk", flat=True))
        response = self.client.post(self.url("round_publish"), data)
        self.assertContains(response, "Les résultats ont changé")
        self.assertContains(response, "Mon résumé")  # not lost
        self.assertFalse(self.season.rounds.published().exists())
        self.client.post(self.url("round_publish"), data | {"fingerprint": response.context["fingerprint"]})
        self.assertTrue(self.season.rounds.published().exists())

    def test_end_season(self):
        self.play(Ann="chat|chat", Bob="chat|chien")
        self.client.force_login(self.helper)
        response = self.client.get(self.url("season_end"))
        self.assertContains(response, "Aucune autre ne pourra être lancée")
        response = self.client.post(
            self.url("season_end"), {"text": "Fin !", "fingerprint": response.context["fingerprint"]}
        )
        self.season.refresh_from_db()
        self.assertRedirects(response, self.season.get_absolute_url())
        self.assertContains(self.client.get(self.season.get_absolute_url()), "Cette saison est terminée")
        self.assertIsNotNone(self.season.date_ended)
        self.assertContains(self.client.get(self.url("seasons")), "remportée par Ann et Bob")

    def test_end_season_without_any_round(self):
        self.client.force_login(self.boss)
        response = self.client.get(self.url("season_end"))
        self.assertEqual(response.status_code, 200)
        self.client.post(self.url("season_end"), {"text": "Fin !", "fingerprint": response.context["fingerprint"]})
        self.assertIsNone(Season.objects.current())
        for name in ("play", "seasons", "latest_ranking", "latest_round"):
            self.assertEqual(self.client.get(self.url(name), follow=True).status_code, 200)

    def test_number_of_queries_does_not_depend_on_the_players(self):
        round = self.play(Ann="chat|chat")
        self.client.force_login(self.ann)
        self.client.get(round.get_absolute_url())
        counts = []
        for prefix in ("first", "second"):
            with CaptureQueriesContext(connection) as queries:
                self.client.get(round.get_absolute_url())
            counts.append(len(queries))
            for i in range(5):
                game.join(User.objects.create_user(f"{prefix}{i}"))
        self.assertEqual(*counts)


class ConcurrencyTests(SeasonMixin, TransactionTestCase):
    def test_simultaneous_publications(self):
        round = self.launch()
        self.close(round)
        self.count()
        barrier, results = Barrier(2), []

        def publish():
            barrier.wait()
            try:
                game.publish_round("Un résumé.", self.boss)
                results.append("published")
            except game.Refused:
                results.append("refused")
            finally:
                connection.close()

        threads = [Thread(target=publish) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["published", "refused"])
        self.assertEqual(Message.objects.filter(text="Un résumé.").count(), 1)


class TextsTests(SeasonMixin, TestCase):
    def preview(self, round):
        self.close(round)
        self.count()
        return texts.round_summary(Results(Season.objects.get(pk=self.season.pk), preview=round), SITE)

    def test_season_start(self):
        self.assertEqual(
            self.season.thread.last_message.text,
            "[b]ALDP, saison 1 : Essai[/b]\n\n"
            "Ne cherchez pas la bonne réponse, mais celle que les autres vont donner : plus une réponse est partagée, "
            "plus elle rapporte de points. [url=https://example.org/aldp/regles/]Toutes les règles[/url]\n\n"
            "Une description.\n\n"
            "Pour participer, rendez-vous sur la page [url=https://example.org/aldp/]Jouer[/url]. On peut rejoindre la "
            "partie à tout moment, même en cours de saison.\n\n"
            "Au programme : 2 manches de 2 questions, environ 4 jours par manche. La première est prévue le "
            f"{format(self.season.first_round_date, 'l j F')}.",
        )

    def test_round_start(self):
        round = self.launch()
        text = Message.objects.last().text
        self.assertTrue(
            text.startswith(
                "[b]Manche 1 sur 2[/b]\n\nUne introduction.\n\n1. Question 1 ?\n2. Question 2 ?\n\nRépondez"
            )
        )
        self.assertIn(f"jusqu'au {format(round.deadline, 'l j F à H\\hi')}.", text)

    def test_round_summary(self):
        self.play(1, Ann="chat|chat", Bob="chat|chien", Cid="chien|oiseau")
        round = self.launch(2)
        self.answer(round, Ann="chat|", Cid="chien|chien", Gus="chien|chien")
        self.assertEqual(
            self.preview(round),
            "[b]Résultats de la manche 2[/b]\n"
            "[url=https://example.org/aldp/saison-1/manche-2/]Toutes les réponses[/url]\n\n"
            "[b]Participation[/b]\n"
            "Ont joué : Ann, Cid et Gus.\nPremière participation : Gus.\nN'a pas joué : Bob.\n\n"
            "[b]Réponses[/b]\n"
            "1. Question 1 ?\n[b]chien[/b], 2 points : Cid et Gus.\n1 réponse solitaire.\n\n"
            "2. Question 2 ?\n[b]chien[/b], 2 points : Cid et Gus.\n\n"
            "Questions les plus consensuelles : Question 1 ? et Question 2 ?\n\n"
            "[b]Scores de la manche[/b]\n"
            "1. Cid, 4 points\n1. Gus, 4 points\n3. Ann, 1 point\nMoins bons scores : Ann.\n\n"
            "[b]Classement général[/b]\n"
            "1. Cid, 6 points\n2. Gus, 5 points\n3. Ann, 4 points\n4. Bob, 3 points\n"
            "[url=https://example.org/aldp/saison-1/classement/]Classement complet[/url]\n"
            "Plus belle remontée : Cid et Gus (+2 places).\n"
            "Plus grosse chute : Bob (−3 places).",
        )

    def test_round_summary_when_nobody_played(self):
        text = self.preview(self.launch())
        self.assertIn("Personne n'a joué cette manche.", text)
        self.assertNotIn("[b]Réponses[/b]", text)

    def test_what_players_write_is_neutralized(self):
        round = self.launch()
        self.answer(round, Ann="[b]@Bob|[img]http://a.b/c[/img]", Gus="[b]@Bob|x")
        message = Message.objects.create(author=self.boss, thread=self.season.thread, text=self.preview(round))
        self.assertIn("[b](b)＠Bob[/b], 2 points", message.text)
        self.assertEqual(message.parse_anchors(), set())

    def test_season_end(self):
        self.play(1, Ann="chat|chat", Bob="chat|chien", Cid="chien|oiseau")
        round = self.play(2, Ann="chat|chien", Bob="chat|chien", Gus="chat|chien")
        text = texts.season_end(Results(Season.objects.get(pk=self.season.pk)), SITE)
        self.assertEqual(
            text,
            "[b]Fin de la saison 1 : Essai[/b]\n\n"
            "Ann et Bob remportent la saison avec 9 points. Bravo !\n\n"
            "[b]Classement final[/b]\n"
            "1. Ann, 9 points\n1. Bob, 9 points\n3. Cid, 7 points\n3. Gus, 7 points\n"
            "[url=https://example.org/aldp/saison-1/classement/]Classement complet[/url]\n\n"
            "[b]Mentions[/b]\n"
            "Plusieurs manches gagnées : Ann (manches 1 et 2) et Bob (manches 1 et 2).\n"
            "Une manche gagnée : Gus (manche 2).\n"
            "Plus belle remontée : Gus (+1 place).\n"
            "Ont joué toutes les manches : Ann et Bob.\n\n"
            "[b]Réponses les plus partagées[/b]\n"
            "« chat », par 3 joueurs à la manche 2 (Question 1 ?).\n"
            "« chien », par 3 joueurs à la manche 2 (Question 2 ?).\n\n"
            "[b]La saison en chiffres[/b]\n2 manches, 4 joueurs, 12 réponses.\n\n"
            "[b]Résumés[/b]\n"
            f"[url=https://example.org{self.season.rounds.first().summary.get_absolute_url()}]manche 1[/url], "
            f"[url=https://example.org{round.summary.get_absolute_url()}]manche 2[/url].\n\n"
            "Merci pour votre participation, et à la prochaine saison !",
        )

    def test_no_member_word(self):
        # They are called "lexpagiens"
        self.client.force_login(self.boss)
        for name in ("rules", "play", "players", "round_prepare", "seasons"):
            self.assertNotContains(self.client.get(self.url(name)), "membre")


class NotificationsTests(SeasonMixin, TestCase):
    TITLES = {
        "launch": "ALDP : manche 1",
        "reminder": "ALDP : dernières heures",
        "results": "ALDP : résultats",
        "first": "ALDP : jour J",
        "closed": "ALDP : réponses à dépouiller",
        "next": "ALDP : manche suivante",
        "end": "ALDP : fin de la saison",
    }

    def notified(self, name, read=False):
        """
        Return who has this notification, either unread or read.
        """
        notifications = Notification.objects.read() if read else Notification.objects.unread()
        notifications = notifications.filter(app="aldp", title=self.TITLES[name])
        return sorted(notifications.values_list("recipient__username", flat=True))

    def run_task(self, now=None):
        with mock.patch("django.utils.timezone.now", return_value=now or local_now()):
            call_command("aldp_notify", stdout=StringIO())

    def test_players(self):
        round = self.launch()
        self.assertEqual(self.notified("launch"), ["Ann", "Bob", "Cid"])
        self.answer(round, Ann="chat|chien", Bob="chat|")
        self.assertEqual((self.notified("launch"), self.notified("launch", read=True)), (["Cid"], ["Ann", "Bob"]))

        # Last day: only once, and only to those who did not answer every question
        self.run_task(round.deadline - DAY - datetime.timedelta(minutes=1))
        self.assertEqual(self.notified("reminder"), [])
        self.run_task(round.deadline - DAY)
        self.assertEqual(self.notified("reminder"), ["Bob", "Cid"])
        self.assertEqual(self.notified("launch"), [])
        Notification.objects.all().delete()
        self.run_task(round.deadline - DAY / 2)
        self.assertFalse(Notification.objects.exists())

        self.close(round)
        self.count()
        game.publish_round("Un résumé.", self.helper)
        self.assertEqual(self.notified("results"), ["Ann", "Bob", "Cid"])
        round.refresh_from_db()
        notification = Notification.objects.filter(title=self.TITLES["results"]).first()
        self.assertEqual(notification.action, round.summary.get_absolute_url())

    def test_late_round(self):
        # The creator is notified as soon as the round is closed, then every day even if he read the previous one
        round = self.launch()
        for hours, expected in ((0, ["Boss"]), (1, []), (23, []), (24, ["Boss"])):
            with self.subTest(hours=hours):
                self.run_task(round.deadline + datetime.timedelta(hours=hours))
                self.assertEqual(self.notified("closed"), expected)
                Notification.objects.all().mark_read()

        # Never two unread ones
        self.run_task(round.deadline + 2 * DAY)
        self.run_task(round.deadline + 3 * DAY)
        self.assertEqual(self.notified("closed"), ["Boss"])

    def test_what_is_done_by_the_creator_is_read(self):
        self.run_task(local_now() + 7 * DAY)
        self.assertEqual(self.notified("first"), ["Boss"])
        round = self.launch()
        self.assertEqual((self.notified("first"), self.notified("first", read=True)), ([], ["Boss"]))

        self.run_task(round.deadline)
        self.close(round)
        self.count()
        game.publish_round("Un résumé.", self.boss)
        self.assertEqual((self.notified("closed"), self.notified("closed", read=True)), ([], ["Boss"]))
        self.assertEqual(self.notified("next"), ["Boss"])

        self.play(2)
        self.assertEqual((self.notified("next"), self.notified("next", read=True)), ([], ["Boss"]))
        self.assertEqual(self.notified("end"), ["Boss"])
        game.end_season("Fin.", self.boss)
        self.assertEqual((self.notified("end"), self.notified("end", read=True)), ([], ["Boss"]))

    def test_what_is_done_by_someone_else_disappears(self):
        self.play(1)
        self.assertEqual(self.notified("next"), ["Boss"])
        self.prepare(2)
        game.launch_round(2, local_now() + DAY, self.helper, SITE)
        self.assertEqual(self.notified("next") + self.notified("next", read=True), [])

        # Unless it was read
        self.close(self.season.rounds.get(number=2))
        self.run_task()
        Notification.objects.filter(title=self.TITLES["closed"]).mark_read()
        self.count()
        game.publish_round("Un résumé.", self.helper)
        self.assertEqual(self.notified("closed", read=True), ["Boss"])

    def test_first_round(self):
        day = datetime.datetime.combine(self.season.first_round_date, datetime.time())
        self.run_task(day - datetime.timedelta(minutes=1))
        self.assertEqual(self.notified("first"), [])
        self.run_task(day)
        self.assertEqual(self.notified("first"), ["Boss"])
        # Only once
        Notification.objects.all().delete()
        for delay in (DAY / 2, 2 * DAY):
            self.run_task(day + delay)
        self.assertEqual(self.notified("first"), [])

    def test_first_round_already_launched(self):
        self.launch(delay=30 * DAY)
        self.run_task(local_now() + 7 * DAY)
        self.assertEqual(self.notified("first"), [])

    def test_extended_round(self):
        round = self.launch(delay=DAY)
        self.run_task()
        self.assertEqual(self.notified("reminder"), ["Ann", "Bob", "Cid"])
        game.extend_round(round.deadline + 3 * DAY)
        self.assertEqual(self.notified("reminder") + self.notified("reminder", read=True), [])
        self.run_task(round.deadline + 2 * DAY)
        self.assertEqual(self.notified("reminder"), ["Ann", "Bob", "Cid"])

    def test_nothing_to_do(self):
        self.run_task()
        game.end_season("Fin.", self.boss)
        self.run_task()
        self.assertFalse(Notification.objects.filter(app="aldp").exists())

    def test_icon(self):
        self.launch()
        self.assertEqual(Notification.objects.filter(app="aldp").first().icon(), "fa-solid fa-trophy")
