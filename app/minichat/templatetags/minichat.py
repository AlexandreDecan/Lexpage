import re

from django import template
from django.template.defaultfilters import stringfilter
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from helpers.regex import RE_ESCAPED_BARE_URL
from minichat.models import INPUT_MAX_LENGTH, MESSAGE_MAX_LENGTH

register = template.Library()

# Messages are escaped before URLs are looked for
url_re = re.compile(f"({RE_ESCAPED_BARE_URL})", re.IGNORECASE)


@stringfilter
def highlight_anchor(string, arg, autoescape=True):
    string = conditional_escape(string) if autoescape else string
    if arg:
        # Same boundaries as RE_ATUSER, a final "." being allowed (e.g., "Hello @bob.")
        # Case is ignored, as for the notifications.
        # HTML tags are matched first and left as is, so that their attributes (e.g., href) are not altered
        anchor = rf"<[^>]*>|(?<!/)(@{re.escape(arg)})(?![\w+-]|\.[\w+-])"
        result = re.sub(
            anchor,
            lambda match: f'<span class="highlight">{match[1]}</span>' if match[1] else match[0],
            string,
            flags=re.IGNORECASE,
        )
    else:
        result = string
    return mark_safe(result)


@stringfilter
def urlize2(value, arg, autoescape=True):
    """
    Look into value for url (http://....) and replace
    those URL by <a href="url">arg</a>.
    """
    value = conditional_escape(value) if autoescape else value
    substitute = rf'<a href="\1" rel="nofollow">{arg}</a>'
    return mark_safe(url_re.sub(substitute, value))


@stringfilter
def urlize3(value, autoescape=True):
    """
    Look into value for url and replace by a glyphicon.
    """
    value = conditional_escape(value) if autoescape else value
    substitute = (
        r'<a href="\1" title="\1" data-bs-toggle="tooltip" data-bs-placement="top" data-bs-container="body" '
        r'class="fa-solid fa-up-right-from-square" rel="nofollow"></a>'
    )
    return mark_safe(url_re.sub(substitute, value))


register.filter("highlight_anchor", highlight_anchor, needs_autoescape=True)
register.filter("urlize2", urlize2, needs_autoescape=True)
register.filter("urlize3", urlize3, needs_autoescape=True)


@register.simple_tag
def minichat_input_max_length():
    """Maximal length of a message submitted in the minichat."""
    return INPUT_MAX_LENGTH


@register.simple_tag
def minichat_message_max_length():
    """Maximal length of a stored message, longer messages being split."""
    return MESSAGE_MAX_LENGTH
