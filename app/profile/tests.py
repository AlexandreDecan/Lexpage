import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from profile.email_change import EXPIRATION_DAYS, make_token
from profile.forms import ChangeProfileForm
from profile.models import ActivationKey, Profile, User
from profile.templatetags.birthday import birthdays, registration_anniversaries


def user1_login():
    def decorator(fct):
        def wrapper(_self, *args, **kwargs):
            _self.client.login(username="user1", password="user1")
            fct(_self, *args, **kwargs)

        return wrapper

    return decorator


class AuthViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def login(self):
        self.client.login(username="user1", password="user1")

    def test_login(self):
        response = self.client.get(reverse("auth_login"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse("auth_login"), {"username": "user1", "password": "user1"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("_auth_user_id", self.client.session)

    def test_last_visit(self):
        """The date of the last visit is always updated by the pages, but not by the redirection after the login."""
        profiles = Profile.objects.filter(user__username="user1")
        profiles.update(last_visit=None)
        self.client.get(reverse("homepage"))
        response = self.client.post(reverse("auth_login"), {"username": "user1", "password": "user1"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(profiles.get().last_visit)

        # Session opened when the site still had an incognito mode
        session = self.client.session
        session["incognito"] = True
        session.save()
        self.client.get(reverse("homepage"))
        self.assertIsNotNone(profiles.get().last_visit)

    def test_logout(self):
        self.login()
        response = self.client.post(reverse("auth_logout"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_rejects_get(self):
        self.login()
        response = self.client.get(reverse("auth_logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_change_password(self):
        response = self.client.get(reverse("auth_password_change"), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_reset_password(self):
        response = self.client.get(reverse("auth_password_reset"), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_login_case_insensitive(self):
        response = self.client.get(reverse("auth_login"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse("auth_login"), {"username": "User1", "password": "user1"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("_auth_user_id", self.client.session)

    def test_login_password_case_insensitive(self):
        response = self.client.get(reverse("auth_login"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse("auth_login"), {"username": "user1", "password": "User1"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_nonexistent_user(self):
        response = self.client.get(reverse("auth_login"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse("auth_login"), {"username": "user2", "password": "user2"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)


class RegisterViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_register(self):
        response = self.client.get(reverse("registration_register"))
        self.assertEqual(response.status_code, 200)

    def test_register_complete(self):
        response = self.client.get(reverse("registration_activation_complete"))
        self.assertEqual(response.status_code, 200)

    def test_register_failed(self):
        response = self.client.get(reverse("registration_activation_failed"))
        self.assertEqual(response.status_code, 200)

    def test_create_inactive_user(self):
        user, key = ActivationKey.objects.create_inactive_user("newbie", "newbie@example.com", "password-123")
        user.refresh_from_db()
        self.assertEqual((user.username, user.email), ("newbie", "newbie@example.com"))
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password("password-123"))
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertEqual(key.user, user)
        self.assertRegex(key.key, r"^[0-9]{6}$")

    @patch("django_recaptcha.fields.ReCaptchaField.validate", return_value=None)
    def test_register_post(self, _validate):
        form = {
            "username": "newbie",
            "email": "newbie@example.com",
            "password1": "password-123",
            "password2": "password-123",
            "g-recaptcha-response": "PASSED",
        }
        response = self.client.post(reverse("registration_register"), form)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "profile/registration_complete.html")
        user = User.objects.get(username="newbie")
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, "newbie@example.com")
        self.assertTrue(user.check_password("password-123"))
        self.assertEqual(response.context["user"], user)
        self.assertEqual(response.context["activation_key"], ActivationKey.objects.get(user=user).key)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["newbie@example.com"])
        self.assertIn(reverse("registration_activate") + "?username=newbie ", mail.outbox[0].body)

    def test_register_activate(self):
        # Create a valid key
        new_user, new_key = ActivationKey.objects.create_inactive_user("new_user", "new_email", "new_password")
        url = reverse("registration_activate")
        self.assertContains(self.client.get(url, {"username": "new_user"}), 'value="new_user"')

        for username, key in (("new_user", "error"), ("user1", new_key.key), ("nobody", new_key.key)):
            with self.subTest(username=username, key=key):
                response = self.client.post(url, {"username": username, "key": key})
                self.assertRedirects(response, reverse("registration_activation_failed"), target_status_code=200)
        new_user.refresh_from_db()
        self.assertFalse(new_user.is_active)

        response = self.client.post(url, {"username": "New_User", "key": new_key.key})
        self.assertRedirects(response, reverse("registration_activation_complete"), target_status_code=200)
        new_user.refresh_from_db()
        self.assertTrue(new_user.is_active)

    def test_activation_attempts_are_limited(self):
        user, key = ActivationKey.objects.create_inactive_user("new_user", "new@example.com", "new_password")
        # Another process may clear the shared cache during the test
        with override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}):
            for _ in range(ActivationKey.MAX_ATTEMPTS):
                self.assertFalse(ActivationKey.objects.activate_user("new_user", "error"))
            self.assertFalse(ActivationKey.objects.activate_user("new_user", key.key))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        # An administrator can still activate the account
        self.assertEqual(key.activate(), user)


class CleanCommandTests(TestCase):
    def test_clean_deletes_expired_keys_and_keeps_valid_ones(self):
        expired_user, expired_key = ActivationKey.objects.create_inactive_user("expired", "e@example.com", "password")
        valid_user, valid_key = ActivationKey.objects.create_inactive_user("valid", "v@example.com", "password")
        too_old = timezone.now() - datetime.timedelta(days=settings.ACCOUNT_ACTIVATION_DAYS + 1)
        User.objects.filter(pk=expired_user.pk).update(date_joined=too_old)

        call_command("clean", stdout=StringIO())

        self.assertFalse(ActivationKey.objects.filter(pk=expired_key.pk).exists())
        self.assertFalse(User.objects.filter(pk=expired_user.pk).exists())
        self.assertTrue(ActivationKey.objects.filter(pk=valid_key.pk).exists())
        self.assertTrue(User.objects.filter(pk=valid_user.pk).exists())


class ProfileViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")

    def test_list(self):
        response = self.client.get(reverse("profile_list"))
        self.assertEqual(response.status_code, 200)

    def test_show(self):
        response = self.client.get(reverse("profile_show", kwargs={"username": "user1"}))
        self.assertEqual(response.status_code, 200)

    def test_edit(self):
        response = self.client.get(reverse("profile_edit"))
        self.assertEqual(response.status_code, 200)

        profile = Profile.objects.get(user__username="user1")

        form = {
            "first_name": profile.user.first_name,
            "last_name": profile.user.last_name,
            "email": "test@test.test",
            "gender": Profile.GENDER_CHOICES[0][0],
            "country": Profile.COUNTRY_CHOICES[0][0],
            "city": "hello",
            "website_name": "Lexpage",
            "website_url": "http://www.lexpage.net",
            "birthdate": "01/01/1970",
        }
        response = self.client.post(reverse("profile_edit"), form)
        self.assertRedirects(response, reverse("profile_edit"))

        profile.refresh_from_db()
        # Check only some field.
        self.assertEqual(profile.city, "hello")
        self.assertEqual(profile.website_name, "Lexpage")

    def test_edit_initial(self):
        user = User.objects.get(username="user1")
        user.first_name, user.last_name, user.email = "Prénom", "Nom", "user1@example.com"
        user.save()
        profile = Profile.objects.get(user=user)
        profile.city, profile.country, profile.birthdate = "Mons", 28, datetime.date(1980, 5, 6)
        profile.save()

        initial = self.client.get(reverse("profile_edit")).context["form"].initial
        self.assertEqual(
            initial,
            {
                "first_name": "Prénom",
                "last_name": "Nom",
                "email": "user1@example.com",
                "gender": profile.gender,
                "birthdate": datetime.date(1980, 5, 6),
                "country": 28,
                "city": "Mons",
                "website_name": profile.website_name,
                "website_url": profile.website_url,
                "theme": profile.theme,
                "avatar": profile.avatar,
            },
        )


class EmailChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("member", "old@example.com", "password-123")
        self.client.force_login(self.user)

    def request_change(self, email="new@example.com"):
        return self.client.post(reverse("profile_edit"), {"email": email, "city": "Mons"}, follow=True)

    def confirm(self, url, password="password-123"):
        return self.client.post(url, {"password": password})

    def url(self, email="new@example.com"):
        return reverse("profile_email_confirm", kwargs={"token": make_token(self.user, email)})

    def assertEmail(self, email):
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, email)

    def assertInvalidLink(self, url):
        self.assertFalse(self.client.get(url).context["validlink"])
        self.assertFalse(self.confirm(url).context["validlink"])

    def test_change_is_applied_once_confirmed(self):
        response = self.request_change()
        self.assertContains(response, "Un lien de confirmation a été envoyé à new@example.com")
        self.assertEmail("old@example.com")
        self.assertEqual(self.user.profile.city, "Mons")

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["new@example.com"])
        prefix = f"{settings.SITE_SCHEME}://{settings.SITE_DOMAIN}"
        (url,) = [line for line in mail.outbox[0].body.splitlines() if line.startswith(prefix)]
        url = url.removeprefix(prefix)

        self.client.logout()
        self.assertContains(self.client.get(url), "new@example.com")
        self.assertEmail("old@example.com")
        self.assertRedirects(self.confirm(url), reverse("homepage"))
        self.assertEmail("new@example.com")
        self.assertInvalidLink(url)

    def test_unchanged_address_sends_nothing(self):
        # Even if it is shared with another account
        User.objects.create_user("other", "old@example.com", "password-123")
        self.assertRedirects(self.request_change("old@example.com"), reverse("profile_edit"))
        self.assertEqual(mail.outbox, [])

    def test_wrong_password(self):
        response = self.confirm(self.url(), "wrong")
        self.assertFormError(response.context["form"], "password", "Le mot de passe est incorrect.")
        self.assertEmail("old@example.com")

    def test_used_address(self):
        url = self.url()
        User.objects.create_user("other", "New@example.com", "password-123")
        error = "Cette adresse e-mail est déjà utilisée."
        self.assertFormError(self.request_change().context["form"], "email", error)
        self.assertEqual(mail.outbox, [])
        self.assertFormError(self.confirm(url).context["form"], None, error)
        self.assertEmail("old@example.com")

    def test_invalid_links(self):
        self.assertInvalidLink(reverse("profile_email_confirm", kwargs={"token": "error"}))

        too_old = datetime.datetime.now().timestamp() - (EXPIRATION_DAYS * 86400 + 60)
        with patch("django.core.signing.time.time", return_value=too_old):
            url = self.url()
        self.assertInvalidLink(url)

        url = self.url()
        self.user.set_password("password-456")
        self.user.save()
        self.assertInvalidLink(url)

        url = self.url()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertInvalidLink(url)
        self.assertEmail("old@example.com")


class AvatarValidationTests(TestCase):
    def form(self, avatar, files=None):
        data = {"email": "test@test.test", "avatar": avatar}
        return ChangeProfileForm(data, files)

    @override_settings(SITE_SCHEME="https")
    def test_https_only_in_production(self):
        form = self.form("http://example.org/avatar.png")
        self.assertFalse(form.is_valid())
        self.assertIn("avatar", form.errors)
        self.assertIn("https://", form.errors["avatar"][0])

        form = self.form("https://example.org/avatar.png")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["avatar"], "https://example.org/avatar.png")

    @override_settings(SITE_SCHEME="https")
    def test_other_schemes_rejected_in_production(self):
        self.assertFalse(self.form("ftp://example.org/avatar.png").is_valid())

    @override_settings(SITE_SCHEME="https")
    def test_scheme_is_assumed_https_when_missing(self):
        form = self.form("example.org/avatar.png")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["avatar"], "https://example.org/avatar.png")

    @override_settings(SITE_SCHEME="https")
    def test_empty_avatar_accepted(self):
        self.assertTrue(self.form("").is_valid())

    @override_settings(SITE_SCHEME="https")
    def test_old_http_avatar_does_not_block_an_upload(self):
        upload = SimpleUploadedFile("avatar.png", b"x", content_type="image/png")
        form = self.form("http://example.org/old.png", {"avatar_file": upload})
        self.assertTrue(form.is_valid(), form.errors)

    @override_settings(SITE_SCHEME="http")
    def test_http_and_https_accepted_in_development(self):
        for url in ("http://localhost:8000/static/images/avatars/user1.upload", "https://example.org/avatar.png"):
            form = self.form(url)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["avatar"], url)

    @override_settings(SITE_SCHEME="http")
    def test_other_schemes_rejected_in_development(self):
        self.assertFalse(self.form("ftp://example.org/avatar.png").is_valid())

    def test_model_field_is_independent_of_site_scheme(self):
        self.assertEqual(
            [type(v).__name__ for v in Profile._meta.get_field("avatar").validators],
            ["URLValidator", "MaxLengthValidator"],
        )


class AutocompleteTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        for username in ("user2", "user3"):
            User.objects.create_user(username=username, email=f"{username}@example.com", password="top_secret")

    def test_403_without_login(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "adm"}, format="json")
        self.assertEqual(response.status_code, 403)

    @user1_login()
    def test_partial_anchor(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "adm"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "adm", "suggestions": ["admin"]}, response.data)

    @user1_login()
    def test_partial_anchor_and_multiple_answers(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "use"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "use", "suggestions": ["user1", "user2", "user3"]}, response.data)

    @user1_login()
    def test_full_anchor(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "user2"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "user2", "suggestions": ["user2"]}, response.data)

    @user1_login()
    def test_small_anchor(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "u"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "u", "suggestions": []}, response.data)

    @user1_login()
    def test_no_user_anchor(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "youpla"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "youpla", "suggestions": []}, response.data)

    @user1_login()
    def test_no_query(self):
        response = self.client.get(reverse("profile_api_list"), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": None, "suggestions": []}, response.data)

    @user1_login()
    def test_partial_anchor_with_at(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "@adm", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "@adm", "suggestions": ["@admin"]}, response.data)

    @user1_login()
    def test_partial_anchor_with_at_and_multiple_responses(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "@use", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "@use", "suggestions": ["@user1", "@user2", "@user3"]}, response.data)

    @user1_login()
    def test_full_anchor_with_at(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "@user2", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "@user2", "suggestions": ["@user2"]}, response.data)

    @user1_login()
    def test_small_anchor_with_at(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "@u", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "@u", "suggestions": []}, response.data)

    @user1_login()
    def test_no_user_anchor_with_at(self):
        response = self.client.get(reverse("profile_api_list"), {"query": "@youpla", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "@youpla", "suggestions": []}, response.data)

    @user1_login()
    def test_no_query_with_at(self):
        response = self.client.get(reverse("profile_api_list"), {"prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": None, "suggestions": []}, response.data)

    @user1_login()
    def test_query_not_starting_with_prefix(self):
        """If a query does not start with the prefix, we should return 400 (bad request)"""
        response = self.client.get(reverse("profile_api_list"), {"query": "user1", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_403_even_when_query_not_starting_with_prefix(self):
        """Unauthenticated queries should return 403, even without the prefix."""
        response = self.client.get(reverse("profile_api_list"), {"query": "user1", "prefix": "@"}, format="json")
        self.assertEqual(response.status_code, 403)


@override_settings(SITE_NAME="Lexpage", SITE_BIRTHDATE=datetime.date(1996, 4, 21))
class BirthdayTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Profile.objects.update(birthdate=None)

    def birthdays_at(self, today, with_members=True):
        with patch("profile.templatetags.birthday.current_date", return_value=today):
            return [(b["name"], b["age"], b["days"]) for b in birthdays(with_members)]

    def set_birthdate(self, *date):
        Profile.objects.filter(user__username="user1").update(birthdate=datetime.date(*date))

    def test_yesterday_today_tomorrow(self):
        self.set_birthdate(1981, 12, 16)
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 14)), [])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 15)), [("user1", 45, 1)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 16)), [("user1", 45, 0)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 17)), [("user1", 45, -1)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 18)), [])

    def test_around_new_year(self):
        # Tomorrow is next year's birthday
        self.set_birthdate(1981, 1, 1)
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 31)), [("user1", 46, 1)])
        # Yesterday was last year's birthday
        self.set_birthdate(1981, 12, 31)
        self.assertEqual(self.birthdays_at(datetime.date(2027, 1, 1)), [("user1", 45, -1)])

    def test_leap_day(self):
        self.set_birthdate(2000, 2, 29)
        self.assertEqual(self.birthdays_at(datetime.date(2028, 3, 1)), [("user1", 28, -1)])

    def test_site(self):
        self.set_birthdate(1985, 4, 21)
        self.assertEqual(self.birthdays_at(datetime.date(2027, 4, 20)), [("Lexpage", 31, 1), ("user1", 42, 1)])
        self.assertEqual(self.birthdays_at(datetime.date(2027, 4, 21), with_members=False), [("Lexpage", 31, 0)])

    def test_sidebar(self):
        self.set_birthdate(1985, 4, 21)
        for day, site, member in (
            (20, "fêtera ses 31&nbsp;ans demain", "fêtera ses 42&nbsp;ans demain"),
            (21, "fête ses 31&nbsp;ans aujourd'hui", "fête ses 42&nbsp;ans aujourd'hui"),
            (22, "a fêté ses 31&nbsp;ans hier", "a fêté ses 42&nbsp;ans hier"),
        ):
            with (
                self.subTest(day=day),
                patch("profile.templatetags.birthday.current_date", return_value=datetime.date(2027, 4, day)),
            ):
                self.client.logout()
                response = self.client.get(reverse("homepage"))
                self.assertContains(response, site)
                self.assertNotContains(response, member)  # The birthdates are only visible by the members
                self.client.login(username="user1", password="user1")
                response = self.client.get(reverse("homepage"))
                self.assertContains(response, site)
                self.assertContains(response, member)


@override_settings(SITE_NAME="Lexpage")
class RegistrationAnniversaryTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        User.objects.filter(username="user1").update(date_joined=datetime.datetime(2015, 3, 11, 23, 30))
        User.objects.exclude(username="user1").update(date_joined=datetime.datetime(2015, 3, 12))

    def anniversaries_at(self, today, last_visit):
        Profile.objects.filter(user__username="user1").update(last_visit=last_visit)
        with patch("profile.templatetags.birthday.current_date", return_value=today):
            return [(user.username, years) for user, years in registration_anniversaries()]

    def test_every_five_years(self):
        for year, expected in ((2015, []), (2016, []), (2020, [("user1", 5)]), (2026, []), (2030, [("user1", 15)])):
            with self.subTest(year=year):
                today = datetime.date(year, 3, 11)
                self.assertEqual(self.anniversaries_at(today, datetime.datetime(year, 3, 1)), expected)

    def test_only_this_day(self):
        for day in (10, 13):
            with self.subTest(day=day):
                last_visit = datetime.datetime(2030, 3, 1)
                self.assertEqual(self.anniversaries_at(datetime.date(2030, 3, day), last_visit), [])

    def test_only_active_users(self):
        today = datetime.date(2030, 3, 11)
        self.assertEqual(self.anniversaries_at(today, datetime.datetime(2029, 3, 11, 0, 0)), [("user1", 15)])
        self.assertEqual(self.anniversaries_at(today, datetime.datetime(2029, 3, 10, 23, 59)), [])
        self.assertEqual(self.anniversaries_at(today, None), [])

    def test_sidebar_is_public(self):
        Profile.objects.filter(user__username="user1").update(last_visit=datetime.datetime(2030, 3, 1))
        with patch("profile.templatetags.birthday.current_date", return_value=datetime.date(2030, 3, 11)):
            response = self.client.get(reverse("homepage"))
        url = reverse("profile_show", args=["user1"])
        self.assertContains(
            response, f'<li><a href="{url}">user1</a>\u00a0: 15\u00a0ans sur Lexpage\u00a0!</li>', html=True
        )


class ThemeAdminTests(TestCase):
    fixtures = ["devel"]

    # (changelist, path from its model to the user, path from its model to the theme)
    CHANGELISTS = [
        ("admin:auth_user_changelist", "username", "profile__theme"),
        ("admin:profile_profile_changelist", "user__username", "theme"),
    ]

    def setUp(self):
        self.client.login(username="admin", password="admin")
        Profile.objects.update(theme="")
        Profile.objects.filter(user__username="user1").update(theme="style_halloween")
        Profile.objects.filter(user__username="admin").update(theme="style_nowel")

    def test_theme_in_user_list(self):
        response = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(response, '<td class="field-theme">Halloween</td>', count=1, html=True)
        self.assertContains(response, '<td class="field-theme">Nowel</td>', count=1, html=True)

    def test_user_without_profile(self):
        Profile.objects.filter(user__username="user1").delete()
        response = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertEqual(response.status_code, 200)

    def test_filter(self):
        for name, username, theme in self.CHANGELISTS:
            with self.subTest(changelist=name):
                response = self.client.get(reverse(name), {f"{theme}__exact": "style_halloween"})
                results = response.context["cl"].queryset
                self.assertEqual(list(results.values_list(username, flat=True)), ["user1"])

    def test_reset_theme(self):
        for name, username, theme in self.CHANGELISTS:
            with self.subTest(changelist=name):
                Profile.objects.filter(user__username="user1").update(theme="style_halloween")
                url = f"{reverse(name)}?{theme}__exact=style_halloween"
                pk = self.client.get(url).context["cl"].queryset.get(**{username: "user1"}).pk
                response = self.client.post(url, {"action": "reset_theme", "_selected_action": [pk]}, follow=True)
                self.assertContains(response, "Thème réinitialisé pour 1")
                self.assertEqual(Profile.objects.get(user__username="user1").theme, "")
                # The other users keep their theme
                self.assertEqual(Profile.objects.get(user__username="admin").theme, "style_nowel")


class UserAdminTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="admin", password="admin")

    def test_create_user(self):
        url = reverse("admin:auth_user_add")
        self.assertEqual(self.client.get(url).context["inline_admin_formsets"], [])
        password = "Un-mot-de-passe-1"
        data = {"username": "nouveau", "usable_password": "true", "password1": password, "password2": password}
        response = self.client.post(url, data)
        user = User.objects.get(username="nouveau")
        # The profile is available on the next page
        self.assertRedirects(response, reverse("admin:auth_user_change", args=[user.pk]))
        response = self.client.get(response.url)
        self.assertEqual(response.context["inline_admin_formsets"][0].formset.queryset.get(), user.profile)


class ActivationKeyAdminTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.admin = User.objects.get(username="admin")
        self.client.login(username="admin", password="admin")
        # The key remains when the account is activated from the page of the user
        self.active, self.active_key = ActivationKey.objects.create_inactive_user("active", "a@example.com", "x")
        self.inactive, self.inactive_key = ActivationKey.objects.create_inactive_user("inactive", "i@example.com", "x")
        too_old = timezone.now() - datetime.timedelta(days=settings.ACCOUNT_ACTIVATION_DAYS + 1)
        users = User.objects.filter(pk__in=[self.active.pk, self.inactive.pk])
        users.update(date_joined=too_old)
        users.filter(pk=self.active.pk).update(is_active=True)

    def run_action(self, action):
        data = {"action": action, "_selected_action": [self.active_key.pk, self.inactive_key.pk]}
        return self.client.post(reverse("admin:profile_activationkey_changelist"), data, follow=True)

    def test_expired_keys_are_reported(self):
        User.objects.filter(pk=self.active.pk).update(date_joined=timezone.now())
        for action, message in (
            ("resend_activation_email", "E-mail envoyé à 1 membre(s)."),
            ("activate_users", "1 compte(s) activé(s)."),
        ):
            with self.subTest(action=action):
                response = self.run_action(action)
                self.assertEqual(
                    [str(m) for m in response.context["messages"]], ["1 clé(s) expirée(s) ignorée(s).", message]
                )
        self.assertEqual([email.to for email in mail.outbox], [["a@example.com"]])
        self.inactive.refresh_from_db()
        self.assertFalse(self.inactive.is_active)

    def test_active_users_are_kept(self):
        for action in ("clean", "revoke"):
            with self.subTest(action=action), transaction.atomic():
                self.run_action(action)
                self.assertTrue(User.objects.filter(pk=self.active.pk).exists())
                self.assertFalse(User.objects.filter(pk=self.inactive.pk).exists())
                transaction.set_rollback(True)

    def test_actions_require_permission(self):
        User.objects.filter(pk=self.admin.pk).update(is_superuser=False)
        self.admin.user_permissions.set(Permission.objects.filter(codename="view_activationkey"))
        response = self.client.get(reverse("admin:profile_activationkey_changelist"))
        self.assertIsNone(response.context["action_form"])
        self.run_action("revoke")
        self.assertTrue(User.objects.filter(pk=self.inactive.pk).exists())


class AvatarUploadTests(TestCase):
    fixtures = ["devel"]

    def test_upload(self):
        self.client.login(username="user1", password="user1")
        with TemporaryDirectory() as static_root:
            Path(static_root, "images", "avatars").mkdir(parents=True)
            with override_settings(STATIC_ROOT=static_root, SITE_SCHEME="http", SITE_DOMAIN="example.org"):
                upload = SimpleUploadedFile("avatar.png", b"image content", content_type="image/png")
                response = self.client.post(
                    reverse("profile_edit"), {"email": "user1@example.org", "avatar_file": upload}
                )
                self.assertRedirects(response, reverse("profile_edit"), fetch_redirect_response=False)
                self.assertEqual(Path(static_root, "images", "avatars", "user1.upload").read_bytes(), b"image content")
        self.assertEqual(
            Profile.objects.get(user__username="user1").avatar,
            "http://example.org/static/images/avatars/user1.upload",
        )
