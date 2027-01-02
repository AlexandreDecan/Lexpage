"""
Selenium tests of the behaviours that rely on the frontend libraries (Bootstrap, jQuery and its plugins)
and that the other Selenium tests do not cover.
"""

import datetime
import time
from unittest import mock

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from blog.models import BlogPost
from board.models import Message as BoardMessage
from board.models import Thread
from helpers.selenium import EC, By, LexpageSeleniumTestCase, WebDriverWait, exceptions
from minichat.models import Message
from notifications.models import Notification


class FrontendSeleniumTests(LexpageSeleniumTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username="user1", email="user1@example.com", password="user1")

    def wait_for(self, css_selector):
        return WebDriverWait(self.selenium, self.timeout).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, css_selector))
        )


class MinichatMentionTests(FrontendSeleniumTests):
    """Tribute.js on the textarea of the minichat."""

    def setUp(self):
        super().setUp()
        for username in ("alice", "albert", "bob"):
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
        self.login()
        self.field = self.selenium.find_element(By.CSS_SELECTOR, ".minichat .input")

    def suggestions(self):
        self.wait_for(".tribute-container li")
        return [e.text for e in self.selenium.find_elements(By.CSS_SELECTOR, ".tribute-container li")]

    def test_suggests_usernames_after_at_sign(self):
        self.field.send_keys("Salut @al")
        self.assertCountEqual(self.suggestions(), ["@albert", "@alice"])

    def test_selecting_a_suggestion_completes_the_message(self):
        self.field.send_keys("Salut @alic")
        self.assertEqual(self.suggestions(), ["@alice"])
        self.selenium.find_element(By.CSS_SELECTOR, ".tribute-container li").click()
        self.assertEqual(self.field.get_attribute("value"), "Salut @alice ")

    def test_enter_selects_without_posting(self):
        Message.objects.all().delete()
        self.field.send_keys("Salut @alic")
        self.assertEqual(self.suggestions(), ["@alice"])
        self.field.send_keys(Keys.ENTER)
        WebDriverWait(self.selenium, self.timeout).until(lambda _: self.field.get_attribute("value") == "Salut @alice ")
        self.sleep(1)
        self.assertFalse(Message.objects.exists())

        # The menu is closed: Enter now posts the message
        self.field.send_keys("ça va ?", Keys.ENTER)
        WebDriverWait(self.selenium, self.timeout).until(lambda _: Message.objects.exists())
        self.assertEqual(Message.objects.get().text, "Salut @alice ça va ?")

    def test_enter_posts_without_suggestion(self):
        Message.objects.all().delete()
        self.field.send_keys("Salut @zzz", Keys.ENTER)
        WebDriverWait(self.selenium, self.timeout).until(lambda _: Message.objects.exists())
        self.assertEqual(Message.objects.get().text, "Salut @zzz")

    def test_no_suggestion_without_at_sign(self):
        self.field.send_keys("Salut ali")
        self.sleep(1)
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".tribute-container li")), 0)


class MentionAutocompleteTests(FrontendSeleniumTests):
    """Tribute.js on the textarea of the board."""

    def setUp(self):
        super().setUp()
        for username in ("alice", "albert", "bob"):
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
        self.login()
        self.go(reverse("board_create"))
        self.field = self.selenium.find_element(By.CSS_SELECTOR, "form.form textarea[data-mention-url]")

    def suggestions(self):
        self.wait_for(".tribute-container li")
        return [e.text for e in self.selenium.find_elements(By.CSS_SELECTOR, ".tribute-container li")]

    def test_suggests_usernames_after_at_sign(self):
        self.field.send_keys("Salut @al")
        self.assertCountEqual(self.suggestions(), ["@albert", "@alice"])

    def test_selecting_a_suggestion_completes_the_word(self):
        self.field.send_keys("Salut\n@alic")
        self.assertEqual(self.suggestions(), ["@alice"])
        self.field.send_keys(Keys.ENTER)
        self.sleep(0.05)  # Let Tribute.js complete the word
        self.assertEqual(self.field.get_attribute("value"), "Salut\n@alice ")

    def test_completes_the_word_under_the_caret(self):
        self.field.send_keys("et la suite")
        self.field.send_keys(Keys.HOME, "@bo")
        self.assertEqual(self.suggestions(), ["@bob"])
        self.selenium.find_element(By.CSS_SELECTOR, ".tribute-container li").click()
        self.assertEqual(self.field.get_attribute("value"), "@bob et la suite")

    def test_no_suggestion_without_at_sign(self):
        self.field.send_keys("Salut ali")
        self.sleep(1)
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".tribute-container li")), 0)


class SuggestionTests(FrontendSeleniumTests):
    """Tribute.js on the fields that contain usernames or tags."""

    def setUp(self):
        super().setUp()
        for username in ("alice", "albert", "bob"):
            User.objects.create_user(username=username, email=f"{username}@example.com", password=username)
        self.login()

    def open(self, url_name, field_id):
        self.go(reverse(url_name))
        self.field = self.selenium.find_element(By.ID, field_id)

    def assertSuggestions(self, expected):
        # Read at once, because the menu is redrawn after each character
        script = "return [...document.querySelectorAll('.tribute-container li')].map(li => li.textContent);"
        WebDriverWait(self.selenium, self.timeout).until(lambda _: self.selenium.execute_script(script) == expected)

    def assertFieldValue(self, value):
        WebDriverWait(self.selenium, self.timeout).until(lambda _: self.field.get_attribute("value") == value)

    def test_recipients(self):
        self.open("messaging_create", "id_recipients")
        self.field.send_keys("al")
        self.wait_for(".tribute-container li:nth-child(2)")  # albert and alice, in any order
        self.field.send_keys("ic")
        self.assertSuggestions(["alice"])
        self.field.send_keys(Keys.ENTER)
        self.assertFieldValue("alice ")
        self.field.send_keys("bo")
        self.assertSuggestions(["bob"])
        self.selenium.find_element(By.CSS_SELECTOR, ".tribute-container li").click()
        self.assertFieldValue("alice bob ")

    def test_author(self):
        self.open("search", "id_author")
        self.field.send_keys("bo")
        self.assertSuggestions(["bob"])
        self.field.send_keys(Keys.ENTER)
        self.assertFieldValue("bob")

    def test_tags(self):
        for i, tags in enumerate(["python django", "python", "pypi"]):
            BlogPost.objects.create(
                title=f"Billet {i}",
                author=self.user,
                tags=tags,
                abstract="Résumé",
                status=BlogPost.STATUS_PUBLISHED,
                date_published=timezone.now(),
            )
        self.open("blog_tags", "id_tags")
        self.field.send_keys("jeu ")
        self.sleep(0.05)  # Let Tribute.js handle the end of the word
        self.field.send_keys("py")
        self.assertSuggestions(["python (2)", "pypi (1)"])
        self.field.send_keys(Keys.ENTER)
        self.assertFieldValue("jeu python ")


class TagCloudTests(FrontendSeleniumTests):
    """Cloud of tags on the list of tags."""

    def setUp(self):
        super().setUp()
        for i, tags in enumerate(["python django", "python", "python linux"]):
            BlogPost.objects.create(
                title=f"Billet {i}",
                author=self.user,
                tags=tags,
                abstract="Résumé",
                status=BlogPost.STATUS_PUBLISHED,
                date_published=timezone.now(),
            )
        self.go(reverse("blog_tags"))

    def read_tag_sizes(self):
        return self.selenium.execute_script(
            "var sizes = {};"
            "document.querySelectorAll('#tag_list a[data-tag]').forEach(function (a) {"
            "  sizes[a.dataset.tag] = parseFloat(getComputedStyle(a).fontSize);"
            "});"
            "return sizes;"
        )

    def test_tags_are_sized_by_popularity(self):
        sizes = self.read_tag_sizes()
        self.assertEqual(set(sizes), {"python", "django", "linux"})
        self.assertGreater(sizes["python"], sizes["django"])
        self.assertEqual(sizes["django"], sizes["linux"])

    def test_clicking_a_tag_toggles_it_in_the_search_field(self):
        tag = self.selenium.find_element(By.CSS_SELECTOR, "#tag_list a[data-tag='django']")
        field = self.selenium.find_element(By.ID, "id_tags")

        tag.click()
        self.assertEqual(field.get_attribute("value").strip(), "django")
        tag.click()
        self.assertEqual(field.get_attribute("value").strip(), "")


class TooltipTests(FrontendSeleniumTests):
    """Bootstrap tooltips, activated by scripts.js."""

    def test_tooltip_shown_on_hover(self):
        self.go()
        archives = self.selenium.find_element(By.CSS_SELECTOR, ".minichat h2 a[data-bs-toggle='tooltip']")
        ActionChains(self.selenium).move_to_element(archives).perform()

        tooltip = self.wait_for(".tooltip.show")
        self.assertEqual(tooltip.text, "Archives")


class NavbarTests(FrontendSeleniumTests):
    """Bootstrap navbar: menus open on hover or with a click, and the navbar hides when scrolling down."""

    def move_to(self, element):
        ActionChains(self.selenium).move_to_element(element).perform()

    def assertOpened(self, *names):
        menus = self.selenium.find_elements(By.CSS_SELECTOR, "#navbar .dropdown")
        WebDriverWait(self.selenium, self.timeout).until(
            lambda _: (
                [
                    menu.find_element(By.CSS_SELECTOR, ".dropdown-toggle").text.strip()
                    for menu in menus
                    if menu.find_element(By.CSS_SELECTOR, ".dropdown-menu").is_displayed()
                ]
                == list(names)
            )
        )

    def test_menus(self):
        """
        A menu opens on hover until the pointer leaves it, or with a click until another one.
        """
        self.go()
        posts, board = self.selenium.find_elements(By.CSS_SELECTOR, "#navbarA-collapse .dropdown-toggle")[:2]
        # An element far from the menus (they may cover the first title of the page)
        outside = self.selenium.find_element(By.CSS_SELECTOR, ".minichat h2")

        self.move_to(posts)
        self.assertOpened("Billets")
        self.move_to(self.selenium.find_element(By.LINK_TEXT, "Liste des billets"))
        self.assertOpened("Billets")
        self.move_to(board)
        self.assertOpened("Discussions")
        self.move_to(outside)
        self.assertOpened()

        # It stays open when the pointer leaves it, even to another menu
        posts.click()
        self.assertOpened("Billets")
        self.move_to(board)
        self.assertOpened("Billets")
        self.move_to(outside)
        self.assertOpened("Billets")
        outside.click()
        self.assertOpened()

        # A second click closes it, although the pointer is still over it, and it can be opened on hover again
        posts.click()
        self.assertOpened("Billets")
        posts.click()
        self.assertOpened()
        self.move_to(outside)
        self.move_to(posts)
        self.assertOpened("Billets")

        # A click on another menu replaces it
        posts.click()
        board.click()
        self.assertOpened("Discussions")
        ActionChains(self.selenium).send_keys(Keys.ESCAPE).perform()
        self.assertOpened()

    def test_navbar_hides_on_scroll_down_and_shows_on_scroll_up(self):
        self.go()
        self.selenium.execute_script("document.body.style.minHeight = '5000px';")
        navbar = self.selenium.find_element(By.ID, "navbar")

        self.selenium.execute_script("window.scrollTo(0, 1000);")
        WebDriverWait(self.selenium, self.timeout).until(lambda _: "navbar-hidden" in navbar.get_attribute("class"))

        self.selenium.execute_script("window.scrollTo(0, 500);")
        WebDriverWait(self.selenium, self.timeout).until(lambda _: "navbar-hidden" not in navbar.get_attribute("class"))


class MobileNavbarTests(FrontendSeleniumTests):
    """Navbar on small screens: the menu of the site is at the left, the bell and the account are at the right."""

    TOGGLES = {
        "site": ".navbar-toggler",
        "notifications": "#notifications_toggle",
        "account": ".account .dropdown-toggle",
    }
    MENUS = {
        "site": "#navbarA-collapse.show",
        "notifications": ".notifications .list.show",
        "account": ".account .dropdown-menu.show",
    }

    def setUp(self):
        super().setUp()
        size = self.selenium.get_window_size()
        self.addCleanup(self.selenium.set_window_size, size["width"], size["height"])
        self.selenium.set_window_size(500, 900)

    def position(self, css_selector):
        return self.selenium.find_element(By.CSS_SELECTOR, css_selector).rect["x"]

    def click(self, css_selector):
        self.wait_for(css_selector).click()

    def assertOpened(self, *names):
        for name, css_selector in self.MENUS.items():
            with self.subTest(menu=name):
                condition = EC.visibility_of_element_located((By.CSS_SELECTOR, css_selector))
                wait = WebDriverWait(self.selenium, self.timeout)
                (wait.until if name in names else wait.until_not)(condition)
        # Bootstrap ignores the clicks during the animation of the menu of the site
        WebDriverWait(self.selenium, self.timeout).until_not(
            EC.presence_of_element_located((By.CSS_SELECTOR, "#navbar .collapsing"))
        )

    def test_menus(self):
        Notification.objects.create(recipient=self.user, app="test", key="1", title="Bonjour")
        self.login()
        self.wait_for(self.TOGGLES["notifications"])
        selectors = [self.TOGGLES["site"], ".navbar .brand", self.TOGGLES["notifications"], self.TOGGLES["account"]]
        positions = [self.position(selector) for selector in selectors]
        self.assertEqual(positions, sorted(positions))

        # Each menu replaces the previous one
        for name in ("account", "site", "notifications", "account", "notifications", "site"):
            self.click(self.TOGGLES[name])
            self.assertOpened(name)

        # They stay open when the pointer moves, until a click on their button or elsewhere, or Escape
        outside = self.selenium.find_element(By.CSS_SELECTOR, ".minichat h2")
        self.click(self.TOGGLES["site"])
        self.assertOpened()
        for name in self.TOGGLES:
            for close in (
                lambda name=name: self.click(self.TOGGLES[name]),
                outside.click,
                ActionChains(self.selenium).send_keys(Keys.ESCAPE).perform,
            ):
                self.click(self.TOGGLES[name])
                self.assertOpened(name)
                ActionChains(self.selenium).move_to_element(outside).perform()
                self.assertOpened(name)
                close()
                self.assertOpened()

    def test_account_menu(self):
        self.login()
        self.click(self.TOGGLES["account"])
        self.assertIn("Voir mon profil", self.wait_for(self.MENUS["account"]).text)
        navbar = self.selenium.find_element(By.ID, "navbar")
        self.assertLess(navbar.size["height"], 60)  # the menu is below the navbar, not in it

    def test_logged_out(self):
        self.go()
        self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, self.TOGGLES["account"]), [])
        self.click(self.TOGGLES["site"])
        self.assertIn("Discussions", self.wait_for(self.MENUS["site"]).text)
        with self.wait_for_page_load():
            self.click(".account .nav-link")
        self.assertTrue(self.selenium.current_url.endswith(reverse("auth_login")))
        with self.wait_for_page_load():
            self.click(".navbar .brand")
        self.assertEqual(self.selenium.current_url, self.live_server_url + reverse("homepage"))


class ContribMessageTests(FrontendSeleniumTests):
    """Bootstrap alerts, rendered by the contrib_message Nunjucks template."""

    def test_message_can_be_dismissed(self):
        self.go()
        self.selenium.execute_script("contrib_message('info', 'Bonjour');")
        alert = self.wait_for(".contrib-messages .alert-info")
        self.assertIn("Bonjour", alert.text)

        alert.find_element(By.CSS_SELECTOR, ".btn-close").click()
        WebDriverWait(self.selenium, self.timeout).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, ".contrib-messages .alert-info"))
        )


class SeasonalThemeAnnouncementTests(FrontendSeleniumTests):
    """Announcement of the seasonal theme, to the members who chose another theme."""

    def setUp(self):
        super().setUp()
        self.user.profile.theme = "style"
        self.user.profile.save()

        patcher = mock.patch("helpers.themes.today", return_value=datetime.date(2026, 10, 31))
        patcher.start()
        self.addCleanup(patcher.stop)
        # The browser is shared by the tests
        self.addCleanup(self.selenium.delete_cookie, "seasonal_theme_dismissed")

    def test_announcement_stays_dismissed(self):
        self.login()
        announcement = self.wait_for("#seasonal-theme")
        self.assertIn("Halloween", announcement.text)

        # It comes back as long as it is not dismissed
        self.go(reverse("board_latests"))
        self.wait_for("#seasonal-theme .btn-close").click()
        WebDriverWait(self.selenium, self.timeout).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, "#seasonal-theme"))
        )

        for name in ("board_latests", "homepage", "profile_edit"):
            with self.subTest(page=name):
                self.go(reverse(name))
                self.wait_for(".navbar .account")
                self.assertEqual(self.selenium.find_elements(By.ID, "seasonal-theme"), [])

        # Not a session cookie: it is still there after the browser is closed, until the end of the period
        cookie = self.selenium.get_cookie("seasonal_theme_dismissed")
        self.assertGreater(cookie["expiry"], time.time() + datetime.timedelta(days=6).total_seconds())


class MarkupToolbarTests(FrontendSeleniumTests):
    """Markup toolbar (markup.js) of the blog post form."""

    def setUp(self):
        super().setUp()
        self.login()
        self.go(reverse("blog_draft_create"))
        self.textarea = self.selenium.find_element(By.ID, "id_abstract")
        self.toolbar = self.textarea.find_element(
            By.XPATH, "preceding-sibling::div[contains(@class, 'markup-toolbar')]"
        )

    def test_bold_button_inserts_markdown(self):
        self.textarea.send_keys("Bonjour")
        self.scroll_to(self.toolbar)
        self.toolbar.find_element(By.CSS_SELECTOR, ".fa-bold").click()
        self.assertIn("**", self.textarea.get_attribute("value"))

    def test_toolbar_is_compact_on_small_screens(self):
        bold = self.toolbar.find_element(By.CSS_SELECTOR, ".fa-bold")
        code = self.toolbar.find_element(By.CSS_SELECTOR, ".fa-code")
        toggle = self.toolbar.find_element(By.CSS_SELECTOR, ".markup-toolbar-toggle .btn")
        self.assertTrue(code.is_displayed())
        self.assertFalse(toggle.is_displayed())

        size = self.selenium.get_window_size()
        self.addCleanup(self.selenium.set_window_size, size["width"], size["height"])
        self.selenium.set_window_size(500, 900)
        WebDriverWait(self.selenium, self.timeout).until(EC.visibility_of(toggle))
        self.assertTrue(bold.is_displayed())
        self.assertFalse(code.is_displayed())

        self.scroll_to(self.toolbar)
        toggle.click()
        self.assertTrue(code.is_displayed())
        toggle.click()
        self.assertFalse(code.is_displayed())

    def test_preview_button_toggles_the_preview(self):
        self.textarea.send_keys("**Bonjour**")
        preview_button = self.toolbar.find_element(By.CSS_SELECTOR, ".fa-eye")
        self.scroll_to(self.toolbar)

        preview_button.click()
        preview = self.wait_for(".markup-preview strong")
        self.assertEqual(preview.text, "Bonjour")
        self.assertFalse(self.textarea.is_displayed())

        preview_button.click()
        WebDriverWait(self.selenium, self.timeout).until(EC.visibility_of(self.textarea))
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, ".markup-preview")), 0)


class EmbedTests(FrontendSeleniumTests):
    """[embed] tag, whose links are replaced by a player. The answers of noembed.com are simulated."""

    URL = "https://video.example.com/watch?v=1&t=2"
    IFRAME = '<iframe src="https://video.example.com/embed/1" onload="window.hacked = true"></iframe>'

    def setUp(self):
        super().setUp()
        self.login()
        self.selenium.get(self.live_server_url + reverse("board_create"))

    def preview(self, content, answer):
        """Display the preview of content. answer is the answer of noembed.com, or None if the request fails."""
        self.selenium.execute_script(
            """
            const answer = arguments[1];
            window.requested = [];
            $.getJSON = (url, data) => {
                window.requested.push(data.url);
                return answer ? $.Deferred().resolve(answer) : $.Deferred().reject();
            };
            const target = $("<div id='embed-test'>").prependTo(".pagecontent");
            preview_markup(arguments[2], arguments[0], target);
            """,
            content,
            answer,
            reverse("markup_preview", kwargs={"markup": "bbcode"}),
        )
        return self.wait_for("#embed-test :is(iframe, a.oembed, .spoiler)")

    def test_player_replaces_the_link(self):
        html = self.IFRAME + "<script>window.hacked = true</script>"
        player = self.preview(
            f"[embed]{self.URL}[/embed]", {"html": html, "title": "Une vidéo", "width": 200, "height": 100}
        )
        self.assertEqual(player.tag_name, "iframe")
        self.assertEqual(player.get_attribute("src"), "https://video.example.com/embed/1")
        self.assertEqual(player.get_attribute("title"), "Une vidéo")
        self.assertEqual(player.get_attribute("referrerPolicy"), "strict-origin-when-cross-origin")
        self.assertAlmostEqual(player.size["width"] / player.size["height"], 2, places=1)
        self.assertEqual(self.selenium.execute_script("return window.requested"), [self.URL])
        self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, "#embed-test a.oembed"), [])
        # Nothing else than the address of the player is taken from the answer
        self.assertIsNone(self.selenium.execute_script("return window.hacked"))

    def test_unsafe_player_is_ignored(self):
        link = self.preview(
            f"[embed]{self.URL}[/embed]", {"html": '<iframe src="javascript:parent.hacked = true"></iframe>'}
        )
        self.assertEqual(link.tag_name, "a")
        self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, "#embed-test iframe"), [])

    def test_thumbnail_without_player(self):
        link = self.preview(f"[embed]{self.URL}[/embed]", {"thumbnail_url": "https://video.example.com/1.jpg"})
        self.assertEqual(link.get_attribute("href"), self.URL)
        image = link.find_element(By.TAG_NAME, "img")
        self.assertEqual(image.get_attribute("src"), "https://video.example.com/1.jpg")

    def test_link_is_kept_when_there_is_no_answer(self):
        for answer in (None, {"error": "no matching providers found"}):
            with self.subTest(answer=answer):
                self.selenium.execute_script("$('#embed-test').remove()")
                link = self.preview(f"[embed]{self.URL}[/embed]", answer)
                self.assertEqual(link.tag_name, "a")
                self.assertEqual(link.text, self.URL)

    def test_link_is_kept_in_a_spoiler(self):
        self.preview(f"[spoiler][embed]{self.URL}[/embed][/spoiler]", {"html": self.IFRAME})
        self.assertEqual(self.selenium.execute_script("return window.requested"), [])
        self.assertEqual(len(self.selenium.find_elements(By.CSS_SELECTOR, "#embed-test .spoiler a.oembed")), 1)


class EmojiPickerTests(FrontendSeleniumTests):
    """Emoji picker of the markup toolbars (emoji-picker.js), and the database of emoji-picker-element."""

    def setUp(self):
        super().setUp()
        self.login()
        # The most used emojis and the skin tone are kept by the browser
        self.selenium.execute_script("indexedDB.deleteDatabase('emoji-picker-element-fr')")

    def open_picker(self, url, field):
        self.go(url)
        self.textarea = self.selenium.find_element(By.ID, field)
        self.button = self.textarea.find_element(
            By.XPATH, "preceding-sibling::div[contains(@class, 'markup-toolbar')]"
        ).find_element(By.CSS_SELECTOR, ".markup-emoji-button")
        self.scroll_to(self.button)
        self.button.click()
        self.wait_for(".emoji-list button, .emoji-list p")
        return self.wait_for(".emoji-picker")

    def click_in(self, picker, css_selector):
        # Elements are redrawn when another category is displayed
        WebDriverWait(self.selenium, self.timeout, ignored_exceptions=[exceptions.WebDriverException]).until(
            lambda _: picker.find_element(By.CSS_SELECTOR, css_selector).click() or True
        )

    def assertPickerClosed(self):
        WebDriverWait(self.selenium, self.timeout).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, ".emoji-popup"))
        )

    def test_markdown_inserts_an_emoji(self):
        picker = self.open_picker(reverse("blog_draft_create"), "id_abstract")
        self.click_in(picker, ".emoji-list button[title='visage rieur']")
        self.assertEqual(self.textarea.get_attribute("value"), "😀")

    def test_markdown_has_no_smiley(self):
        picker = self.open_picker(reverse("blog_draft_create"), "id_abstract")
        self.wait_for(".emoji-frequent button")
        self.assertEqual(picker.find_elements(By.CSS_SELECTOR, "[data-group='smileys'], .emoji-smiley"), [])

    def test_bbcode_inserts_a_smiley(self):
        picker = self.open_picker(reverse("board_create"), "id_text")
        self.click_in(picker, ".emoji-list button[title='lol']")
        self.assertEqual(self.textarea.get_attribute("value"), ":lol: ")

    def test_bbcode_inserts_an_emoticon(self):
        picker = self.open_picker(reverse("board_create"), "id_text")
        self.click_in(picker, ".emoji-list button[title='smile']")
        self.assertEqual(self.textarea.get_attribute("value"), ":-) ")

    def test_frequent_emojis(self):
        def get_names():
            self.wait_for(".emoji-frequent button")
            buttons = self.selenium.find_elements(By.CSS_SELECTOR, ".emoji-frequent button")
            return [button.get_attribute("title") for button in buttons]

        picker = self.open_picker(reverse("board_create"), "id_text")
        self.assertEqual(get_names()[:3], ["smile", "wink", "bigsmile"])

        # The ones of the user come first
        self.click_in(picker, ".emoji-list button[title='applause']")
        self.button.click()
        self.assertPickerClosed()
        self.button.click()
        self.assertEqual(get_names()[:3], ["applause", "smile", "wink"])

    def test_categories(self):
        picker = self.open_picker(reverse("board_create"), "id_text")
        self.click_in(picker, "[data-group='3']")
        self.click_in(picker, ".emoji-list button[title='tête de singe']")
        self.assertEqual(self.textarea.get_attribute("value"), "🐵")

    def test_search_does_not_send_the_form(self):
        picker = self.open_picker(reverse("board_create"), "id_text")
        search = picker.find_element(By.CSS_SELECTOR, ".emoji-search")
        search.send_keys("zzzzz")
        self.wait_for(".emoji-list p")
        search.clear()
        search.send_keys("licorne")
        self.wait_for(".emoji-list button[title*='licorne']")
        search.send_keys(Keys.ENTER)
        self.assertEqual(self.textarea.get_attribute("value"), "🦄")

    def test_skin_tone_is_kept(self):
        def select_thumb():
            self.click_in(self.wait_for(".emoji-picker"), "[data-group='1']")
            self.click_in(self.wait_for(".emoji-picker"), ".emoji-list button[title='pouce vers le bas']")

        picker = self.open_picker(reverse("board_create"), "id_text")
        self.click_in(picker, ".emoji-tone")
        self.click_in(picker, ".emoji-tones button[title='Moyen']")
        select_thumb()
        # Kept when the picker is opened again
        self.button.click()
        self.assertPickerClosed()
        self.button.click()
        select_thumb()
        self.assertEqual(self.textarea.get_attribute("value"), "👎🏽👎🏽")

    def test_picker_is_above_the_toolbar(self):
        # The page with the least room above the toolbar
        thread = Thread.objects.create(title="Test", slug="test")
        BoardMessage(author=self.user, thread=thread, text="Hello").save()
        url = reverse("board_thread_reply", kwargs={"thread": thread.pk})
        self.go(url)
        position = self.selenium.find_element(By.ID, "id_text").rect["y"]

        self.open_picker(url, "id_text")
        popup = self.selenium.find_element(By.CSS_SELECTOR, ".emoji-popup-content").rect
        toolbar = self.selenium.find_element(By.CSS_SELECTOR, ".markup-toolbar").rect
        self.assertGreaterEqual(popup["y"], 0)
        # Over the navbar: the categories can be clicked
        self.click_in(self.selenium, ".emoji-tabs [data-group='3']")
        self.wait_for(".emoji-list button[title='tête de singe']")
        self.assertLessEqual(popup["y"] + popup["height"], toolbar["y"] + 1)

        # Not wider than the buttons of the toolbar
        groups = self.selenium.find_elements(
            By.CSS_SELECTOR, ".markup-toolbar > .btn-group:not(.markup-toolbar-toggle)"
        )
        self.assertGreaterEqual(popup["x"], groups[0].rect["x"] - 1)
        self.assertLessEqual(popup["x"] + popup["width"], groups[-1].rect["x"] + groups[-1].rect["width"] + 1)
        self.assertAlmostEqual(self.textarea.rect["y"], position, delta=1)

    def test_other_buttons_can_be_clicked_while_the_picker_is_open(self):
        self.open_picker(reverse("board_create"), "id_text")
        submit = self.selenium.find_element(By.CSS_SELECTOR, "form.form button[type=submit]")
        self.scroll_to(submit)
        # The browser refuses the empty form, and gives the focus to its first field
        submit.click()
        self.assertEqual(self.selenium.switch_to.active_element.get_attribute("name"), "title")

    def test_picker_stays_open_until_it_is_closed(self):
        picker = self.open_picker(reverse("board_create"), "id_text")
        self.click_in(picker, ".emoji-list button[title='lol']")
        self.click_in(picker, ".emoji-list button[title='smile']")
        self.assertEqual(self.textarea.get_attribute("value"), ":lol: :-) ")
        outside = self.selenium.find_element(By.CSS_SELECTOR, ".minichat h2")
        self.scroll_to(outside)
        outside.click()
        self.assertTrue(picker.is_displayed())

        self.scroll_to(self.button)
        self.button.click()
        self.assertPickerClosed()

        self.button.click()
        self.wait_for(".emoji-picker")
        ActionChains(self.selenium).send_keys(Keys.ESCAPE).perform()
        self.assertPickerClosed()
