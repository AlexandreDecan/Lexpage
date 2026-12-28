from django.conf import settings

from helpers.dates import today


def default_theme():
    """Return the seasonal theme of the day, or settings.THEMES["DEFAULT"] outside of the seasonal periods."""
    current = today()
    for theme, start, end in settings.THEMES["SEASONAL"]:
        if start <= (current.month, current.day) <= end:
            return theme
    return settings.THEMES["DEFAULT"]
