import re
from contextlib import suppress

from profile.models import ActiveUser

from .regex import RE_ATUSER

# Innermost [quote] or [quote=...] block, that is, a block that does not contain another opening [quote] tag.
_innermost_quote = re.compile(
    r"\[quote(?:=[^\]]*)?\](?:(?!\[quote(?:=[^\]]*)?\]).)*?\[/quote\]",
    flags=re.DOTALL,
)

# Content of [code] tags is rendered as is, hence it cannot contain a mention.
_code = re.compile(r"\[code\].*?\[/code\]", flags=re.DOTALL)


def strip_bbcode_quotes(text):
    """
    Remove [code] blocks and [quote] blocks (nested ones included) from given BBCode text.
    An unclosed [quote] tag is left as is, as it is not rendered as a quote either.
    """
    text = _code.sub(" ", text)
    previous = None
    while previous != text:
        previous = text
        text = _innermost_quote.sub(" ", text)
    return text


def find_mentioned_users(text, exclude=None):
    """
    Return the set of active users that are mentioned with @username in given text.

    :param text: Text to look into.
    :param exclude: Optional user that cannot be mentioned (e.g., the author of the text).
    :return: Set of ActiveUser
    """
    candidates = {candidate.lower() for candidate in re.findall(RE_ATUSER, text)}
    if exclude is not None:
        candidates.discard(exclude.get_username().lower())

    users = set()
    for candidate in candidates:
        with suppress(ActiveUser.DoesNotExist):
            users.add(ActiveUser.objects.get(username__iexact=candidate))
    return users
