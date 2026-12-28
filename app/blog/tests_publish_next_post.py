from datetime import date, datetime, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from blog.management.commands.publish_next_post import PUBLIC_HOLIDAYS
from blog.models import BlogPost


class PublishNextPostTests(TestCase):
    MONDAY = date(2026, 3, 2)

    def setUp(self):
        self.author = User.objects.create_user("author")

    def create_posts(self, number, **kwargs):
        values = {
            "author": self.author,
            "abstract": "abstract",
            "status": BlogPost.STATUS_APPROVED,
            "date_created": datetime(2026, 1, 1),
        }
        return [BlogPost.objects.create(title=f"Post {i}", **{**values, **kwargs}) for i in range(number)]

    def run_at(self, day, hour, minute=0):
        """Run the command at given time and return the number of posts that were published."""
        current = datetime(day.year, day.month, day.day, hour, minute)
        before = BlogPost.objects.published().count()
        with (
            mock.patch("django.utils.timezone.now", return_value=current),
            mock.patch("blog.management.commands.publish_next_post.now", return_value=current),
            mock.patch("blog.models.now", return_value=current),
        ):
            call_command("publish_next_post", stdout=StringIO())
        return BlogPost.objects.published().count() - before

    def run_whole_day(self, day):
        return [hour for hour in range(24) if self.run_at(day, hour)]

    def test_nothing_to_publish(self):
        self.create_posts(1, status=BlogPost.STATUS_DRAFT)
        self.create_posts(1, status=BlogPost.STATUS_SUBMITTED)
        self.assertEqual(self.run_at(self.MONDAY, 0), 0)

    def test_publication_date(self):
        (post,) = self.create_posts(1)
        self.assertEqual(self.run_at(self.MONDAY, 8), 1)
        post.refresh_from_db()
        self.assertEqual(post.status, BlogPost.STATUS_PUBLISHED)
        self.assertEqual(post.date_published, datetime(2026, 3, 2, 8))

    def test_first_post_by_priority(self):
        self.create_posts(1, priority=BlogPost.PRIORITY_LOW)
        (urgent,) = self.create_posts(1, priority=BlogPost.PRIORITY_VERY_HIGH)
        self.run_at(self.MONDAY, 0)
        self.assertEqual(BlogPost.objects.published().get(), urgent)

    def test_one_post_per_day(self):
        self.create_posts(11)
        self.assertEqual(self.run_whole_day(self.MONDAY), [0])
        self.assertEqual(self.run_whole_day(self.MONDAY + timedelta(days=1)), [0])

    def test_two_posts_per_day_when_many_are_available(self):
        self.create_posts(12)
        self.assertEqual(self.run_whole_day(self.MONDAY), [0, 12])
        # Only 10 are left
        self.assertEqual(self.run_whole_day(self.MONDAY + timedelta(days=1)), [0])

    def test_second_post_tolerates_an_early_run(self):
        self.create_posts(12)
        self.assertEqual(self.run_at(self.MONDAY, 0, 5), 1)
        self.assertEqual(self.run_at(self.MONDAY, 11, 54), 0)
        self.assertEqual(self.run_at(self.MONDAY, 11, 55), 1)

    def test_nothing_on_sunday(self):
        self.create_posts(12)
        self.assertEqual(self.run_whole_day(date(2026, 3, 1)), [])

    def test_nothing_on_public_holidays(self):
        self.create_posts(12)
        for day, month in PUBLIC_HOLIDAYS:
            # A year in which this day is not a sunday
            year = next(year for year in (2026, 2027) if date(year, month, day).weekday() != 6)
            with self.subTest(day=day, month=month):
                self.assertEqual(self.run_at(date(year, month, day), 12), 0)
