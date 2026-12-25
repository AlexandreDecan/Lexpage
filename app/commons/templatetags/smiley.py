import re
from pathlib import Path

from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

register = template.Library()

# Emoticons, with the smiley and the emoji that can replace them (see EMOTICONS_AS_EMOJIS in the settings).
# Longer ones come before those they contain.
emoticon_list = [
    (":-)", "smile", "🙂"),
    (";-)", "wink", "😉"),
    (":-p", "tongue", "😜"),
    (":-D", "bigsmile", "😁"),
    (":-((", "angry2", "😡"),
    (":-(", "angry", "🙁"),
    (":'((", "bawling", "😭"),
    (":'(", "sad", "😥"),
    (":-/", "upset", "😕"),
    ("o.O", "odd", "🤨"),
    ("o_O", "odd", "🤨"),
    (":o)", "blush", "☺️"),
    (":-x", "kiss", "😙"),
    (":-X", "kiss2", "😘"),
    ("8-)", "showoff", "😎"),
]

_emoticon = re.compile("|".join(re.escape(code) for code, _, _ in emoticon_list))

# Rendered blocks of code, in which nothing is converted
_code_block = re.compile(r"(<code\b.*?</code>)", flags=re.DOTALL)


def replace_smiley(value):
    """
    Convert the smileys of given HTML content, except in blocks of code.
    """
    # Django escapes apostrophes, unlike our markups, which hides the smileys that use them. This is only needed in
    # single-quoted attributes, and there are none in the contents that are given to this filter.
    value = value.replace("&#x27;", "'")

    # List of available smileys in smileys directory
    local_smiley_dir = Path(settings.STATIC_ROOT, "images", "smiley")
    online_smiley_dir = f"{settings.STATIC_URL}images/smiley"

    try:
        smiley_other = [
            path.name.removesuffix(".gif") for path in local_smiley_dir.iterdir() if path.name.endswith(".gif")
        ]
    except FileNotFoundError:
        smiley_other = []

    # Convert emoticons, in a single pass as the alternative text of the images contains them
    if settings.EMOTICONS_AS_EMOJIS:
        replacements = {code: emoji for code, _, emoji in emoticon_list}
    else:
        replacements = {
            code: f'<img alt="{code}" src="{online_smiley_dir}/{name}.gif"/>' for code, name, _ in emoticon_list
        }

    def convert(text):
        text = _emoticon.sub(lambda match: replacements[match.group()], text)
        # Convert :name: smileys
        for name in smiley_other:
            text = text.replace(f":{name}:", f'<img alt=":{name}:" src="{online_smiley_dir}/{name}.gif"/>')
        return text

    # Blocks of code are the odd parts
    return "".join(part if i % 2 else convert(part) for i, part in enumerate(_code_block.split(value)))


@register.filter
def smiley(value):
    return mark_safe(replace_smiley(value))
