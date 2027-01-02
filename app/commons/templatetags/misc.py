from math import log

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
    if delta < 60 * 60:
        return f"{int(delta // 60):d}m"
    if delta < 60 * 60 * 24:
        return f"{int(delta // 60 // 60):d}h"
    if delta < 60 * 60 * 24 * 30:
        return f"{int(delta // 60 // 60 // 24):d}j"
    if delta < 60 * 60 * 24 * 365:
        return _date(date, "j b")
    return _date(date, "b Y")


@register.filter(name="pluriel", is_safe=False)
def pluriel(value, arg="s"):
    """
    Same as Django's `pluralize`, with the French rule: the plural starts at 2 ("0 message", "1,5 message").

    The value is a number, or an object whose length is used. The argument is the plural suffix ("s" by default), or
    both suffixes, separated by a comma: journ{{ number|pluriel:"al,aux" }}.
    """
    singular, _, plural = arg.rpartition(",")
    try:
        number = float(value)
    except ValueError:
        return ""
    except TypeError:
        try:
            number = len(value)
        except TypeError:
            return ""
    return plural if abs(number) >= 2 else singular


@register.filter(name="scaled")
def scaled(value, maximum=100):
    """
    Return the value on a logarithmic scale, from 0 (for 1 or less) to 100 (for the maximum or more).
    """
    return round(log(min(max(value, 1), maximum), maximum) * 100)
