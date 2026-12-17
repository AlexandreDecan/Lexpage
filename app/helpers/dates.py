"""
Current date and time in the current time zone, whatever the value of USE_TZ.

django.utils.timezone.localtime() and localdate() reject the naive datetimes returned by
django.utils.timezone.now() when USE_TZ is False: these helpers work in both cases.
"""

from django.utils import timezone


def local_now():
    """Return the current datetime, in the current time zone if USE_TZ is True."""
    current = timezone.now()
    return timezone.localtime(current) if timezone.is_aware(current) else current


def today():
    """Return the current date in the current time zone."""
    return local_now().date()
