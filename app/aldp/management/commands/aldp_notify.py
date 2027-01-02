from django.core.management.base import BaseCommand
from django.db import transaction

from aldp.models import Season
from aldp.notify import send_reminders


class Command(BaseCommand):
    help = "Remind the players that a round is about to end, and the creator of the season of what is to be done."

    # We assume that this task is called every hour. It can be called at any time: a reminder is never sent twice.
    @transaction.atomic
    def handle(self, *args, **options):
        season = Season.objects.lock_current()
        if season and send_reminders(season):
            self.stdout.write(f"{season}: reminder sent.")
