from pathlib import Path

from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

register = template.Library()

smiley_list = [
    (":-)", "smile"),
    (";-)", "wink"),
    (":-p", "tongue"),
    (":-D", "bigsmile"),
    (":-((", "angry2"),
    (":-(", "angry"),
    (":'((", "bawling"),
    (":'(", "sad"),
    (":-/", "upset"),
    ("o.O", "odd"),
    ("o_O", "odd"),
    (":o)", "blush"),
    (":-x", "kiss"),
    (":-X", "kiss2"),
    ("8-)", "showoff"),
]


def replace_smiley(value):
    # List of available smileys in smileys directory
    local_smiley_dir = Path(settings.STATIC_ROOT, "images", "smiley")
    online_smiley_dir = f"{settings.STATIC_URL}images/smiley"

    try:
        smiley_other = [
            path.name.removesuffix(".gif") for path in local_smiley_dir.iterdir() if path.name.endswith(".gif")
        ]
    except FileNotFoundError:
        smiley_other = []

    # Convert special smiley's
    for code, name in smiley_list:
        value = value.replace(code, f'<img alt="{code}" src="{online_smiley_dir}/{name}.gif"/>')

    # Convert other smiley's
    for name in smiley_other:
        value = value.replace(f":{name}:", f'<img alt=":{name}:" src="{online_smiley_dir}/{name}.gif"/>')

    return value


@register.filter
def smiley(value):
    return mark_safe(replace_smiley(value))
