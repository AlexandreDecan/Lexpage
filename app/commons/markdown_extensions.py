from django.template.defaultfilters import truncatechars
import html
import markdown
import re
from markdown.inlinepatterns import InlineProcessor
from markdown.postprocessors import Postprocessor
from xml.etree import ElementTree as etree

from helpers.regex import RE_URL


def shorten_link(link, length=25):
    return truncatechars(''.join(link.split('://')[1:]), length)


class EmbedExtension(markdown.Extension):
    class EmbedPattern(InlineProcessor):
        def handleMatch(self, m, data):
            link = html.unescape(m.group(1))
            el = etree.Element('a')
            el.text = shorten_link(link)
            el.set('href', link)
            el.set('class', 'oembed')
            return el, m.start(0), m.end(0)

    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            self.EmbedPattern(r'\[!embed\]\((' + RE_URL + r')\)', md),
            'embed',
            175,
        )


class InlineURLExtension(markdown.Extension):
    class InlineURLPattern(InlineProcessor):
        def handleMatch(self, m, data):
            link = html.unescape(m.group(1))
            el = etree.Element('a')
            el.text = shorten_link(link)
            el.set('href', link)
            el.set('class', 'inline-url')
            return el, m.start(0), m.end(0)

    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            self.InlineURLPattern('(' + RE_URL + ')', md),
            'inlineurl',
            1,
        )


class SpoilerExtension(markdown.Extension):
    class SpoilerPattern(InlineProcessor):
        def handleMatch(self, m, data):
            el = etree.Element('span')
            el.set('class', 'spoiler')
            el.set('onclick', '$(this).toggleClass(\'spoiler-show\');')

            subel = etree.SubElement(el, 'span')
            subel.text = m.group(1)
            return el, m.start(0), m.end(0)

    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            self.SpoilerPattern(r'\$\$(.*?)\$\$', md),
            'spoiler',
            1,
        )


class BBCodeQuoteExtension(markdown.Extension):
    class BBCodeQuotePostProcessor(Postprocessor):
        def run(self, text):
            replacements = [
                (
                    r'(?:\n)*\[quote\](?:\n)?(.*?)(?:\n)?\[/quote\](?:\n)*',
                    r'<blockquote>\1</blockquote>',
                ),
                (
                    r'(?:\n)*\[quote=(.*?)\](?:\n)?(.*?)(?:\n)?\[/quote\](?:\n)*',
                    r'<blockquote><cite>\1</cite>\2</blockquote>',
                ),
            ]
            for pattern, replacement in replacements:
                previous = None
                while previous != text:
                    previous = text
                    text = re.sub(pattern, replacement, text, flags=re.DOTALL)
            return text

    def extendMarkdown(self, md):
        md.postprocessors.register(
            self.BBCodeQuotePostProcessor(),
            'BBCodeQuote',
            1,
        )


class HashtagExtension(markdown.Extension):
    def __init__(self, reverse, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reverse = reverse

    class HashtagPattern(InlineProcessor):
        def __init__(self, pattern, md, reverse):
            super().__init__(pattern, md)
            self._reverse = reverse

        def handleMatch(self, m, data):
            tag = m.group(1)
            el = etree.Element('a')
            el.set('class', 'hashtag')
            el.set('href', self._reverse(tag))
            el.text = tag
            return el, m.start(0), m.end(0)

    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            self.HashtagPattern(r'(#([\w\-_]{2,}))(?=\b|\W)', md, self._reverse),
            'hashtag',
            1,
        )
        md.parser.blockprocessors['hashheader'].RE = re.compile(
            r'(^|\n)(?P<level>#{1,6}) (?P<header>.*?)#*(\n|$)'
        )
