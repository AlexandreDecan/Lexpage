import html
import re

from django import template
from django.utils.safestring import mark_safe

from helpers.regex import RE_ESCAPED_BARE_URL, RE_ESCAPED_URL

from ..markdown_extensions import shorten_link

register = template.Library()


def _link(url, text=None):
    # Shorten the unescaped URL, so that the text is not truncated in the middle of an entity.
    text = html.escape(shorten_link(html.unescape(url)), quote=False) if text is None else text
    return f'<a href="{url}">{text}</a>'


# Style values cannot contain characters that would allow to add other CSS declarations.
_STYLE_VALUE = r"([^\]\n;:(){}\\]+)"

# tagname : (regex, html, clean)
_simple_tags = [
    # b
    (r"\[b\](.*?)\[/b\]", r"<b>\1</b>", r"\1"),
    # u
    (r"\[u\](.*?)\[/u\]", r"<u>\1</u>", r"\1"),
    # i
    (r"\[i\](.*?)\[/i\]", r"<em>\1</em>", r"\1"),
    # strike
    (r"\[strike\](.*?)\[/strike\]", r"<strike>\1</strike>", r"\1"),
    # color=
    (r"\[color=" + _STYLE_VALUE + r"\](.*?)\[/color\]", r'<span style="color:\1;">\2</span>', r"\2"),
    # font=
    (r"\[font=" + _STYLE_VALUE + r"\](.*?)\[/font\]", r'<span style="font-family:\1;">\2</span>', r"\2"),
    # size=
    (r"\[size=" + _STYLE_VALUE + r"\](.*?)\[/size\]", r'<span style="font-size:\1;">\2</span>', r"\2"),
    # align=
    (r"\[align=" + _STYLE_VALUE + r"\](.*?)\[/align\]", r'<div align="\1">\2</div>', r"\2"),
    # url
    (
        r"(^|\s|\(|\[)(" + RE_ESCAPED_BARE_URL + r")($|\s|\)|\]|[.,;:!?])",
        (lambda m: m.group(1) + _link(m.group(2)) + m.group(3)),
        r"\1\2\3",
    ),
    (r"\[url\](" + RE_ESCAPED_URL + r")\[/url\]", (lambda m: _link(m.group(1))), r"\1"),
    (r"\[url=(" + RE_ESCAPED_URL + r")\](.*?)\[/url\]", (lambda m: _link(m.group(1), m.group(2))), r"\2"),
    # img
    (r"\[img\](" + RE_ESCAPED_URL + r")\[/img\]", r'<img src="\1"/>', r"\1"),
    # embed
    (r"\[embed\](" + RE_ESCAPED_URL + r")\[/embed\]", r'<a class="oembed" href="\1">\1</a>', r"\1"),
]

# Content of [code] tags is rendered as is, before other tags are processed.
_code_tag = re.compile(r"(\n*)\[code\](.*?)\[/code\](\n*)", flags=re.DOTALL)
_code_placeholder = re.compile(r"\[\x00(\d+)\]")

_advanced_tags = [
    # quote
    (r"(?:\n)*\[quote\](?:\n)?(.*?)(?:\n)?\[/quote\](?:\n)*", r"<blockquote>\1</blockquote>", r" \1 "),
    (
        r"(?:\n)*\[quote=(.*?)\](?:\n)?(.*?)(?:\n)?\[/quote\](?:\n)*",
        r"<blockquote><cite>\1</cite>\2</blockquote>",
        r" \1: \2 ",
    ),
    # sign=
    (
        r"\[sign=(.*?)\](.*?)\[/sign\]",
        r'<div class="smiley-sign"><div class="smiley-sign-text">\2</div>'
        r'<div class="smiley-sign-smiley">\1</div></div>',
        r"\2",
    ),
    # spoiler
    (
        r"\[spoiler\](.*?)\[/spoiler\]",
        '<span class="spoiler" onclick="$(this).toggleClass(\'spoiler-show\');"><span>\\1</span></span>',
        r"\1",
    ),
]


def _render_code(match, blocks):
    before, content, after = match.groups()
    if "\n" in content:
        content = content.removeprefix("\n").removesuffix("\n")
        rendered, before, after = f"<pre><code>{content}</code></pre>", "", ""
    else:
        rendered = f"<code>{content}</code>"
    blocks.append(rendered.replace("\n", "<br/>"))
    return f"{before}[\x00{len(blocks) - 1}]{after}"


def _apply_until_stable(reg, rep, value):
    previous = None
    while previous != value:
        previous = value
        value = re.sub(reg, rep, value, flags=re.DOTALL)
    return value


@register.filter
def bbcode(value):
    # Only escape what matters in HTML content and in double-quoted attributes. Apostrophes are
    # left untouched, as some smileys use them.
    value = html.escape(value.replace("\x00", ""), quote=False).replace('"', "&quot;")
    value = value.replace("\r\n", "\n")  # Limit spacing

    # Protect [code] content
    blocks = []
    value = _code_tag.sub(lambda m: _render_code(m, blocks), value)

    # Convert BBcode to html
    for reg, rep, _ in _simple_tags + _advanced_tags:
        value = _apply_until_stable(reg, rep, value)

    value = value.replace("\n", "<br/>")

    # Restore [code] content
    value = _code_placeholder.sub(lambda m: blocks[int(m.group(1))], value)

    return mark_safe(value)
