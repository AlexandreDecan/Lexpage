from django.core.management.base import BaseCommand

from profile.models import ActivationKey


class Command(BaseCommand):
    help = "Delete expired user registrations from the database"

    def handle(self, *args, **options):
        ActivationKey.objects.delete_expired()
