from datetime import timedelta

from django import template
from django.conf import settings
from django.templatetags.static import static
from django.urls import reverse

from events.models import Event
from helpers.dates import today as current_date
from profile.models import ActiveUser

register = template.Library()


@register.simple_tag
def birthdays(with_members):
    """
    Birthdays of yesterday, today and tomorrow, in this order, as a list of {"name", "url", "avatar", "age", "days"},
    where "days" is -1, 0 or 1. The birthday of the site is always included, those of the members only if asked.
    """
    if not settings.BIRTHDAYS_ENABLED:
        return []
    today = current_date()
    result = []
    for days in (-1, 0, 1):
        day = today + timedelta(days=days)
        if (settings.SITE_BIRTHDATE.month, settings.SITE_BIRTHDATE.day) == (day.month, day.day):
            result.append(
                {
                    "name": settings.SITE_NAME,
                    "url": reverse("homepage"),
                    "avatar": static("images/favicon.ico"),
                    "age": day.year - settings.SITE_BIRTHDATE.year,
                    "days": days,
                }
            )
        if with_members:
            users = ActiveUser.objects.filter(profile__birthdate__day=day.day, profile__birthdate__month=day.month)
            for user in users.select_related("profile"):
                result.append(
                    {
                        "name": user.username,
                        "url": reverse("profile_show", args=[user.username]),
                        "avatar": user.profile.avatar,
                        "age": day.year - user.profile.birthdate.year,
                        "days": days,
                    }
                )
    return result


@register.simple_tag
def registration_anniversaries():
    """Users who registered 5, 10, 15... years ago today and who came in the last year, as a list of (user, years)."""
    if not settings.REGISTRATION_ANNIVERSARIES_ENABLED:
        return []
    today = current_date()
    users = ActiveUser.objects.filter(
        date_joined__day=today.day,
        date_joined__month=today.month,
        date_joined__year__lt=today.year,
        profile__last_visit__date__gte=today - timedelta(days=365),
    )
    anniversaries = [(user, today.year - user.date_joined.year) for user in users]
    return [(user, years) for user, years in anniversaries if years % 5 == 0]


@register.simple_tag
def almanac():
    """Visible events of the current date: feasts, then events of the calendar, then world days."""
    if not settings.ALMANAC_ENABLED:
        return []
    return Event.objects.visible().on(current_date())
