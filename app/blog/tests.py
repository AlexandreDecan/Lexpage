from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from blog.forms import SearchByTagsForm, StaffCreatePostForm, StaffEditPostForm, UserCreatePostForm, clean_tags
from blog.models import BlogPost
from board.models import BlogBoardLink, Message, Thread
from notifications.models import Notification
from profile.models import ActiveUser


class PostsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.client.login(username="user1", password="user1")
        self.posts = BlogPost.objects.published()

    def test_list(self):
        response = self.client.get(reverse("blog_archives"), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_archives_link_to_the_comments(self):
        post = self.posts.latest()
        BlogBoardLink.objects.filter(post=post).delete()
        date = post.date_published
        url = reverse("blog_archives", kwargs={"year": date.year, "month": date.month})
        comments = reverse("blog_post_comments", kwargs={"pk": post.pk})
        for number, title, style in ((0, "0 commentaire", "regular"), (2, "2 commentaires", "solid")):
            if number:
                thread = Thread.objects.create(title="Commentaires")
                for _ in range(number):
                    Message.objects.create(author=post.author, thread=thread, text="Hello")
                BlogBoardLink.objects.create(thread=thread, post=post)
            with self.subTest(number=number):
                response = self.client.get(url)
                self.assertContains(response, f'href="{comments}"', count=1)
                self.assertContains(
                    response,
                    f'<a href="{comments}" data-bs-toggle="tooltip" title="{title}">'
                    f'<span class="fa-{style} fa-comments"></span> {number}</a>',
                    html=True,
                )
                # Same icon on the page of the post
                response = self.client.get(reverse("blog_post_show", kwargs={"pk": post.pk}), follow=True)
                self.assertContains(response, f"fa-{style} fa-comments")

    def test_archives_navigation(self):
        post = self.posts.latest()
        self.posts.delete()
        for date in (datetime(2020, 5, 1), datetime(2021, 1, 31), datetime(2021, 3, 1), datetime(2021, 12, 1)):
            post.pk = None
            post.date_published = date
            post.save()
        response = self.client.get(reverse("blog_archives", kwargs={"year": 2021, "month": 3}))

        def link(year, month):
            return f'href="{reverse("blog_archives", kwargs={"year": year, "month": month})}"'

        self.assertEqual([date.year for date in response.context["year_list"]], [2020, 2021])
        self.assertContains(response, f'<a class="page-link" {link(2020, 5)}>2020</a>', html=True)
        self.assertContains(response, f'<a class="page-link" {link(2021, 1)}>jan.</a>', html=True)
        self.assertContains(response, '<a class="page-link">fév.</a>', html=True)

        # The years link to the same month, or to the closest one that has contents
        for month, expected in ((2, 1), (5, 3), (9, 12), (12, 12)):
            with self.subTest(month=month):
                response = self.client.get(reverse("blog_archives", kwargs={"year": 2020, "month": month}))
                self.assertContains(response, f'<a class="page-link" {link(2021, expected)}>2021</a>', html=True)

        # A month without any post, in a year that has none
        response = self.client.get(reverse("blog_archives", kwargs={"year": 2022, "month": 7}))
        self.assertEqual([date.year for date in response.context["year_list"]], [2020, 2021, 2022])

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

    def test_show_smileys(self):
        post = self.posts[0]
        post.abstract = "Abstract :-)"
        post.text = "Text ;-)"
        post.save()
        response = self.client.get(reverse("blog_post_show", kwargs={"pk": post.pk}))
        self.assertContains(response, "images/smiley/smile.gif")
        self.assertContains(response, "images/smiley/wink.gif")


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
            priority=BlogPost.PRIORITY_NORMAL,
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
        self.assertFalse(Notification.objects.get(recipient__username="user1").is_read)
        self.assertTrue(Notification.objects.get(recipient__username="admin").is_read)

    def test_new_submission(self):
        moderator = User.objects.create_user("moderator")
        moderator.groups.add(Group.objects.get(name="BlogTeam"))
        self.form["action"] = UserCreatePostForm.ACTION_SUBMIT
        self.client.post(self.url, self.form)
        pending = Notification.objects.filter(key=f"pending-{self.post.pk}")
        self.assertEqual(pending.unread().count(), 2)

        # Once handled, the notification is read for every recipient
        self.client.login(username="admin", password="admin")
        self.form["action"] = UserCreatePostForm.ACTION_DRAFT
        self.client.post(self.url, self.form)
        self.assertEqual(pending.read().count(), 2)

        self.form["action"] = UserCreatePostForm.ACTION_SUBMIT
        self.client.post(self.url, self.form)
        self.assertEqual(pending.unread().count(), 2)

    def test_reject_approved_post(self):
        self.post.change_status(self.user, BlogPost.STATUS_SUBMITTED)
        self.client.login(username="admin", password="admin")
        self.form["action"] = UserCreatePostForm.ACTION_APPROVE
        self.client.post(self.url, self.form)
        self.assertEqual(Notification.objects.get(recipient=self.user).title, "Billet bientôt publié !")

        # Another notification: the one about the approval is left untouched
        self.form["action"] = UserCreatePostForm.ACTION_DELETE
        self.client.post(self.url, self.form)
        self.assertEqual(
            list(Notification.objects.unread().filter(recipient=self.user).values_list("title", flat=True)),
            ["Billet bientôt publié !", "Votre billet a été refusé"],
        )
        # The post no longer exists, the staff has nothing to do
        self.assertFalse(Notification.objects.filter(key=f"pending-{self.post.pk}").exists())

    def test_redirect_after_edition(self):
        # The list of pending posts is restricted to the staff: other users go back to their drafts
        response = self.client.post(self.url, self.form)
        self.assertRedirects(response, reverse("blog_draft_list"))

        self.client.login(username="admin", password="admin")
        self.form["action"] = UserCreatePostForm.ACTION_APPROVE
        self.post.change_status(self.user, BlogPost.STATUS_SUBMITTED)
        response = self.client.post(self.url, self.form)
        self.assertRedirects(response, reverse("blog_pending_list"))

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
            priority=BlogPost.PRIORITY_NORMAL,
        )
        self.post.save()

    def test_list(self):
        response = self.client.get(reverse("blog_pending_list"))
        self.assertEqual(response.status_code, 200)

    def test_list_requires_permission(self):
        url = reverse("blog_pending_list")
        self.client.login(username="user1", password="user1")
        self.assertEqual(self.client.get(url).status_code, 404)

        # The permission is enough, there is no need to be a superuser
        permission = Permission.objects.get(content_type__app_label="blog", codename="can_approve")
        User.objects.get(username="user1").user_permissions.add(permission)
        self.assertEqual(self.client.get(url).status_code, 200)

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

    def test_clean_tags(self):
        self.assertEqual(clean_tags(""), [])
        self.assertEqual(clean_tags("  Foo bar\tFOO  baz-1 bar_2 "), ["foo", "bar", "baz-1", "bar_2"])
        self.assertEqual(clean_tags("Été ÉTÉ"), ["été"])

    def test_clean_tags_errors(self):
        for tags, message in [
            ("ok a bb", 'Le tag "a" est trop court, il doit au moins faire 2 caractères.'),
            ("ok b@d a", 'Le tag "b@d" contient des caractères non-autorisés.'),
            ("ok a b@d", 'Le tag "a" est trop court, il doit au moins faire 2 caractères.'),
        ]:
            with self.assertRaisesMessage(ValidationError, message):
                clean_tags(tags)

    def test_tags_are_cleaned_by_forms(self):
        form = UserCreatePostForm(
            {"title": "Titre", "tags": "Foo bar foo", "abstract": "Chapeau", "priority": "5", "action": "1"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["tags"], "foo bar")
        form = SearchByTagsForm({"tags": "Foo bar foo"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["tags"], "foo bar")

    def test_widgets(self):
        form = UserCreatePostForm()
        self.assertEqual(form.fields["tags"].widget.attrs["data-suggest-url"], reverse("blog_api_tags"))
        self.assertEqual(form.fields["abstract"].widget.attrs["class"], "markup-input markup-input-markdown")
        self.assertEqual(form.fields["text"].widget.attrs["class"], "markup-input markup-input-markdown")
        self.assertEqual(SearchByTagsForm().fields["tags"].widget.attrs["data-suggest-url"], reverse("blog_api_tags"))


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

    def test_priority_is_a_number_of_days(self):
        now = timezone.now()

        def set_age(post, **age):
            BlogPost.objects.filter(pk=post.pk).update(date_created=now - timedelta(**age))

        # Low is 8 days and high is 2 days: a low priority post is overtaken for 6 days, no more
        set_age(self.submitted_high)
        set_age(self.submitted_low, days=5, hours=23)
        self.assertEqual(list(BlogPost.objects.submitted()), [self.submitted_high, self.submitted_low])
        set_age(self.submitted_low, days=6, hours=1)
        self.assertEqual(list(BlogPost.objects.submitted()), [self.submitted_low, self.submitted_high])

        # Same for approved posts: normal is 5 days and very high is 1 day
        set_age(self.approved2)
        set_age(self.approved1, days=3, hours=23)
        self.assertEqual(BlogPost.objects.approved().first(), self.approved2)
        set_age(self.approved1, days=4, hours=1)
        self.assertEqual(BlogPost.objects.approved().first(), self.approved1)

    def test_chaining(self):
        self.assertEqual(list(BlogPost.objects.published().filter(tags__contains="a")), [self.published_new])

    def test_tags_list(self):
        self.assertEqual(BlogPost.objects.published().get_tags_list(relative=False), [("a", 1), ("b", 2)])
        self.assertEqual(
            BlogPost.objects.published().get_tags_list(by_number=True, relative=False), [("b", 2), ("a", 1)]
        )
        self.assertEqual(BlogPost.objects.drafts().get_tags_list(), [])


class EditBehaviourTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Notification.objects.all().delete()
        self.user1 = User.objects.get(username="user1")
        self.user2 = User.objects.create_user("user2", "user2@example.com", "user2")

    def create_post(self, status=BlogPost.STATUS_DRAFT, tags="hello", author=None, **kwargs):
        return BlogPost.objects.create(
            title="Titre", author=author or self.user1, tags=tags, abstract="Chapeau", status=status, **kwargs
        )

    def form(self, action, **kwargs):
        return {"title": "Modifié", "tags": "aa bb", "abstract": "Nouveau", "text": "Texte", "priority": 2} | {
            "action": action,
            **kwargs,
        }

    def test_edit_by_another_user_is_hidden(self):
        post = self.create_post()
        self.client.login(username="user2", password="user2")
        for url in ["blog_draft_edit", "blog_pending_edit"]:
            url = reverse(url, kwargs={"pk": post.pk})
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, self.form(UserCreatePostForm.ACTION_DRAFT)).status_code, 404)
        post.refresh_from_db()
        self.assertEqual(post.title, "Titre")

    def test_edit_missing_post(self):
        self.client.login(username="user1", password="user1")
        url = reverse("blog_draft_edit", kwargs={"pk": 999999})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.form(UserCreatePostForm.ACTION_DRAFT)).status_code, 404)

    def test_edit_by_author(self):
        post = self.create_post()
        self.client.login(username="user1", password="user1")
        url = reverse("blog_draft_edit", kwargs={"pk": post.pk})
        response = self.client.get(url)
        self.assertEqual(response.context["post"], post)
        self.assertEqual(response.context["form"].initial["title"], "Titre")
        self.assertEqual(response.context["form"].initial["action"], BlogPost.STATUS_DRAFT)
        self.assertNotIsInstance(response.context["form"], StaffEditPostForm)

        response = self.client.post(url, self.form(UserCreatePostForm.ACTION_DRAFT))
        self.assertRedirects(response, reverse("blog_draft_list"), fetch_redirect_response=False)
        post.refresh_from_db()
        self.assertEqual((post.title, post.tags, post.abstract, post.text), ("Modifié", "aa bb", "Nouveau", "Texte"))
        self.assertEqual(post.priority, 2)

    def test_edit_published_quickshare(self):
        post = self.create_post(status=BlogPost.STATUS_PUBLISHED, tags="quickshare", date_published=timezone.now())
        self.client.login(username="user1", password="user1")
        response = self.client.get(reverse("blog_post_edit", kwargs={"pk": post.pk}))
        choices = list(response.context["form"].fields["action"].choices)
        self.assertEqual(choices, [(UserCreatePostForm.ACTION_PUBLISH, "Modifier le billet")])

    def test_edit_by_staff(self):
        post = self.create_post(status=BlogPost.STATUS_SUBMITTED)
        self.client.login(username="admin", password="admin")
        response = self.client.get(reverse("blog_pending_edit", kwargs={"pk": post.pk}))
        self.assertIsInstance(response.context["form"], StaffEditPostForm)

    def test_approve_notifies_only_once(self):
        post = self.create_post(status=BlogPost.STATUS_SUBMITTED)
        self.client.login(username="admin", password="admin")
        url = reverse("blog_pending_edit", kwargs={"pk": post.pk})
        self.client.post(url, self.form(UserCreatePostForm.ACTION_APPROVE))
        post.refresh_from_db()
        self.assertEqual(post.status, BlogPost.STATUS_APPROVED)
        self.assertEqual(post.approved_by.username, "admin")
        self.assertEqual(Notification.objects.filter(recipient=self.user1, key=f"approved-{post.pk}").count(), 1)

        Notification.objects.all().delete()
        self.client.post(url, self.form(UserCreatePostForm.ACTION_APPROVE))
        post.refresh_from_db()
        self.assertEqual(post.status, BlogPost.STATUS_APPROVED)
        self.assertFalse(Notification.objects.exists())

    def test_pending_list_of_draft_page(self):
        now = timezone.now()
        drafts = [self.create_post(), self.create_post(status=BlogPost.STATUS_PUBLISHED)]
        others = [self.create_post(status=BlogPost.STATUS_SUBMITTED, author=self.user2)]
        pending = [
            self.create_post(status=BlogPost.STATUS_APPROVED, priority=BlogPost.PRIORITY_NORMAL),
            self.create_post(status=BlogPost.STATUS_SUBMITTED, priority=BlogPost.PRIORITY_NORMAL),
            self.create_post(status=BlogPost.STATUS_SUBMITTED, priority=BlogPost.PRIORITY_HIGH),
        ]
        for i, post in enumerate(drafts + others + pending):
            BlogPost.objects.filter(pk=post.pk).update(date_created=now + timedelta(minutes=i))

        self.client.login(username="user1", password="user1")
        response = self.client.get(reverse("blog_draft_list"))
        self.assertEqual(list(response.context["pending_list"]), [pending[2], pending[0], pending[1]])


class AdminActionsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.admin = User.objects.get(username="admin")
        self.author = User.objects.get(username="user1")
        self.admin.groups.add(Group.objects.create(name="BlogTeam"))
        self.client.login(username="admin", password="admin")
        self.url = reverse("admin:blog_blogpost_changelist")

    def run_action(self, action, status):
        """Run an action on a new post that has the given status, and return this post."""
        post = BlogPost.objects.create(title="Titre", author=self.author, abstract="Chapeau")
        post.change_status(self.author, status)
        self.client.post(self.url, {"action": action, "_selected_action": [post.pk]})
        post.refresh_from_db()
        return post

    def test_status(self):
        draft, submitted, approved, published, hidden = range(1, 6)
        for action, status, expected in (
            ("approve", submitted, approved),
            ("approve", published, published),
            ("publish", submitted, published),
            ("publish", hidden, published),
            ("hide", published, hidden),
            ("hide", draft, draft),
        ):
            with self.subTest(action=action, status=status):
                self.assertEqual(self.run_action(action, status).status, expected)

    def test_approval_notifies_like_the_site(self):
        post = self.run_action("approve", BlogPost.STATUS_SUBMITTED)
        self.assertTrue(post.pending_notifications().get().is_read)
        self.assertEqual(Notification.objects.get(key=f"approved-{post.pk}").recipient, self.author)

    def test_deletion_removes_pending_notifications(self):
        post = BlogPost.objects.create(title="Titre", author=self.author, abstract="Chapeau")
        post.change_status(self.author, BlogPost.STATUS_SUBMITTED)
        self.assertTrue(post.pending_notifications().exists())
        self.client.post(self.url, {"action": "delete_selected", "_selected_action": [post.pk], "post": "yes"})
        self.assertFalse(Notification.objects.filter(app="blog").exists())

    def test_actions_require_permission(self):
        User.objects.filter(pk=self.admin.pk).update(is_superuser=False)
        permissions = Permission.objects.filter(content_type__app_label="blog")
        self.admin.user_permissions.set(permissions.filter(codename="view_blogpost"))
        post = self.run_action("publish", BlogPost.STATUS_SUBMITTED)
        self.assertEqual(post.status, BlogPost.STATUS_SUBMITTED)

        self.admin.user_permissions.set(permissions.filter(codename__in=["view_blogpost", "can_approve"]))
        self.assertEqual(self.run_action("publish", BlogPost.STATUS_SUBMITTED).status, BlogPost.STATUS_PUBLISHED)


class QuickShareTests(TestCase):
    fixtures = ["devel"]

    def share(self, **kwargs):
        self.client.login(username="user1", password="user1")
        data = {"content": "Un lien https://example.com/partage", **kwargs}
        self.assertRedirects(self.client.post(reverse("blog_quickshare_create"), data), reverse("homepage"))
        return BlogPost.objects.get(abstract=data["content"])

    def test_publish_now(self):
        post = self.share()
        self.assertEqual(post.status, BlogPost.STATUS_PUBLISHED)
        self.assertEqual(post.priority, BlogPost.PRIORITY_VERY_HIGH)

    def test_publish_later(self):
        post = self.share(queue="")
        self.assertEqual(post.status, BlogPost.STATUS_APPROVED)
        self.assertEqual(post.priority, BlogPost.PRIORITY_HIGH)


class NextPreviousTests(TestCase):
    def setUp(self):
        author = User.objects.create_user("author", "author@example.com", "author")
        now = timezone.now()

        def post(status, minutes):
            return BlogPost.objects.create(
                title="Titre",
                author=author,
                abstract="Chapeau",
                status=status,
                date_published=now + timedelta(minutes=minutes),
            )

        self.p1 = post(BlogPost.STATUS_PUBLISHED, 1)
        self.hidden = post(BlogPost.STATUS_HIDDEN, 2)
        self.p3 = post(BlogPost.STATUS_PUBLISHED, 3)
        self.p2 = post(BlogPost.STATUS_PUBLISHED, 2)

    def test_next(self):
        self.assertEqual(self.p1.get_next(), self.p2)
        self.assertEqual(self.p2.get_next(), self.p3)
        self.assertIsNone(self.p3.get_next())

    def test_previous(self):
        self.assertEqual(self.p3.get_previous(), self.p2)
        self.assertEqual(self.p2.get_previous(), self.p1)
        self.assertIsNone(self.p1.get_previous())
