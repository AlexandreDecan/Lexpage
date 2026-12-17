from datetime import datetime, timedelta
from profile.models import ActiveUser
from unittest import mock

from blog.forms import StaffCreatePostForm, UserCreatePostForm
from blog.models import BlogPost
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from notifications.models import Notification


class PostsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")
        self.posts = BlogPost.objects.published()

    def test_list(self):
        response = self.client.get(reverse("blog_archives"), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_archives_redirect_to_current_month(self):
        # The month is computed for each request, not when the URLconf is loaded
        for current in (datetime(2031, 1, 31, 23, 59), datetime(2031, 2, 1, 0, 0)):
            with mock.patch("helpers.views.now", return_value=current):
                response = self.client.get(reverse("blog_archives"))
            self.assertRedirects(
                response,
                reverse("blog_archives", kwargs={"year": current.year, "month": current.month}),
                fetch_redirect_response=False,
            )

    def test_rss(self):
        response = self.client.get(reverse("blog_rss"))
        self.assertEqual(response.status_code, 200)

    def test_show(self):
        url = reverse("blog_post_show", kwargs={"pk": self.posts[0].pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)


class LoginPostsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")
        self.user = ActiveUser.objects.filter(username="user1")[0]
        self.posts = BlogPost.objects.published()

    def test_comment(self):
        url = reverse("blog_post_comments", kwargs={"pk": self.posts[0].pk})
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)

    def test_draflist(self):
        response = self.client.get(reverse("blog_draft_list"))
        self.assertEqual(response.status_code, 200)

    def test_draftcreate(self):
        response = self.client.get(reverse("blog_draft_create"))
        self.assertEqual(response.status_code, 200)

        form = {
            "title": "Hello World!",
            "tags": "hello world",
            "abstract": "Hello World!",
            "text": "Hello World!",
            "priority": BlogPost.PRIORITY_NORMAL,
            "action": UserCreatePostForm.ACTION_SUBMIT,
        }
        response = self.client.post(reverse("blog_draft_create"), form, follow=True)
        self.assertEqual(response.status_code, 200)
        post = BlogPost.objects.submitted().last()
        self.assertEqual(post.title, "Hello World!")

    def test_drafedit(self):
        post = BlogPost(
            title="Hello World!",
            author=self.user,
            tags="hello world",
            abstract="Hello World!",
            text="Hello World!",
            priority=BlogPost.STATUS_DRAFT,
        )
        post.save()

        url = reverse("blog_draft_edit", kwargs={"pk": post.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    # Flatpages are not stored in devel fixtures
    # def test_drafhelp(self):
    #    response = self.client.get(reverse('blog_draft_help'))
    #    self.assertEqual(response.status_code, 200)


class StatusTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Notification.objects.all().delete()
        admin = ActiveUser.objects.get(username="admin")
        group, _ = Group.objects.get_or_create(name="BlogTeam")
        group.user_set.add(admin)

        self.client.login(username="user1", password="user1")
        self.user = ActiveUser.objects.filter(username="user1")[0]
        self.post = BlogPost(
            title="Hello World!",
            author=self.user,
            tags="hello world",
            abstract="Hello World!",
            text="Hello World!",
            priority=BlogPost.PRIORITY_NORMAL,
        )
        self.post.save()

        self.url = reverse("blog_pending_edit", kwargs={"pk": self.post.pk})
        self.form = {
            "title": self.post.title,
            "abstract": self.post.abstract,
            "tags": self.post.tags,
            "text": self.post.text,
            "priority": self.post.priority,
            "action": UserCreatePostForm.ACTION_DRAFT,
        }

    def test_draft(self):
        self.form["action"] = UserCreatePostForm.ACTION_DRAFT
        response = self.client.post(self.url, self.form, follow=True)
        self.post.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(Notification.objects.all()), 0)

    def test_submit(self):
        self.form["action"] = UserCreatePostForm.ACTION_SUBMIT
        response = self.client.post(self.url, self.form, follow=True)
        self.assertEqual(response.status_code, 200)
        Notification.objects.get(recipient__username="admin")

        self.client.login(username="admin", password="admin")
        self.form["action"] = UserCreatePostForm.ACTION_APPROVE
        response = self.client.post(self.url, self.form, follow=True)
        self.assertEqual(response.status_code, 200)
        Notification.objects.get(recipient__username="user1")
        with self.assertRaises(Notification.DoesNotExist):
            Notification.objects.get(recipient__username="admin")

    def test_published(self):
        self.form["action"] = UserCreatePostForm.ACTION_PUBLISH
        response = self.client.post(self.url, self.form, follow=True)
        self.post.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(Notification.objects.all()), 0)

    def test_reject(self):
        self.form["action"] = UserCreatePostForm.ACTION_SUBMIT
        response = self.client.post(self.url, self.form, follow=True)
        self.assertEqual(response.status_code, 200)
        Notification.objects.get(recipient__username="admin")

        self.client.login(username="admin", password="admin")
        self.form["action"] = UserCreatePostForm.ACTION_DELETE
        response = self.client.post(self.url, self.form, follow=True)
        self.assertEqual(response.status_code, 200)
        Notification.objects.get(recipient__username="user1")
        with self.assertRaises(Notification.DoesNotExist):
            Notification.objects.get(recipient__username="admin")


class PendingTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="admin", password="admin")
        self.user = ActiveUser.objects.filter(username="admin")[0]
        self.post = BlogPost(
            title="Hello World!",
            author=self.user,
            tags="hello world",
            abstract="Hello World!",
            text="Hello World!",
            priority=BlogPost.STATUS_SUBMITTED,
        )
        self.post.save()

    def test_list(self):
        response = self.client.get(reverse("blog_pending_list"))
        self.assertEqual(response.status_code, 200)

    def test_edit(self):
        url = reverse("blog_pending_edit", kwargs={"pk": self.post.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)


class TagsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_list(self):
        response = self.client.get(reverse("blog_tags"))
        self.assertEqual(response.status_code, 200)

    def test_search(self):
        response = self.client.post(reverse("blog_tags"), {"tags": "hello"}, follow=True)
        self.assertEqual(response.status_code, 200)

    def test_jsonsearch(self):
        url = reverse("blog_tags", kwargs={"taglist": "ab+cd"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)


class AutocompleteTests(TestCase):
    fixtures = ["devel"]

    def test_400_without_query(self):
        response = self.client.get(reverse("blog_api_tags"), format="json")
        self.assertEqual(response.status_code, 400)

    def test_partial_anchor(self):
        response = self.client.get(reverse("blog_api_tags"), {"query": "je"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "je", "suggestions": [{"data": 1, "value": "jeu"}]}, response.data)

    def test_full_anchor(self):
        response = self.client.get(reverse("blog_api_tags"), {"query": "humour"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "humour", "suggestions": [{"data": 1, "value": "humour"}]}, response.data)

    def test_no_results(self):
        response = self.client.get(reverse("blog_api_tags"), {"query": "graveleux"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({"query": "graveleux", "suggestions": []}, response.data)


class FormsTests(TestCase):
    def test_action_and_priority_are_integers(self):
        form = StaffCreatePostForm(
            {"title": "Titre", "tags": "tag", "abstract": "Chapeau", "text": "", "priority": "2", "action": "3"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["action"], BlogPost.STATUS_APPROVED)
        self.assertEqual(form.cleaned_data["priority"], BlogPost.PRIORITY_HIGH)

    def test_invalid_action(self):
        form = UserCreatePostForm({"title": "Titre", "abstract": "Chapeau", "priority": "5", "action": "4"})
        self.assertIn("action", form.errors)


class ManagersTests(TestCase):
    def setUp(self):
        author = User.objects.create_user("author")
        BlogPost.objects.all().delete()

        def post(title, status, priority=BlogPost.PRIORITY_NORMAL, published=None, tags=""):
            return BlogPost.objects.create(
                title=title,
                abstract=title,
                author=author,
                status=status,
                priority=priority,
                date_published=published,
                tags=tags,
            )

        now = timezone.now()
        self.draft1 = post("draft1", BlogPost.STATUS_DRAFT)
        self.draft2 = post("draft2", BlogPost.STATUS_DRAFT)
        self.submitted_low = post("submitted_low", BlogPost.STATUS_SUBMITTED, BlogPost.PRIORITY_LOW)
        self.submitted_high = post("submitted_high", BlogPost.STATUS_SUBMITTED, BlogPost.PRIORITY_HIGH)
        self.approved1 = post("approved1", BlogPost.STATUS_APPROVED)
        self.approved2 = post("approved2", BlogPost.STATUS_APPROVED, BlogPost.PRIORITY_VERY_HIGH)
        self.published_new = post("published_new", BlogPost.STATUS_PUBLISHED, published=now, tags="a b")
        self.published_old = post(
            "published_old", BlogPost.STATUS_PUBLISHED, published=now - timedelta(days=1), tags="b"
        )
        post("hidden", BlogPost.STATUS_HIDDEN)

    def test_filter_and_order(self):
        self.assertEqual(list(BlogPost.objects.drafts()), [self.draft2, self.draft1])
        self.assertEqual(list(BlogPost.objects.submitted()), [self.submitted_high, self.submitted_low])
        self.assertEqual(list(BlogPost.objects.approved()), [self.approved2, self.approved1])
        self.assertEqual(list(BlogPost.objects.published()), [self.published_old, self.published_new])
        self.assertEqual(BlogPost.objects.approved().first(), self.approved2)
        self.assertEqual(BlogPost.objects.count(), 9)

    def test_chaining(self):
        self.assertEqual(list(BlogPost.objects.published().filter(tags__contains="a")), [self.published_new])

    def test_tags_list(self):
        self.assertEqual(BlogPost.objects.published().get_tags_list(relative=False), [("a", 1), ("b", 2)])
        self.assertEqual(
            BlogPost.objects.published().get_tags_list(by_number=True, relative=False), [("b", 2), ("a", 1)]
        )
        self.assertEqual(BlogPost.objects.drafts().get_tags_list(), [])
