import datetime
from io import StringIO
from profile.forms import ChangeProfileForm
from profile.models import ActivationKey, Profile, User

from django.conf import settings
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
