from datetime import timedelta
from profile.models import ActiveUser

from django import template
from django.conf import settings
from django.utils.timezone import now

register = template.Library()


def who_is_online():
    absolute_timeout = now() - timedelta(minutes=settings.USER_IS_ONLINE_TIMEOUT)
    users = ActiveUser.objects.filter(is_active=True, profile__last_visit__gt=absolute_timeout)
    return users


register.simple_tag(who_is_online)
