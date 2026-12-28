import html
import re
from xml.etree import ElementTree as etree

import markdown
from django.template.defaultfilters import truncatechars
from markdown.inlinepatterns import InlineProcessor
from markdown.treeprocessors import Treeprocessor

from helpers.regex import RE_BARE_URL, RE_HASHTAG, RE_URL


def shorten_link(link, length=25):
    return truncatechars("".join(link.split("://")[1:]), length)


class EmbedExtension(markdown.Extension):
    class EmbedPattern(InlineProcessor):
        def handleMatch(self, m, data):
            link = html.unescape(m.group(1))
            el = etree.Element("a")
            el.text = shorten_link(link)
            el.set("href", link)
            el.set("class", "oembed")
            return el, m.start(0), m.end(0)

    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            self.EmbedPattern(r"\[!embed\]\((" + RE_URL + r")\)", md),
            "embed",
            175,
        )


class LinkifyExtension(markdown.Extension):
    """
    Convert URLs and #hashtags found in text into links.

    This is done once the inline patterns have been processed, and text inside links or code is
    left untouched, so that links are never nested (e.g., a hashtag in a URL, or a URL used as the
    label of a link).
    """

    PATTERN = re.compile(rf"(?P<url>{RE_BARE_URL})|(?P<hashtag>{RE_HASHTAG})")
    SKIPPED_TAGS = {"a", "code", "pre"}

    def __init__(self, reverse, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reverse = reverse

    class LinkifyTreeprocessor(Treeprocessor):
        def __init__(self, md, reverse):
            super().__init__(md)
            self._reverse = reverse

        def _link(self, match):
            el = etree.Element("a")
            if match.group("url"):
                link = html.unescape(match.group("url"))
                el.text = shorten_link(link)
                el.set("href", link)
                el.set("class", "inline-url")
            else:
                tag = match.group("hashtag")
                el.text = tag
                el.set("href", self._reverse(tag))
                el.set("class", "hashtag")
            return el

        def _split(self, text):
            """Return the text before the first link, and the list of links (with their tail)."""
            if not text or isinstance(text, markdown.util.AtomicString):
                return text, []
            links, position, head = [], 0, None
            for match in LinkifyExtension.PATTERN.finditer(text):
                chunk = text[position : match.start()]
                if links:
                    links[-1].tail = chunk
                else:
                    head = chunk
                links.append(self._link(match))
                position = match.end()
            if not links:
                return text, []
            links[-1].tail = text[position:]
            return head, links

        def _process(self, parent):
            if parent.tag in LinkifyExtension.SKIPPED_TAGS:
                return
            parent.text, links = self._split(parent.text)
            for index, link in enumerate(links):
                parent.insert(index, link)
            for child in list(parent)[len(links) :]:
                self._process(child)
                child.tail, links = self._split(child.tail)
                position = list(parent).index(child) + 1
                for offset, link in enumerate(links):
                    parent.insert(position + offset, link)

        def run(self, root):
            self._process(root)

    def extendMarkdown(self, md):
        # After the inline patterns (20), before prettify (10) and unescape (0)
        md.treeprocessors.register(self.LinkifyTreeprocessor(md, self._reverse), "linkify", 15)
        # Hashtags at the start of a line are not headers
        md.parser.blockprocessors["hashheader"].RE = re.compile(r"(^|\n)(?P<level>#{1,6}) (?P<header>.*?)#*(\n|$)")
