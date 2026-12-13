from profile.models import ActivationKey

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Delete expired user registrations from the database"

    def handle(self, *args, **options):
        ActivationKey.objects.delete_expired()
