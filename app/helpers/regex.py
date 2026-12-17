# Parentheses are allowed in URLs as long as they are balanced (e.g., Wikipedia links),
# so that a URL wrapped in parentheses does not swallow the closing one.
RE_URL = r"(?:ftp|https?)://(?:[^\s\(\)\[\]]|\([^\s\(\)\[\]]*\)){3,}"
RE_ATUSER = r"@([\w\-_]+)(?:\b|\W)"
RE_HASHTAG = r"#([\w\-_]{2,})(?:\b|\W)"
