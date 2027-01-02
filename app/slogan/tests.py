from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from notifications.models import Notification
from profile.models import ActiveUser
from slogan.models import Slogan


class SlogansTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_create(self):
        self.client.login(username="user1", password="user1")
        response = self.client.get(reverse("slogan_add"))
        self.assertEqual(response.status_code, 200)

        self.client.post(reverse("slogan_add"), {"slogan": "Hello Lexpage!"})
        with self.assertRaises(Slogan.DoesNotExist):
            Slogan.visible.get(slogan="Hello Lexpage!")
        self.assertEqual(Slogan.objects.last().slogan, "Hello Lexpage!")
        self.assertEqual(str(Slogan.objects.last()), "Hello Lexpage!")

        self.client.logout()

    def test_list(self):
        response = self.client.get(reverse("slogan_list"))
        self.assertEqual(response.status_code, 200)

    def test_random(self):
        Slogan.objects.all().delete()
        Slogan.objects.create(author="auteur", slogan="Masqué")
        for number in range(40):
            Slogan.objects.create(author="auteur", slogan=f"Slogan {number}", is_visible=True)

        # Other slogans each time, without any duplicate nor hidden slogan
        pages = [self.client.get(reverse("slogan_random")).context["slogan_list"] for _ in range(2)]
        pages = [[slogan.slogan for slogan in page] for page in pages]
        self.assertNotEqual(*pages)
        for page in pages:
            self.assertEqual(len(set(page)), 30)
            self.assertNotIn("Masqué", page)

    def test_form_is_for_members(self):
        for name in ("slogan_list", "slogan_random"):
            with self.subTest(name=name):
                action = f'action="{reverse("slogan_add")}"'
                self.client.logout()
                self.assertNotContains(self.client.get(reverse(name)), action)
                self.client.login(username="user1", password="user1")
                self.assertContains(self.client.get(reverse(name)), action)

    def test_header_links_to_the_random_slogans(self):
        response = self.client.get(reverse("homepage"))
        self.assertContains(response, f'<a href="{reverse("slogan_random")}">slogan</a> par <cite>')

    def test_no_slogan(self):
        Slogan.objects.all().delete()
        self.assertEqual(Slogan.visible.get_random(), {"slogan": "aucun", "author": "aucun"})


class SlogansNotificationsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="admin", password="admin")
        self.user = ActiveUser.objects.get(username="admin")
        Notification.objects.all().delete()

        group, _ = Group.objects.get_or_create(name="SloganTeam")
        group.user_set.add(self.user)

    def test_notification_created(self):
        self.assertEqual(Notification.objects.count(), 0)
        slogan = Slogan(author="auteur", slogan="Dura lex sed lex!")
        slogan.save()

        self.assertEqual(Notification.objects.count(), 1)

    def test_notification_shows_pending_slogans(self):
        slogan = Slogan.objects.create(author="auteur", slogan="Dura lex sed lex!")
        response = self.client.get(Notification.objects.get().action)
        self.assertEqual(list(response.context["cl"].result_list), [slogan])

    def test_notification_is_escaped(self):
        Slogan(author="<b>auteur</b>", slogan="<i>Dura lex</i> sed lex!").save()
        self.assertEqual(
            Notification.objects.get().description,
            "Le slogan <em>&lt;i&gt;Dura lex&lt;/i&gt; sed lex!</em> proposé par &lt;b&gt;auteur&lt;/b&gt; "
            "est en attente de validation.",
        )

    def test_notification_read_when_approved(self):
        slogan = Slogan(author="auteur", slogan="Dura lex sed lex!")
        slogan.save()
        self.assertEqual(Notification.objects.count(), 1)

        slogan.is_visible = False
        slogan.save()
        self.assertFalse(Notification.objects.get().is_read)

        slogan.is_visible = True
        slogan.save()
        self.assertTrue(Notification.objects.get().is_read)

    def test_notification_deleted_when_deleted(self):
        slogan = Slogan(author="auteur", slogan="Dura lex sed lex!")
        slogan.save()
        self.assertEqual(Notification.objects.count(), 1)

        slogan.delete()
        self.assertEqual(Notification.objects.count(), 0)
