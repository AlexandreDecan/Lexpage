import re

from django import template
from django.template.defaultfilters import stringfilter
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()

simple_url_re = None


def lazy_simple_url_re():
    global simple_url_re
    if simple_url_re is None:
        simple_url_re = re.compile(
            r"((https?|ftp|file):\/\/[-A-Z0-9+&@#\/%?=~_|!:,.;]*[-A-Z0-9+&@#\/%=~_|])", re.IGNORECASE
        )
    return simple_url_re


@stringfilter
def highlight_anchor(string, arg, autoescape=True):
    string = conditional_escape(string) if autoescape else string
    if arg:
        result = re.sub(f"(@{arg})(\\b)", r'<span class="highlight">\1</span>\2', string)
    else:
        result = string
    return mark_safe(result)


@stringfilter
def urlize2(value, arg, autoescape=True):
    """
    Look into value for url (http://....) and replace
    those URL by <a href="url">arg</a>.
    """
    if autoescape:
        esc = conditional_escape
    else:

        def esc(value):
            return value

    value = esc(value)
    substitute = rf'<a href="\1" rel="nofollow">{arg}</a>'
    return mark_safe(lazy_simple_url_re().sub(substitute, value))


@stringfilter
def urlize3(value, autoescape=True):
    """
    Look into value for url and replace by a glyphicon.
    """
    if autoescape:
        esc = conditional_escape
    else:

        def esc(value):
            return value

    value = esc(value)
    substitute = (
        r'<a href="\1" title="\1" data-bs-toggle="tooltip" data-bs-placement="top" data-bs-container="body" '
        r'class="fa-solid fa-up-right-from-square" rel="nofollow"></a>'
    )
    return mark_safe(lazy_simple_url_re().sub(substitute, value))


register.filter("highlight_anchor", highlight_anchor, needs_autoescape=True)
register.filter("urlize2", urlize2, needs_autoescape=True)
register.filter("urlize3", urlize3, needs_autoescape=True)
