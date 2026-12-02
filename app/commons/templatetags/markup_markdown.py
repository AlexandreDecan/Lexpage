from django import template
from django.urls import reverse
from django.utils.safestring import mark_safe

import html
from html.parser import HTMLParser
import re
from .. import markdown_extensions
import markdown


register = template.Library()


class _MarkdownLinkSanitizer(HTMLParser):
    SAFE_SCHEMES = {'ftp', 'http', 'https', 'mailto', 'tel'}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        raw_tag = self.get_starttag_text()
        if tag not in ('a', 'img'):
            self.parts.append(raw_tag)
            return

        unsafe_url = any(
            name in ('href', 'src') and value is not None and not self._is_safe_url(value)
            for name, value in attrs
        )
        if not unsafe_url:
            self.parts.append(raw_tag)
            return

        rendered_attrs = []
        for name, value in attrs:
            if name in ('href', 'src') and value is not None and not self._is_safe_url(value):
                value = ''
            if value is None:
                rendered_attrs.append(' {}'.format(name))
            else:
                rendered_attrs.append(' {}="{}"'.format(name, html.escape(value, quote=True)))
        self.parts.append('<{}{}>'.format(tag, ''.join(rendered_attrs)))

    def handle_endtag(self, tag):
        self.parts.append('</{}>'.format(tag))

    def handle_data(self, data):
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append('&{};'.format(name))

    def handle_charref(self, name):
        self.parts.append('&#{};'.format(name))

    @classmethod
    def _is_safe_url(cls, value):
        value = ''.join(
            char for char in html.unescape(value)
            if ord(char) > 0x20 and ord(char) != 0x7f
        )
        scheme = re.match(r'^([a-z][a-z0-9+.-]*):', value, re.IGNORECASE)
        return scheme is None or scheme.group(1).lower() in cls.SAFE_SCHEMES

    def sanitize(self, source):
        self.feed(source)
        self.close()
        return ''.join(self.parts)


def create_markdown_filter(*extra_extensions):
    def _wrapped(value):
        extensions = ['markdown.extensions.{}'.format(e) for e in ('nl2br', 'sane_lists')]
        extensions += extra_extensions
        parser = markdown.Markdown(output_format='html', lazy_ol=False, extensions=extensions)
        parser.preprocessors.deregister('html_block')
        parser.inlinePatterns.deregister('html')
        rendered = parser.convert(str(value))
        return mark_safe(_MarkdownLinkSanitizer().sanitize(rendered))
    return _wrapped


blogpost_markdown = create_markdown_filter(
    markdown_extensions.EmbedExtension(),
    markdown_extensions.InlineURLExtension(),
    markdown_extensions.HashtagExtension(lambda t: reverse('blog_tags', kwargs={'taglist': t[1:]}))
)

register.filter(name='markdown', is_safe=True)(blogpost_markdown)
