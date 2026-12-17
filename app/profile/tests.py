import datetime
from io import StringIO
from pathlib import Path
from profile.forms import ChangeProfileForm
from profile.models import ActivationKey, Profile, User
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone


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
        self.assertRegex(key.key, r"^[0-9a-f]{40}$")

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

    def test_register_activate(self):
        response = self.client.post(reverse("registration_activate"), {"key": "error"})
        self.assertRedirects(response, reverse("registration_activation_failed"), target_status_code=200)

        # Create a valid key
        new_user, new_key = ActivationKey.objects.create_inactive_user("new_user", "new_email", "new_password")
        response = self.client.post(reverse("registration_activate"), {"key": new_key.key})
        self.assertRedirects(response, reverse("registration_activation_complete"), target_status_code=200)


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


class HttpsAvatarsCommandTests(TestCase):
    def make_profile(self, username, avatar):
        user = User.objects.create_user(username, f"{username}@example.com", "password")
        Profile.objects.filter(user=user).update(avatar=avatar)
        return user

    def avatar(self, user):
        return Profile.objects.get(user=user).avatar

    def run_command(self, *args):
        out = StringIO()
        call_command("https_avatars", *args, stdout=out)
        return out.getvalue()

    @override_settings(SITE_DOMAIN="www.example.org", ALLOWED_HOSTS=["www.example.org", "example.org", "*"])
    def test_rewrites_only_avatars_of_the_site(self):
        own = self.make_profile("own", "http://www.example.org/static/images/avatars/own.upload")
        bare = self.make_profile("bare", "HTTP://Example.ORG/static/images/avatars/bare.upload?x=1#top")
        explicit_port = self.make_profile("port", "http://example.org:80/a.png")
        other_port = self.make_profile("otherport", "http://example.org:8080/a.png")
        external = self.make_profile("external", "http://www.avatarsdb.com/a.png")
        lookalike = self.make_profile("lookalike", "http://example.org.evil.test/a.png")
        credentials = self.make_profile("credentials", "http://www.example.org@evil.test/a.png")
        https = self.make_profile("https", "https://www.example.org/static/images/avatars/https.upload")
        empty = self.make_profile("empty", "")

        output = self.run_command()

        self.assertIn("3 avatar(s) en http:// réécrits en https://.", output)
        self.assertEqual(self.avatar(own), "https://www.example.org/static/images/avatars/own.upload")
        self.assertEqual(self.avatar(bare), "https://example.org/static/images/avatars/bare.upload?x=1#top")
        self.assertEqual(self.avatar(explicit_port), "https://example.org/a.png")
        self.assertEqual(self.avatar(other_port), "http://example.org:8080/a.png")
        self.assertEqual(self.avatar(external), "http://www.avatarsdb.com/a.png")
        self.assertEqual(self.avatar(lookalike), "http://example.org.evil.test/a.png")
        self.assertEqual(self.avatar(credentials), "http://www.example.org@evil.test/a.png")
        self.assertEqual(self.avatar(https), "https://www.example.org/static/images/avatars/https.upload")
        self.assertEqual(self.avatar(empty), "")

    @override_settings(SITE_DOMAIN="www.example.org", ALLOWED_HOSTS=["www.example.org"])
    def test_dry_run_changes_nothing_and_shows_examples(self):
        users = [self.make_profile(f"user{i}", f"http://www.example.org/a/{i}.upload") for i in range(7)]

        output = self.run_command("--dry-run")

        self.assertIn("7 avatar(s) en http:// à réécrire en https://.", output)
        self.assertIn("http://www.example.org/a/0.upload -> https://www.example.org/a/0.upload", output)
        self.assertIn("et 2 autre(s)", output)
        self.assertIn("rien n'a été modifié", output)
        for i, user in enumerate(users):
            self.assertEqual(self.avatar(user), f"http://www.example.org/a/{i}.upload")

    @override_settings(SITE_DOMAIN="www.example.org", ALLOWED_HOSTS=["www.example.org"])
    def test_is_idempotent(self):
        user = self.make_profile("user", "http://www.example.org/a.upload")
        self.run_command()
        self.assertEqual(self.avatar(user), "https://www.example.org/a.upload")
        self.assertIn("0 avatar(s) en http:// réécrits", self.run_command())
        self.assertEqual(self.avatar(user), "https://www.example.org/a.upload")

    @override_settings(SITE_DOMAIN="www.example.org", ALLOWED_HOSTS=["www.example.org", ".lexpage.test"])
    def test_domain_option_and_leading_dot_hosts(self):
        old_site = self.make_profile("oldsite", "http://old.example.net/a.png")
        dotted = self.make_profile("dotted", "http://lexpage.test/a.png")
        external = self.make_profile("external", "http://elsewhere.test/a.png")

        self.run_command("--domain", "old.example.net", "--domain", "OTHER.example.net")

        self.assertEqual(self.avatar(old_site), "https://old.example.net/a.png")
        self.assertEqual(self.avatar(dotted), "https://lexpage.test/a.png")
        self.assertEqual(self.avatar(external), "http://elsewhere.test/a.png")

    @override_settings(SITE_DOMAIN="example.org", ALLOWED_HOSTS=["example.org"])
    def test_url_that_would_become_too_long_is_skipped(self):
        max_length = Profile._meta.get_field("avatar").max_length
        prefix = "http://example.org/"
        url = prefix + "a" * (max_length - len(prefix))
        self.assertEqual(len(url), max_length)
        user = self.make_profile("long", url)

        output = self.run_command()

        self.assertIn("1 avatar(s) ignoré(s)", output)
        self.assertEqual(self.avatar(user), url)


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


class BirthdayTests(TestCase):
    def age_at(self, today, birthdate):
        profile = Profile(birthdate=birthdate)
        with patch("profile.models.today", return_value=today):
            return profile.get_birthdate(), profile.get_birthday_age()

    def test_yesterday_today_tomorrow(self):
        birthdate = datetime.date(1981, 12, 16)
        self.assertEqual(self.age_at(datetime.date(2026, 12, 15), birthdate), (datetime.date(2026, 12, 16), 45))
        self.assertEqual(self.age_at(datetime.date(2026, 12, 16), birthdate), (datetime.date(2026, 12, 16), 45))
        self.assertEqual(self.age_at(datetime.date(2026, 12, 17), birthdate), (datetime.date(2026, 12, 16), 45))

    def test_around_new_year(self):
        # Tomorrow is next year's birthday
        self.assertEqual(
            self.age_at(datetime.date(2026, 12, 31), datetime.date(1981, 1, 1)),
            (datetime.date(2027, 1, 1), 46),
        )
        # Yesterday was last year's birthday
        self.assertEqual(
            self.age_at(datetime.date(2027, 1, 1), datetime.date(1981, 12, 31)),
            (datetime.date(2026, 12, 31), 45),
        )

    def test_leap_day(self):
        self.assertEqual(
            self.age_at(datetime.date(2028, 3, 1), datetime.date(2000, 2, 29)),
            (datetime.date(2028, 2, 29), 28),
        )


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
                self.assertRedirects(response, reverse("profile_edit"))
                self.assertEqual(Path(static_root, "images", "avatars", "user1.upload").read_bytes(), b"image content")
        self.assertEqual(
            Profile.objects.get(user__username="user1").avatar,
            "http://example.org/static/images/avatars/user1.upload",
        )
