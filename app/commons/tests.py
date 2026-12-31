import csv
import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management import call_command
from django.core.paginator import Paginator
from django.template import Context, Template, TemplateSyntaxError
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from board.models import Message, Thread
from commons.templatetags.world_days import WORLD_DAYS_PATH, read_world_days, world_days
from helpers import dates
from helpers.themes import default_theme
from slogan.models import Slogan

from . import forms_search
from .forms_search import SearchForm
from .search import SEARCH
from .templatetags import misc
from .templatetags.markup_bbcode import bbcode
from .templatetags.markup_markdown import blogpost_markdown
from .templatetags.sliced_pagination import _SlicedPaginator
from .templatetags.smiley import emoticon_list, smiley
from .widgets import DateInput


class MarkupViewsTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        pass

    def test_markuppage_bbcode(self):
        response = self.client.post(reverse("markup_bbcode"))
        self.assertEqual(response.status_code, 200)

    def test_markuppage_markdown(self):
        response = self.client.post(reverse("markup_markdown"))
        self.assertEqual(response.status_code, 200)

    def test_markuppreview_loginrequired(self):
        url = reverse("markup_preview", kwargs={"markup": "bbcode"})
        response = self.client.post(url)
        self.assertRedirects(response, reverse("auth_login") + "?next=" + url, 302, 200)

    def test_markuppreview_empty(self):
        self.client.login(username="user1", password="user1")
        url = reverse("markup_preview", kwargs={"markup": "bbcode"})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.client.logout()

    def test_markuppreview_not_empty(self):
        self.client.login(username="user1", password="user1")
        url = reverse("markup_preview", kwargs={"markup": "bbcode"})
        response = self.client.post(url, {"content": "[b]Hello World[/b]!"})
        self.assertContains(response, "Hello World", status_code=200)
        self.client.logout()

    def test_markuppreview_smiley(self):
        self.client.login(username="user1", password="user1")
        for markup in ("bbcode", "markdown"):
            with self.subTest(markup=markup):
                url = reverse("markup_preview", kwargs={"markup": markup})
                response = self.client.post(url, {"content": "Hello :-)"})
                self.assertContains(response, "images/smiley/smile.gif", status_code=200)
        self.client.logout()

    def test_markup_embed(self):
        self.client.login(username="user1", password="user1")
        url = reverse("markup_preview", kwargs={"markup": "bbcode"})
        response = self.client.post(url, {"content": "[embed]http://lexpage.net[/embed]!"})
        self.assertContains(
            response, '<a class="oembed" href="http://lexpage.net">http://lexpage.net</a>', status_code=200
        )
        self.client.logout()


class MarkdownRenderingTests(TestCase):
    def test_blogpost_markdown_rendering(self):
        cases = [
            (
                "[!embed](https://example.com/path)",
                '<p><a class="oembed" href="https://example.com/path">example.com/path</a></p>',
            ),
            (
                "Visit https://example.com/path now.",
                '<p>Visit <a class="inline-url" href="https://example.com/path">example.com/path</a> now.</p>',
            ),
            (
                "Visit https://en.wikipedia.org/wiki/Foo_(bar) now.",
                '<p>Visit <a class="inline-url" href="https://en.wikipedia.org/wiki/Foo_(bar)">'
                "en.wikipedia.org/wiki/Fo…</a> now.</p>",
            ),
            (
                "(see https://example.com/path)",
                '<p>(see <a class="inline-url" href="https://example.com/path">example.com/path</a>)</p>',
            ),
            (
                "#hashtag",
                '<p><a class="hashtag" href="/posts/tags/hashtag/">#hashtag</a></p>',
            ),
            (
                "abc#def #12 #ab- #tag2024",
                '<p>abc#def #12 <a class="hashtag" href="/posts/tags/ab/">#ab</a>- '
                '<a class="hashtag" href="/posts/tags/tag2024/">#tag2024</a></p>',
            ),
            (
                "Voir https://a.com.",
                '<p>Voir <a class="inline-url" href="https://a.com">a.com</a>.</p>',
            ),
            (
                "https://a.com/page#section",
                '<p><a class="inline-url" href="https://a.com/page#section">a.com/page#section</a></p>',
            ),
            (
                "[https://a.com](https://b.com)",
                '<p><a href="https://b.com">https://a.com</a></p>',
            ),
            (
                "*https://a.com* `https://b.com #code` #tag",
                '<p><em><a class="inline-url" href="https://a.com">a.com</a></em> <code>https://b.com #code</code> '
                '<a class="hashtag" href="/posts/tags/tag/">#tag</a></p>',
            ),
            (
                "- first\n- second",
                "<ul>\n<li>first</li>\n<li>second</li>\n</ul>",
            ),
            (
                "first line\nsecond line",
                "<p>first line<br>\nsecond line</p>",
            ),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(str(blogpost_markdown(source)), expected)

    def test_untrusted_markdown_is_neutralized(self):
        cases = [
            ("<script>alert(1)</script>", "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>"),
            ("<img src=x onerror=alert(1)>", "<p>&lt;img src=x onerror=alert(1)&gt;</p>"),
            ("[click](javascript:alert(1))", '<p><a href="">click</a></p>'),
            ("> quoted text", "<blockquote>\n<p>quoted text</p>\n</blockquote>"),
            ("`<b>code</b>`", "<p><code>&lt;b&gt;code&lt;/b&gt;</code></p>"),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                rendered = str(blogpost_markdown(source))
                self.assertEqual(rendered, expected)
                self.assertNotIn("<script", rendered.lower())
                self.assertNotIn("<img", rendered.lower())
                self.assertNotIn("javascript:", rendered.lower())


class BBCodeRenderingTests(TestCase):
    def assertRendering(self, cases):
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(str(bbcode(source)), expected)

    def test_urls_with_parentheses(self):
        url = "https://en.wikipedia.org/wiki/Margaret_Hamilton_(software_engineer)"
        link = f'<a href="{url}">en.wikipedia.org/wiki/Ma…</a>'
        self.assertRendering(
            [
                (f"[url]{url}[/url]", link),
                (f"[url={url}]Margaret[/url]", f'<a href="{url}">Margaret</a>'),
                (f"Voir {url} ici", f"Voir {link} ici"),
                (f"Voir ({url})", f"Voir ({link})"),
                ("(https://example.com/path)", '(<a href="https://example.com/path">example.com/path</a>)'),
            ]
        )

    def test_ftp_word_is_not_a_link(self):
        self.assertRendering([("un serveur ftp ici", "un serveur ftp ici")])

    def test_trailing_punctuation_is_not_part_of_bare_urls(self):
        self.assertRendering(
            [
                ("Voir http://a.com.", 'Voir <a href="http://a.com">a.com</a>.'),
                ("Voir http://a.com/x, et", 'Voir <a href="http://a.com/x">a.com/x</a>, et'),
                ("[url]http://a.com/x.[/url]", '<a href="http://a.com/x.">a.com/x.</a>'),
            ]
        )

    def test_style_values_cannot_inject_css(self):
        self.assertRendering(
            [
                ("[color=red]x[/color]", '<span style="color:red;">x</span>'),
                ("[font=Arial, sans-serif]x[/font]", '<span style="font-family:Arial, sans-serif;">x</span>'),
                ("[size=12pt]x[/size]", '<span style="font-size:12pt;">x</span>'),
                ("[color=red;position:fixed]x[/color]", "[color=red;position:fixed]x[/color]"),
                ("[size=1px)]x[/size]", "[size=1px)]x[/size]"),
                ('[align=center" onclick="x]x[/align]', "[align=center&quot; onclick=&quot;x]x[/align]"),
            ]
        )

    def test_code_content_is_not_interpreted(self):
        self.assertRendering(
            [
                ("[code][b]x[/b] http://a.com[/code] [b]y[/b]", "<code>[b]x[/b] http://a.com</code> <b>y</b>"),
                ("avant\n[code]\nl1\n[i]l2[/i]\n[/code]\naprès", "avant<pre><code>l1<br/>[i]l2[/i]</code></pre>après"),
            ]
        )

    def test_multiline_and_nested_tags(self):
        self.assertRendering(
            [
                ("[b]l1\nl2[/b]", "<b>l1<br/>l2</b>"),
                ("[b][b]x[/b][/b]", "<b><b>x</b></b>"),
                (
                    "[color=red][color=blue]x[/color][/color]",
                    '<span style="color:red;"><span style="color:blue;">x</span></span>',
                ),
            ]
        )

    def test_escaping(self):
        self.assertRendering(
            [
                ('l\'été "x" <b>&', "l'été &quot;x&quot; &lt;b&gt;&amp;"),
                (
                    "[url]http://a.com/?abcdefghijklmno&r=1[/url]",
                    '<a href="http://a.com/?abcdefghijklmno&amp;r=1">a.com/?abcdefghijklmno&amp;r…</a>',
                ),
            ]
        )


class SearchViewsTests(TestCase):
    fixtures = ["devel"]

    def test_searchpage(self):
        response = self.client.get(reverse("search"))
        self.assertEqual(response.status_code, 200)

    def test_emptysearch(self):
        fields = {
            "query_text": "",
            "target": 2,  # blogpost
            "author": "",
            "date_start": "",
            "date_end": "",
        }
        response = self.client.post(reverse("search"), fields)
        self.assertEqual(response.status_code, 200)

    def test_search(self):
        targets = range(len(SEARCH))
        for target in targets:
            fields = {
                "query_text": "hello",
                "target": target,
                "author": "world",
                "date_start": "01/01/14",
                "date_end": "01/01/15",
            }
            response = self.client.post(reverse("search"), fields)
            self.assertEqual(response.status_code, 200)

    def test_search_includes_the_last_day(self):
        author = User.objects.get(username="user1")
        thread = Thread.objects.create(title="Recherche")
        message = Message.objects.create(author=author, thread=thread, text="aiguille")
        slogan = Slogan.objects.create(author="user1", slogan="aiguille", is_visible=True)
        day = datetime.date(2024, 3, 5)
        Slogan.objects.filter(pk=slogan.pk).update(date=day)

        def count(title, date_start, date_end):
            target = next(i for i, config in enumerate(SEARCH) if config["title"] == title)
            fields = {"query_text": "aiguille", "target": target, "date_start": date_start, "date_end": date_end}
            return len(self.client.post(reverse("search"), fields).context["result_list"])

        for time in (datetime.time.min, datetime.time(15, 30), datetime.time.max):
            Message.objects.filter(pk=message.pk).update(date=datetime.datetime.combine(day, time))
            for title in ("Discussions - Messages", "Slogans"):
                with self.subTest(title=title, time=time):
                    self.assertEqual(count(title, "2024-03-05", "2024-03-05"), 1)
                    self.assertEqual(count(title, "2024-03-01", "2024-03-04"), 0)
                    self.assertEqual(count(title, "2024-03-06", "2024-03-07"), 0)
                    self.assertEqual(count(title, "2024-03-05", "9999-12-31"), 1)


class StaticFilesTests(TestCase):
    def test_collectstatic_without_errors(self):
        with TemporaryDirectory() as static_root:
            with override_settings(
                STATIC_ROOT=static_root,
                DEBUG=False,
                STORAGES={
                    "default": {
                        "BACKEND": "django.core.files.storage.FileSystemStorage",
                    },
                    "staticfiles": {
                        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
                    },
                },
            ):
                with self.assertNoLogs(level="ERROR"):
                    call_command(
                        "collectstatic",
                        clear=True,
                        interactive=False,
                        verbosity=0,
                    )

                storage = storages["staticfiles"]
                style_path = storage.stored_name("css/style.css")
                self.assertNotEqual(style_path, "css/style.css")
                stylesheet = Path(static_root, style_path)
                self.assertTrue(stylesheet.is_file())
                digest = storage.file_hash("css/style.css", ContentFile(stylesheet.read_bytes()))
                self.assertTrue(storage.url("css/style.css").endswith(f".{digest}.css"))

            suffixes = {path.suffix for path in Path(static_root).rglob("*") if path.is_file()}
            self.assertIn(".js", suffixes)
            self.assertIn(".css", suffixes)


class ShortTimeSinceTests(TestCase):
    def setUp(self):
        # Because "now()" could change during the execution, let's save an arbitrary date
        self.date = datetime.datetime(year=2017, month=10, day=13)

    def test_values(self):
        delta = [
            (0, "<1m"),
            (1, "<1m"),
            (30, "<1m"),
            (59, "<1m"),
            (60, "1m"),
            (61, "1m"),
            (120, "2m"),
            (121, "2m"),
            (3559, "59m"),
            (3600, "1h"),
            (3600 * 6, "6h"),
            (3600 * 24 - 1, "23h"),
            (3600 * 24, "1j"),
            (3600 * 24 * 15, "15j"),
            (3600 * 24 * 15 - 1, "14j"),
            (3600 * 24 * 15 + 1, "15j"),
            (3600 * 24 * 30 - 1, "29j"),
            (3600 * 24 * 30, "13 sep"),
            (3600 * 24 * 34, "9 sep"),
            (3600 * 24 * 30 * 6, "16 avr"),
            (3600 * 24 * 30 * 12, "18 oct"),
            (3600 * 24 * 30 * 18, "avr 2016"),
            (3600 * 24 * 30 * 20, "fév 2016"),  # Check for locale
        ]

        for value, expected in delta:
            with self.subTest():
                result = misc.shorttimesince(self.date - datetime.timedelta(seconds=value), self.date)
                self.assertEqual(result, expected, msg=f"Testing {value} seconds")


class PlurielTests(SimpleTestCase):
    def test_plural_starts_at_two(self):
        for value, expected in (
            (0, ""),
            (1, ""),
            (1.5, ""),
            (-1, ""),
            (2, "s"),
            (-2, "s"),
            ("1", ""),
            ("2", "s"),
            ([], ""),
            (["a"], ""),
            (["a", "b"], "s"),
            (None, ""),
            ("abc", ""),
        ):
            with self.subTest(value=value):
                self.assertEqual(misc.pluriel(value), expected)

    def test_suffixes(self):
        template = Template('{% load misc %}{{ n }} journ{{ n|pluriel:"al,aux" }} et {{ n }} jeu{{ n|pluriel:"x" }}')
        self.assertEqual(template.render(Context({"n": 0})), "0 journal et 0 jeu")
        self.assertEqual(template.render(Context({"n": 2})), "2 journaux et 2 jeux")


class DateInputTests(TestCase):
    """The native date picker exchanges ISO 8601 dates, whatever the language."""

    def test_renders_a_date_input_with_an_iso_value(self):
        html = DateInput().render("date", datetime.date(2024, 3, 5))
        self.assertInHTML('<input type="date" name="date" value="2024-03-05">', html)

    def test_iso_and_french_dates_are_accepted(self):
        from .forms_search import SearchForm

        form = SearchForm(data={"query_text": "x", "date_start": "2024-03-05", "date_end": "05/03/2024"})
        form.is_valid()
        self.assertEqual(form.cleaned_data["date_start"], datetime.date(2024, 3, 5))
        self.assertEqual(form.cleaned_data["date_end"], datetime.date(2024, 3, 5))


class SlicedPaginationTests(TestCase):
    def test_full_list(self):
        self.assertEqual(_SlicedPaginator(1, 7, 5)._build_full_list(), [1, 2, 3, 4, 5])
        self.assertEqual(_SlicedPaginator(6, 7, 5)._build_full_list(), [3, 4, 5, 6, 7])
        self.assertEqual(_SlicedPaginator(2, 5, 7)._build_full_list(), [1, 2, 3, 4, 5])
        self.assertEqual(_SlicedPaginator(5, 5, 7)._build_full_list(), [1, 2, 3, 4, 5])

    def test_full_list_never_fails(self):
        for npages in range(1, 30):
            for page in range(1, npages + 1):
                pages = _SlicedPaginator(page, npages, 7)._build_full_list()
                self.assertIn(page, pages)
                self.assertTrue(all(1 <= p <= npages for p in pages))

    def check(self, method, npages, maxpages_items, expected):
        result = [getattr(_SlicedPaginator(i, npages, maxpages_items), method)() for i in range(1, npages + 1)]
        self.assertEqual(result, expected, f"{method}, {npages} pages, {maxpages_items} items")

    def test_prev_pages(self):
        self.check("prev_pages", 6, 3, [[], [1], [2], [3], [4], [4, 5]])
        self.check("prev_pages", 7, 3, [[], [1], [2], [3], [4], [5], [5, 6]])
        self.check("prev_pages", 6, 5, [[], [1], [1, 2], [2, 3], [2, 3, 4], [2, 3, 4, 5]])
        self.check("prev_pages", 7, 5, [[], [1], [1, 2], [2, 3], [3, 4], [3, 4, 5], [3, 4, 5, 6]])

    def test_hidden_prev_pages(self):
        self.check("hidden_prev_pages", 6, 3, [False, False, True, True, True, True])
        self.check("hidden_prev_pages", 7, 3, [False, False, True, True, True, True, True])
        self.check("hidden_prev_pages", 6, 5, [False, False, False, True, True, True])
        self.check("hidden_prev_pages", 7, 5, [False, False, False, True, True, True, True])

    def test_next_pages(self):
        self.check("next_pages", 6, 3, [[2, 3], [3], [4], [5], [6], []])
        self.check("next_pages", 7, 3, [[2, 3], [3], [4], [5], [6], [7], []])
        self.check("next_pages", 6, 5, [[2, 3, 4, 5], [3, 4, 5], [4, 5], [5, 6], [6], []])
        self.check("next_pages", 7, 5, [[2, 3, 4, 5], [3, 4, 5], [4, 5], [5, 6], [6, 7], [7], []])

    def test_hidden_next_pages(self):
        self.check("hidden_next_pages", 6, 3, [True, True, True, True, False, False])
        self.check("hidden_next_pages", 7, 3, [True, True, True, True, True, False, False])
        self.check("hidden_next_pages", 6, 5, [True, True, True, False, False, False])
        self.check("hidden_next_pages", 7, 5, [True, True, True, True, False, False, False])

    def test_tag(self):
        page = Paginator(range(100), 10).page(5)
        template = Template(
            "{% load sliced_pagination %}{% sliced_pagination page 5 as sliced %}"
            "{{ sliced.prev_pages }} {{ sliced.next_pages }}"
        )
        self.assertEqual(template.render(Context({"page": page})), "[3, 4] [6, 7]")

    def test_items(self):
        def displayed(paginator, hidden_class):
            return " ".join(str(i["page"] or "…") for i in paginator.items() if hidden_class not in i["css"].split())

        cases = [
            (1, 1, "1", "1"),
            (2, 4, "1 2 3 4", "1 2 3 4"),
            (1, 24, "1 2 3 4 5 6 7 8 9 … 24", "1 2 3 4 5 … 24"),
            (12, 24, "1 … 8 9 10 11 12 13 14 15 16 … 24", "1 … 10 11 12 13 14 … 24"),
            (24, 24, "1 … 16 17 18 19 20 21 22 23 24", "1 … 20 21 22 23 24"),
            # An ellipsis never replaces a single page
            (5, 24, "1 2 3 4 5 6 7 8 9 … 24", "1 2 3 4 5 6 7 … 24"),
            (6, 11, "1 2 3 4 5 6 7 8 9 10 11", "1 … 4 5 6 7 8 … 11"),
        ]
        for current, total, large, small in cases:
            with self.subTest(current=current, total=total):
                paginator = _SlicedPaginator(current, total, 9)
                self.assertEqual(displayed(paginator, "d-md-none"), large)
                self.assertEqual(displayed(paginator, "d-none"), small)

    def test_tag_syntax_error(self):
        for tag in ("{% sliced_pagination page 5 %}", "{% sliced_pagination page 5 to sliced %}"):
            with self.subTest(tag=tag), self.assertRaisesMessage(TemplateSyntaxError, "sliced_pagination takes"):
                Template("{% load sliced_pagination %}" + tag)


class DatesHelpersTests(TestCase):
    def test_naive(self):
        self.assertTrue(timezone.is_naive(dates.local_now()))
        self.assertEqual(dates.today(), dates.local_now().date())

    @override_settings(USE_TZ=True)
    def test_aware(self):
        current = dates.local_now()
        self.assertTrue(timezone.is_aware(current))
        self.assertEqual(str(current.tzinfo), "Europe/Brussels")
        self.assertEqual(dates.today(), timezone.localdate())


class SeasonalThemeTests(TestCase):
    fixtures = ["devel"]

    def at(self, month, day):
        return mock.patch("helpers.themes.today", return_value=datetime.date(2026, month, day))

    def assertThemeUsed(self, theme):
        response = self.client.get(reverse("homepage"))
        self.assertContains(response, static(f"css/{theme}.css"))

    def set_theme(self, theme):
        user = User.objects.get(username="user1")
        user.profile.theme = theme
        user.profile.save()
        self.client.force_login(user)

    def test_periods(self):
        cases = (
            ((2, 13), "style"),
            ((2, 14), "style_valentin"),
            ((2, 15), "style"),
            ((3, 16), "style"),
            ((3, 17), "style_st_patrick"),
            ((3, 18), "style"),
            ((10, 29), "style"),
            ((10, 30), "style_halloween"),
            ((10, 31), "style_halloween"),
            ((11, 1), "style_halloween"),
            ((11, 2), "style"),
            ((12, 22), "style"),
            ((12, 23), "style_nowel"),
            ((12, 25), "style_nowel"),
            ((12, 26), "style"),
        )
        for date, theme in cases:
            with self.subTest(date=date), self.at(*date):
                self.assertEqual(default_theme(), theme)

    def test_seasonal_themes_exist(self):
        for theme, _, _ in settings.THEMES["SEASONAL"]:
            self.assertIn(theme, dict(settings.THEMES["ALL"]))

    def test_anonymous(self):
        with self.at(12, 25):
            self.assertThemeUsed("style_nowel")
        with self.at(6, 1):
            self.assertThemeUsed("style")

    def test_member_without_theme(self):
        self.set_theme("")
        with self.at(12, 25):
            self.assertThemeUsed("style_nowel")

    def test_member_with_a_theme_keeps_it(self):
        for theme in ("style", "style_halloween"):
            self.set_theme(theme)
            with self.subTest(theme=theme), self.at(12, 25):
                self.assertThemeUsed(theme)

    def assertThemeAnnounced(self, announced):
        response = self.client.get(reverse("homepage"))
        self.assertContains(response, 'id="seasonal-theme"', count=int(announced))

    def test_announced_to_members_with_another_theme(self):
        for theme, announced in (("style", True), ("style_halloween", True), ("style_nowel", False), ("", False)):
            self.set_theme(theme)
            with self.subTest(theme=theme):
                with self.at(12, 25):
                    self.assertThemeAnnounced(announced)
                with self.at(6, 1):
                    self.assertThemeAnnounced(False)

    def test_not_announced_to_anonymous(self):
        with self.at(12, 25):
            self.assertThemeAnnounced(False)

    def test_not_announced_if_a_theme_is_forced(self):
        self.set_theme("style")
        with self.at(12, 25), override_settings(THEMES={**settings.THEMES, "FORCED": "style"}):
            self.assertThemeAnnounced(False)

    def test_not_announced_once_dismissed(self):
        self.set_theme("style")
        self.client.cookies["seasonal_theme_dismissed"] = "1"
        with self.at(12, 25):
            self.assertThemeAnnounced(False)

    def test_forced_theme_prevails(self):
        with override_settings(THEMES={**settings.THEMES, "FORCED": "style_halloween"}), self.at(12, 25):
            self.assertThemeUsed("style_halloween")


class SmileyTests(TestCase):
    def test_smileys(self):
        with TemporaryDirectory() as static_root:
            smiley_dir = Path(static_root, "images", "smiley")
            smiley_dir.mkdir(parents=True)
            for name in ("lol.gif", "other.png"):
                (smiley_dir / name).touch()
            with override_settings(STATIC_ROOT=static_root, STATIC_URL="/static/"):
                self.assertEqual(
                    smiley("Hi :-) :lol: :other:"),
                    'Hi <img alt=":-)" src="/static/images/smiley/smile.gif"/> '
                    '<img alt=":lol:" src="/static/images/smiley/lol.gif"/> :other:',
                )

    def test_missing_directory(self):
        with override_settings(STATIC_ROOT="/nonexistent", STATIC_URL="/static/"):
            self.assertEqual(smiley(":lol: ;-)"), ':lol: <img alt=";-)" src="/static/images/smiley/wink.gif"/>')

    def test_emoticons_as_smileys(self):
        with override_settings(STATIC_ROOT="/nonexistent", STATIC_URL="/static/"):
            for code, name, _ in emoticon_list:
                with self.subTest(code=code):
                    self.assertEqual(
                        smiley(f"a {code} b"), f'a <img alt="{code}" src="/static/images/smiley/{name}.gif"/> b'
                    )

    @override_settings(EMOTICONS_AS_EMOJIS=True)
    def test_emoticons_as_emojis(self):
        with override_settings(STATIC_ROOT="/nonexistent"):
            # The longer emoticons are not mistaken for those they contain
            self.assertEqual(smiley(":-( :-(( :'( :'(("), "🙁 😡 😥 😭")
            for code, _, emoji in emoticon_list:
                self.assertEqual(smiley(f"a {code} b"), f"a {emoji} b")

    def test_emoji_picker_has_the_same_emoticons(self):
        script = (settings.BASE_DIR / "commons/static/js/emoji-picker.js").read_text()
        for code, name, _ in emoticon_list:
            if code != "o_O":  # same smiley as "o.O"
                self.assertIn(f'"{name}": "{code}"', script)

    @override_settings(EMOTICONS_AS_EMOJIS=True)
    def test_code_is_not_converted(self):
        for template, text, expected in (
            (
                "{% load markup_bbcode smiley %}{{ text|bbcode|smiley }}",
                ":-) [code]:-)[/code] :-D [code]\n:-)\n8-)\n[/code] ;-)",
                "🙂 <code>:-)</code> 😁 <pre><code>:-)<br/>8-)</code></pre> 😉",
            ),
            (
                "{% load markup_markdown smiley %}{{ text|markdown|smiley }}",
                ":-) `:-)` ;-)",
                "<p>🙂 <code>:-)</code> 😉</p>",
            ),
        ):
            with self.subTest(template=template):
                self.assertEqual(Template(template).render(Context({"text": text})), expected)

    @override_settings(EMOTICONS_AS_EMOJIS=True)
    def test_apostrophes(self):
        # As in the private messages and in the minichat
        for urlize in (
            "{% load smiley %}{{ text|urlize|smiley }}",
            "{% load minichat smiley %}{{ text|urlize3|smiley }}",
        ):
            with self.subTest(template=urlize):
                rendered = Template(urlize).render(Context({"text": "l'eau :'( :'(( <b>\"&#x27;"}))
                self.assertEqual(rendered, "l'eau 😥 😭 &lt;b&gt;&quot;&amp;#x27;")


class SearchFormTests(TestCase):
    def test_target_is_an_integer(self):
        form = SearchForm({"query_text": "lex", "target": "2"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["target"], 2)
        self.assertIn("target", SearchForm({"query_text": "lex", "target": "99"}).errors)

    def test_query_text(self):
        form = SearchForm({"query_text": "  lex  ", "target": "0"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["query_text"], "lex")
        for query in ["", "   "]:
            form = SearchForm({"query_text": query, "target": "0"})
            self.assertEqual(form.errors["query_text"], ["Ce champ est obligatoire."])

    def test_default_dates(self):
        with mock.patch.object(forms_search, "today", return_value=datetime.date(2024, 2, 28)):
            form = SearchForm({"query_text": "lex", "target": "0"})
            self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["date_start"], datetime.date.min)
        self.assertEqual(form.cleaned_data["date_end"], datetime.date(2024, 2, 29))

    def test_given_dates(self):
        form = SearchForm({"query_text": "lex", "target": "0", "date_start": "2020-01-02", "date_end": "2021-03-04"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["date_start"], datetime.date(2020, 1, 2))
        self.assertEqual(form.cleaned_data["date_end"], datetime.date(2021, 3, 4))

    def test_author_widget(self):
        self.assertEqual(SearchForm().fields["author"].widget.attrs["data-suggest-url"], reverse("profile_api_list"))


# Isolated from the Redis cache, shared with the other test processes and with the development site
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "world-days-tests"}}
)
class WorldDaysTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        cache.clear()

    def days_at(self, month, day, year=2027):
        with mock.patch("commons.templatetags.world_days.today", return_value=datetime.date(year, month, day)):
            return world_days()

    def sidebar_at(self, month, day):
        today = datetime.date(2027, month, day)
        with (
            mock.patch("commons.templatetags.world_days.today", return_value=today),
            mock.patch("profile.templatetags.birthday.current_date", return_value=today),
        ):
            return self.client.get(reverse("homepage"))

    def test_data(self):
        with WORLD_DAYS_PATH.open(encoding="utf-8", newline="") as csv_file:
            for row in csv.DictReader(csv_file):
                with self.subTest(row=row):
                    datetime.date(2028, int(row["mois"]), int(row["jour"]))  # ValueError if the date does not exist
                    self.assertTrue(row["titre"])
                    self.assertRegex(row["lien"], r"^https://www\.journee-mondiale\.com/\d+/[a-z0-9-]+\.htm$")

    def test_same_days_every_year(self):
        self.assertEqual(self.days_at(5, 25)[0]["title"], "Journée mondiale de la serviette")
        self.assertEqual(self.days_at(5, 25, 2027), self.days_at(5, 25, 2030))

    def test_file_is_read_once_a_day(self):
        with mock.patch("commons.templatetags.world_days.read_world_days", wraps=read_world_days) as read:
            for _ in range(2):
                self.days_at(5, 25)
            self.assertEqual(read.call_count, 1)
            # Including when there is no world day
            for _ in range(2):
                self.days_at(12, 25)
            self.assertEqual(read.call_count, 2)

    def test_day_without_world_day(self):
        self.assertEqual(self.days_at(12, 25), [])

    def test_sidebar_is_public(self):
        response = self.sidebar_at(5, 25)
        self.assertContains(response, "<h2>Événements</h2>", html=True)
        self.assertContains(
            response,
            '<a href="https://www.journee-mondiale.com/323/journee-mondiale-de-la-serviette.htm">'
            "Journée mondiale de la serviette</a>",
            html=True,
        )

    @override_settings(WORLD_DAYS_ENABLED=False)
    def test_disabled(self):
        self.assertEqual(self.days_at(5, 25), [])
        self.assertNotContains(self.sidebar_at(5, 25), "Événements")

    def test_no_block_without_event(self):
        self.assertNotContains(self.sidebar_at(12, 25), "Événements")
