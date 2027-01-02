from django.core.management.base import BaseCommand
from django.utils.timezone import now

from blog.models import BlogPost
from helpers.dates import today as current_date

# No publication on these days (day, month)
PUBLIC_HOLIDAYS = {(1, 1), (1, 5), (14, 7), (21, 7), (15, 8), (1, 11), (11, 11), (25, 12)}


class Command(BaseCommand):
    help = "Publish the first available blog entry. "

    # (min available, nb per day)
    number_per_day = [(12, 2), (1, 1), (0, 0)]

    def handle(self, *args, **options):
        today = current_date()

        # Do not publish on sunday and in public holiday
        if today.weekday() == 6:
            self.stdout.write("No post on sunday")
            return
        if (today.day, today.month) in PUBLIC_HOLIDAYS:
            self.stdout.write("No post on public holiday")
            return

        # Number of already published posts for today
        published_today = BlogPost.objects.published().filter(date_published__gte=today)
        published = published_today.count()

        # Number of available posts for today
        available = BlogPost.objects.approved().count()
        if available == 0:
            self.stdout.write("No available post")
            return

        # Expected number of posts for today
        expected = next(number for minimum, number in Command.number_per_day if published + available >= minimum)
        if published == expected:
            return

        # Time between each post for today
        delay = (24 * 3600) / expected

        # Time of latest published post today
        latest_post = published_today.order_by("date_published").last()
        if latest_post is None:
            latest_delay = 10 * delay  # Ensure a new publication
        else:
            latest_delay = (now() - latest_post.date_published).total_seconds()

        # Do we publish?
        if latest_delay + 600 >= delay:  # Add 10 minutes to latest_delay as cron job are not very accurate
            post = BlogPost.objects.approved().first()
            post.change_status(None, BlogPost.STATUS_PUBLISHED)
            self.stdout.write(f"Publish {post.title}")
