import csv
from pathlib import Path

from django import template
from django.conf import settings
from django.core.cache import cache

from helpers.dates import today

register = template.Library()

WORLD_DAYS_PATH = Path(__file__).resolve().parent.parent / "world_days.csv"
CACHE_TIMEOUT = 24 * 60 * 60


def read_world_days(month, day):
    """Read the world days of a date, as a list of {"title", "url"}, from the CSV file."""
    with WORLD_DAYS_PATH.open(encoding="utf-8", newline="") as csv_file:
        return [
            {"title": row["titre"], "url": row["lien"]}
            for row in csv.DictReader(csv_file)
            if (int(row["mois"]), int(row["jour"])) == (month, day)
        ]


@register.simple_tag
def world_days():
    """World days of the current date, which are the same every year. The file is read once a day."""
    if not settings.WORLD_DAYS_ENABLED:
        return []
    current = today()
    return cache.get_or_set(
        f"cache-world-days-{current.isoformat()}",
        lambda: read_world_days(current.month, current.day),
        CACHE_TIMEOUT,
    )
