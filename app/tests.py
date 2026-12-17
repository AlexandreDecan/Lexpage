from blog.models import BlogPost
from board.models import Message, Thread
from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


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
