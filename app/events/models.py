import datetime

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models

from helpers.dates import today

LEAP_YEAR = 2028


def parse_date(text):
    """
    Return (day, month, year) from "25/12", which is the same every year (year is None), or "28/03/2027".
    Raise ValueError if the date does not exist or is written differently.
    """
    with_year = text.count("/") == 2
    date = datetime.datetime.strptime(text if with_year else f"{text}/{LEAP_YEAR}", "%d/%m/%Y").date()
    if text != date.strftime("%d/%m/%Y" if with_year else "%d/%m"):
        raise ValueError(f"'{text}' is not written as DD/MM or DD/MM/YYYY")
    return date.day, date.month, date.year if with_year else None


def validate_dates(dates):
    for text in dates:
        try:
            parse_date(text)
        except ValueError as error:
            raise ValidationError(
                "« %(date)s » n'est pas une date au format JJ/MM ou JJ/MM/AAAA.", params={"date": text}
            ) from error


class EventQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(status=Event.STATUS_VISIBLE)

    def on(self, date):
        return self.filter(dates__overlap=[date.strftime("%d/%m"), date.strftime("%d/%m/%Y")])


class Event(models.Model):
    TYPE_FEAST = 1
    TYPE_CALENDAR = 2
    TYPE_DAY = 3

    # In the order of the sidebar
    TYPE_CHOICES = (
        (TYPE_FEAST, "Fête"),
        (TYPE_CALENDAR, "Calendrier"),
        (TYPE_DAY, "Journée"),
    )

    STATUS_PROPOSED = 1
    STATUS_VISIBLE = 2
    STATUS_HIDDEN = 3

    STATUS_CHOICES = (
        (STATUS_PROPOSED, "Proposé"),
        (STATUS_VISIBLE, "Visible"),
        (STATUS_HIDDEN, "Masqué"),
    )

    title = models.CharField(verbose_name="Titre", max_length=255, unique=True)
    type = models.SmallIntegerField(verbose_name="Type", choices=TYPE_CHOICES, default=TYPE_DAY)
    dates = ArrayField(
        models.CharField(),
        verbose_name="Dates",
        validators=[validate_dates],
        help_text="25/12 pour une date fixe, 28/03/2027, 16/04/2028 pour une date qui change chaque année.",
    )
    url = models.URLField(verbose_name="Lien", blank=True)
    source = models.CharField(
        verbose_name="Source",
        max_length=255,
        blank=True,
        help_text="D'où vient l'information : un site, une personne, un calendrier... Visible dans l'administration.",
    )
    status = models.SmallIntegerField(verbose_name="État", choices=STATUS_CHOICES, default=STATUS_VISIBLE)

    objects = EventQuerySet.as_manager()

    class Meta:
        verbose_name = "Événement"
        ordering = ["type", "title"]

    def __str__(self):
        return self.title

    def next_date(self):
        """Return the next date of this event, today included, or None if all its dates are in the past."""
        current = today()
        dates = []
        for text in self.dates:
            day, month, year = parse_date(text)
            # A February 29th can be 8 years away
            for candidate in [year] if year else range(current.year, current.year + 9):
                try:
                    dates.append(datetime.date(candidate, month, day))
                except ValueError:
                    pass
        return min((date for date in dates if date >= current), default=None)
