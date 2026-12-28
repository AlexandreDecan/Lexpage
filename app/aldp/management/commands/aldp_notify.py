from aldp.models import Season
from aldp.notify import send_reminders
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Remind the players that a round is about to end, and its organizer that the results are to be published."

    # We assume that this task is called every hour. It can be called at any time: a reminder is never sent twice.
    @transaction.atomic
    def handle(self, *args, **options):
        season = Season.objects.lock_current()
        round = season.rounds.running().first() if season else None
        if round and send_reminders(round):
            self.stdout.write(f"{season}, {round}: reminder sent.")
