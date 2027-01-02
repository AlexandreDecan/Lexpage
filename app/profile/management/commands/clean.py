from django.core.management.base import BaseCommand

from notifications.models import Notification
from profile.models import ActivationKey


class Command(BaseCommand):
    help = "Delete expired user registrations, and notifications read more than 7 days ago, from the database"

    def handle(self, *args, **options):
        ActivationKey.objects.delete_expired()
        # The signals sent for each deleted notification need its recipient
        Notification.objects.expired().prefetch_related("recipient").delete()
