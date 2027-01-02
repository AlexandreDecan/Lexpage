from django.contrib import admin
from django.contrib.admin.widgets import AutocompleteSelect
from django.contrib.auth.models import User
from django.forms import ModelChoiceField
from django.test import TestCase
from django.urls import reverse

from blog.models import BlogPost
from board.models import Message, Thread


class ViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_homepage(self):
        response = self.client.get(reverse("homepage"))
        self.assertEqual(response.status_code, 200)

    def test_about(self):
        response = self.client.get(reverse("about"))
        self.assertEqual(response.status_code, 200)

    def test_no_blogpost(self):
        # Remove existing blog posts
        BlogPost.objects.all().delete()

        response = self.client.get(reverse("homepage"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["post_list"]), 0)

    def test_no_thread(self):
        # Remove existing threads
        Thread.objects.all().delete()

        response = self.client.get(reverse("homepage"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["threads"].object_list), 0)

    def test_recent_thread(self):
        # Remove existing threads
        Thread.objects.all().delete()
        thread = Thread(title="Test thread", slug="test-thread")
        thread.save()
        Message(author=User.objects.get(username="user1"), thread=thread, text="foo").save()

        response = self.client.get(reverse("homepage"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["threads"].object_list), 1)


class AdminTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="admin", password="admin")

    def test_changelist_search(self):
        # Every model admin can be searched, which requires valid search_fields (not a misspelled attribute)
        for model, model_admin in admin.site._registry.items():
            with self.subTest(model=model._meta.label):
                url = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
                response = self.client.get(url, {"q": "test"})
                self.assertEqual(response.status_code, 200)
                self.assertFalse(hasattr(model_admin, "search_field"), "search_field instead of search_fields")

    def test_change_forms_do_not_list_every_related_object(self):
        # A plain select contains every member, thread, message... and takes seconds to load
        for model in admin.site._registry:
            obj = model._default_manager.first()
            if obj is None:
                continue
            with self.subTest(model=model._meta.label):
                url = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_change", args=[obj.pk])
                response = self.client.get(url)
                self.assertContains(response, "Administration de")
                for name, field in response.context["adminform"].form.fields.items():
                    if type(field) is ModelChoiceField:
                        self.assertIsInstance(field.widget.widget, AutocompleteSelect, name)


class LoginRequiredTests(TestCase):
    fixtures = ["devel"]

    # (URL name, URL arguments), with existing and missing objects alike
    PROTECTED_URLS = [
        ("aldp_season_create", {}),
        ("aldp_players", {}),
        ("aldp_guest_link", {"pk": 1}),
        ("aldp_round_prepare", {}),
        ("aldp_round_prepare", {"number": 1}),
        ("aldp_round_end", {}),
        ("aldp_round_count", {"question": 1}),
        ("aldp_round_publish", {}),
        ("aldp_season_end", {}),
        ("blog_draft_list", {}),
        ("blog_draft_create", {}),
        ("blog_draft_edit", {"pk": 1}),
        ("blog_pending_list", {}),
        ("blog_pending_edit", {"pk": 1}),
        ("blog_post_edit", {"pk": 1}),
        ("blog_quickshare_create", {}),
        ("board_create", {}),
        ("board_create_for_post", {"post": 1}),
        ("board_create_for_post", {"post": 999}),
        ("board_followed", {}),
        ("board_followed_unread", {}),
        ("board_thread_show_unread", {"thread": 1}),
        ("board_thread_reply", {"thread": 1}),
        ("board_thread_reply", {"thread": 999}),
        ("board_thread_mark_read", {"thread": 1}),
        ("board_thread_mark_unread", {"thread": 1}),
        ("board_thread_delete", {"thread": 1}),
        ("board_message_edit", {"message": 1}),
        ("board_message_edit", {"message": 999}),
        ("board_message_moderate", {"message": 1}),
        ("board_message_mark_unread", {"message": 1}),
        ("board_message_delete", {"message": 1}),
        ("messaging_inbox", {}),
        ("messaging_archived", {}),
        ("messaging_create", {}),
        ("messaging_create", {"username": "user1"}),
        ("messaging_show", {"thread": 1}),
        ("messaging_show", {"thread": 999}),
        ("messaging_reply", {"thread": 1}),
        ("messaging_mark_read", {"thread": 1}),
        ("notification_show", {"pk": 1}),
        ("profile_edit", {}),
        ("slogan_add", {}),
        ("markup_preview", {"markup": "bbcode"}),
    ]

    def test_anonymous_is_redirected_to_login(self):
        for name, kwargs in self.PROTECTED_URLS:
            url = reverse(name, kwargs=kwargs)
            for method in ("get", "post"):
                with self.subTest(name=name, kwargs=kwargs, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertRedirects(response, f"{reverse('auth_login')}?next={url}", fetch_redirect_response=False)
