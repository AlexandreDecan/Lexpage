from django import template
from django.template.defaultfilters import date as _date
from django.utils.timezone import now

register = template.Library()


@register.filter(name="split")
def split(value, key):
    """
    Returns the value turned into a list.
    """
    return value.split(key)


@register.filter(name="shorttimesince")
def shorttimesince(date, other_date=None):
    other_date = now() if other_date is None else other_date
    delta = (other_date - date).total_seconds()

    if delta < 60:
        return "<1m"
    elif delta < 60 * 60:
        return f"{int(delta // 60):d}m"
    elif delta < 60 * 60 * 24:
        return f"{int(delta // 60 // 60):d}h"
    elif delta < 60 * 60 * 24 * 30:
        return f"{int(delta // 60 // 60 // 24):d}j"
    elif delta < 60 * 60 * 24 * 365:
        return _date(date, "j b")
    else:
        return _date(date, "b Y")


@register.filter(name="scaled")
def scaled(value, max=100):
    return int(min(value, max) / max * 100)
