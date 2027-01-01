"""
Import events from a CSV file, by default the base file of the site.

An event is identified by its title: it is created, or updated if it exists. No event is ever deleted. A column which is
not in the file is left unchanged: the base file has no "état" column, hence an event hidden by an administrator remains
hidden. The whole file is rejected if one of its lines is not valid.
"""

import sys
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from events.csv_format import load_events
from events.models import Event

BASE_FILE = Path(__file__).resolve().parents[2] / "events.csv"


class Command(BaseCommand):
    help = "Import events from a CSV file, as exported from the administration. Existing events are updated."

    def add_arguments(self, parser):
        parser.add_argument(
            "file", nargs="?", default=str(BASE_FILE), help="CSV file, or - for stdin (default: the base file)"
        )
        parser.add_argument("--dry-run", action="store_true", help="only show the changes")

    def handle(self, *args, **options):
        try:
            content = sys.stdin.buffer.read() if options["file"] == "-" else Path(options["file"]).read_bytes()
            rows = list(load_events(content.decode("utf-8-sig")))
        except (OSError, ValueError) as error:
            raise CommandError(error) from error

        counts = {"Created": 0, "Updated": 0, "Unchanged": 0}
        with transaction.atomic():
            for line, fields in rows:
                try:
                    result, details = self.import_event(fields)
                except ValidationError as error:
                    raise CommandError(f"Line {line}: {' '.join(error.messages)}") from error
                counts[result] += 1
                if result != "Unchanged":
                    self.stdout.write(f"{result}: {fields['title']}{details}")
            if options["dry_run"]:
                transaction.set_rollback(True)

        summary = ", ".join(f"{count} {result.lower()}" for result, count in counts.items())
        self.stdout.write(f"{summary}{' (dry run, nothing was saved)' if options['dry_run'] else ''}.")

    def import_event(self, fields):
        """Create or update an event. Return the result and its details."""
        event = Event.objects.filter(title=fields["title"]).first() or Event()
        changes = [name for name, value in fields.items() if getattr(event, name) != value]
        if event.pk and not changes:
            return "Unchanged", ""
        result, details = ("Updated", f" ({', '.join(changes)})") if event.pk else ("Created", "")
        for name in changes:
            setattr(event, name, fields[name])
        event.full_clean()
        event.save()
        return result, details
