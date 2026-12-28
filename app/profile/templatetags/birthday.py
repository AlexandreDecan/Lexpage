from datetime import timedelta

from django import template

from helpers.dates import today as current_date
from profile.models import ActiveUser

register = template.Library()


@register.simple_tag
def birthday():
    """Users whose birthday is yesterday, today or tomorrow, in this order."""
    today = current_date()
    days = (today - timedelta(days=1), today, today + timedelta(days=1))
    return [
        user
        for day in days
        for user in ActiveUser.objects.filter(profile__birthdate__day=day.day, profile__birthdate__month=day.month)
    ]
