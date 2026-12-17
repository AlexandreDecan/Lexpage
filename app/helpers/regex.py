def _url(char):
    # Parentheses are allowed in URLs as long as they are balanced (e.g., Wikipedia links),
    # so that a URL wrapped in parentheses does not swallow the closing one.
    return rf"(?:ftp|https?)://(?:{char}|\({char}*\)){{3,}}"


# A URL detected in plain text does not end with a punctuation mark (e.g., "See http://a.com.").
_NO_TRAILING_PUNCTUATION = r"(?<![.,;:!?'\"])"

# URL in raw text.
RE_URL = _url(r"[^\s()\[\]]")
RE_BARE_URL = RE_URL + _NO_TRAILING_PUNCTUATION

# URL in HTML-escaped text, where "&" only starts an entity and only "&amp;" can belong to a URL
# (so that "&quot;" or "&lt;" are not swallowed).
RE_ESCAPED_URL = _url(r"(?:&amp;|[^\s()\[\]&])")
RE_ESCAPED_BARE_URL = RE_ESCAPED_URL + _NO_TRAILING_PUNCTUATION

# @username, not preceded by "/" (as in a URL). Usernames may contain "." but cannot end with it
# (e.g., "Hello @bob."), so that "jean@example.com" targets "example.com" rather than "example".
# "@" is not part of a username, so that "@alice@bob" targets both users.
RE_ATUSER = r"(?<!/)@([\w+-]+(?:\.[\w+-]+)*)"

# #hashtag, at the start of a word, not made of digits only, and not ending with "-".
RE_HASHTAG = r"(?<![\w&/#])#(?=[\w-]*[^\W\d])(\w[\w-]*\w)"
