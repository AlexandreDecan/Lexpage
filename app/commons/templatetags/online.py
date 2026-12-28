from datetime import timedelta

from django import template
from django.conf import settings
from django.utils.timezone import now

from profile.models import ActiveUser

register = template.Library()


@register.simple_tag
def who_is_online():
    absolute_timeout = now() - timedelta(minutes=settings.USER_IS_ONLINE_TIMEOUT)
    return ActiveUser.objects.filter(profile__last_visit__gt=absolute_timeout)
