import datetime
import sys
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from events.csv_format import dump_events
from events.models import Event, validate_dates
from events.templatetags.events import almanac, birthdays, registration_anniversaries
from notifications.models import Notification
from profile.models import Profile


@override_settings(SITE_NAME="Lexpage", SITE_BIRTHDATE=datetime.date(1996, 4, 21))
class BirthdayTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Profile.objects.update(birthdate=None)

    def birthdays_at(self, today, with_members=True):
        with patch("events.templatetags.events.current_date", return_value=today):
            return [(b["name"], b["age"], b["days"]) for b in birthdays(with_members)]

    def set_birthdate(self, *date):
        Profile.objects.filter(user__username="user1").update(birthdate=datetime.date(*date))

    def test_yesterday_today_tomorrow(self):
        self.set_birthdate(1981, 12, 16)
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 14)), [])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 15)), [("user1", 45, 1)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 16)), [("user1", 45, 0)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 17)), [("user1", 45, -1)])
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 18)), [])

    def test_around_new_year(self):
        # Tomorrow is next year's birthday
        self.set_birthdate(1981, 1, 1)
        self.assertEqual(self.birthdays_at(datetime.date(2026, 12, 31)), [("user1", 46, 1)])
        # Yesterday was last year's birthday
        self.set_birthdate(1981, 12, 31)
        self.assertEqual(self.birthdays_at(datetime.date(2027, 1, 1)), [("user1", 45, -1)])

    @override_settings(BIRTHDAYS_ENABLED=False)
    def test_disabled(self):
        self.set_birthdate(1985, 4, 21)
        self.assertEqual(self.birthdays_at(datetime.date(2027, 4, 21)), [])

    def test_leap_day(self):
        self.set_birthdate(2000, 2, 29)
        self.assertEqual(self.birthdays_at(datetime.date(2028, 3, 1)), [("user1", 28, -1)])

    def test_site(self):
        self.set_birthdate(1985, 4, 21)
        self.assertEqual(self.birthdays_at(datetime.date(2027, 4, 20)), [("Lexpage", 31, 1), ("user1", 42, 1)])
        self.assertEqual(self.birthdays_at(datetime.date(2027, 4, 21), with_members=False), [("Lexpage", 31, 0)])

    def test_sidebar(self):
        self.set_birthdate(1985, 4, 21)
        for day, site, member in (
            (20, "fêtera ses 31&nbsp;ans demain", "fêtera ses 42&nbsp;ans demain"),
            (21, "fête ses 31&nbsp;ans aujourd'hui", "fête ses 42&nbsp;ans aujourd'hui"),
            (22, "a fêté ses 31&nbsp;ans hier", "a fêté ses 42&nbsp;ans hier"),
        ):
            with (
                self.subTest(day=day),
                patch("events.templatetags.events.current_date", return_value=datetime.date(2027, 4, day)),
            ):
                self.client.logout()
                response = self.client.get(reverse("homepage"))
                self.assertContains(response, site)
                self.assertNotContains(response, member)  # The birthdates are only visible by the members
                self.client.login(username="user1", password="user1")
                response = self.client.get(reverse("homepage"))
                self.assertContains(response, site)
                self.assertContains(response, member)


@override_settings(SITE_NAME="Lexpage")
class RegistrationAnniversaryTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        User.objects.filter(username="user1").update(date_joined=datetime.datetime(2015, 3, 11, 23, 30))
        User.objects.exclude(username="user1").update(date_joined=datetime.datetime(2015, 3, 12))

    def anniversaries_at(self, today, last_visit):
        Profile.objects.filter(user__username="user1").update(last_visit=last_visit)
        with patch("events.templatetags.events.current_date", return_value=today):
            return [(user.username, years) for user, years in registration_anniversaries()]

    def test_every_five_years(self):
        for year, expected in ((2015, []), (2016, []), (2020, [("user1", 5)]), (2026, []), (2030, [("user1", 15)])):
            with self.subTest(year=year):
                today = datetime.date(year, 3, 11)
                self.assertEqual(self.anniversaries_at(today, datetime.datetime(year, 3, 1)), expected)

    @override_settings(REGISTRATION_ANNIVERSARIES_ENABLED=False)
    def test_disabled(self):
        self.assertEqual(self.anniversaries_at(datetime.date(2030, 3, 11), datetime.datetime(2030, 3, 1)), [])

    def test_only_this_day(self):
        for day in (10, 13):
            with self.subTest(day=day):
                last_visit = datetime.datetime(2030, 3, 1)
                self.assertEqual(self.anniversaries_at(datetime.date(2030, 3, day), last_visit), [])

    def test_only_active_users(self):
        today = datetime.date(2030, 3, 11)
        self.assertEqual(self.anniversaries_at(today, datetime.datetime(2029, 3, 11, 0, 0)), [("user1", 15)])
        self.assertEqual(self.anniversaries_at(today, datetime.datetime(2029, 3, 10, 23, 59)), [])
        self.assertEqual(self.anniversaries_at(today, None), [])

    def test_sidebar_is_public(self):
        Profile.objects.filter(user__username="user1").update(last_visit=datetime.datetime(2030, 3, 1))
        with patch("events.templatetags.events.current_date", return_value=datetime.date(2030, 3, 11)):
            response = self.client.get(reverse("homepage"))
        url = reverse("profile_show", args=["user1"])
        self.assertContains(
            response, f'<li><a href="{url}">user1</a>\u00a0: 15\u00a0ans sur Lexpage\u00a0!</li>', html=True
        )


class EventTests(TestCase):
    def test_validate_dates(self):
        for date in ("25/12", "29/02", "28/03/2027", "29/02/2028"):
            with self.subTest(date=date):
                validate_dates([date])
        for date in ("", "Noël", "1/5", "01-05", "30/02", "31/04/2027", "29/02/2027", "01/05/27", "12/25", "01/05/"):
            with self.subTest(date=date), self.assertRaises(ValidationError):
                validate_dates(["25/12", date])

    def test_next_date(self):
        cases = [
            (["25/12"], datetime.date(2027, 12, 25)),
            (["01/03"], datetime.date(2027, 3, 1)),  # Today
            (["28/02"], datetime.date(2028, 2, 28)),
            (["29/02"], datetime.date(2028, 2, 29)),
            (["13/04/2029", "28/03/2027", "16/04/2028"], datetime.date(2027, 3, 28)),
            (["28/02/2027"], None),
        ]
        with patch("events.models.today", return_value=datetime.date(2027, 3, 1)):
            for dates, expected in cases:
                with self.subTest(dates=dates):
                    self.assertEqual(Event(dates=dates).next_date(), expected)


class AlmanacTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Event.objects.create(title="Journée de la serviette", dates=["25/05"], url="https://example.org/serviette")
        Event.objects.create(title="Solstice", type=Event.TYPE_CALENDAR, dates=["25/05"])
        Event.objects.create(title="Pâques", type=Event.TYPE_FEAST, dates=["25/05/2027", "16/04/2028"])
        Event.objects.create(title="Masqué", dates=["25/05"], status=Event.STATUS_HIDDEN)
        Event.objects.create(title="Proposé", dates=["25/05"], status=Event.STATUS_PROPOSED)

    def titles_at(self, *date):
        with patch("events.templatetags.events.current_date", return_value=datetime.date(*date)):
            return [event.title for event in almanac()]

    def sidebar_at(self, *date):
        with patch("events.templatetags.events.current_date", return_value=datetime.date(*date)):
            return self.client.get(reverse("homepage"))

    def test_visible_events_sorted_by_type(self):
        self.assertEqual(self.titles_at(2027, 5, 25), ["Pâques", "Solstice", "Journée de la serviette"])

    def test_dates_with_and_without_year(self):
        self.assertEqual(self.titles_at(2028, 5, 25), ["Solstice", "Journée de la serviette"])
        self.assertEqual(self.titles_at(2028, 4, 16), ["Pâques"])
        self.assertEqual(self.titles_at(2027, 4, 16), [])

    def test_sidebar_is_public(self):
        response = self.sidebar_at(2027, 5, 25)
        self.assertContains(response, "<h2>Événements")
        self.assertContains(response, "<li>Pâques</li>", html=True)
        link = '<li><a href="https://example.org/serviette">Journée de la serviette</a></li>'
        self.assertContains(response, link, html=True)

    def test_no_block_without_event(self):
        self.assertNotContains(self.sidebar_at(2027, 12, 25), "Événements")

    @override_settings(ALMANAC_ENABLED=False)
    def test_disabled(self):
        self.assertEqual(self.titles_at(2027, 5, 25), [])


class ImportExportTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        self.easter = Event.objects.create(
            title="Pâques",
            type=Event.TYPE_FEAST,
            dates=["28/03/2027", "16/04/2028"],
            source="Calcul",
            status=Event.STATUS_HIDDEN,
        )

    def import_events(self, content, *args):
        output = StringIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "events.csv"
            path.write_text(content, encoding="utf-8")
            call_command("import_events", str(path), *args, stdout=output)
        return output.getvalue()

    def test_create_and_update(self):
        output = self.import_events("titre,type,dates\nNoël,Fête,25/12\nPâques,Fête,28/03/2027\n")
        self.assertIn("Created: Noël\n", output)
        self.assertIn("Updated: Pâques (dates)\n", output)
        christmas = Event.objects.get(title="Noël")
        self.assertEqual(
            (christmas.type, christmas.dates, christmas.status), (Event.TYPE_FEAST, ["25/12"], Event.STATUS_VISIBLE)
        )
        self.easter.refresh_from_db()
        self.assertEqual(self.easter.dates, ["28/03/2027"])
        # The columns which are not in the file are unchanged
        self.assertEqual((self.easter.source, self.easter.status), ("Calcul", Event.STATUS_HIDDEN))

    def test_dry_run(self):
        output = self.import_events("titre,dates\nNoël,25/12\n", "--dry-run")
        self.assertIn("Created: Noël", output)
        self.assertIn("nothing was saved", output)
        self.assertEqual(Event.objects.count(), 1)

    def test_invalid_file_is_rejected_as_a_whole(self):
        cases = [
            ("nom,dates\nNoël,25/12\n", "Invalid header"),
            ("", "Invalid header"),
            ("titre,dates\nNoël,25/12\nHalloween,31/02\n", "Line 3: .*« 31/02 »"),
            ("titre,dates\nNoël,25/12\nHalloween,\n", "Line 3"),
            ("titre,dates\nNoël,25/12\nHalloween\n", "Line 3: 2 columns expected"),
            ("titre,dates,type\nNoël,25/12,Fête\nHalloween,31/10,Fete\n", "Line 3: 'Fete' is not one of"),
            ("titre\nNoël\n", "Line 2"),  # A new event needs a date
        ]
        for content, message in cases:
            with self.subTest(content=content), self.assertRaisesRegex(CommandError, message):
                self.import_events(content)
        self.assertEqual(Event.objects.count(), 1)

    def test_exported_file_can_be_imported_from_stdin(self):
        Event.objects.create(title='Un "titre", avec virgule', dates=["01/04"], url="https://example.org/")
        self.client.login(username="admin", password="admin")
        response = self.client.post(
            reverse("admin:events_event_changelist"),
            {"action": "export", "_selected_action": list(Event.objects.values_list("pk", flat=True))},
        )
        self.assertEqual(response.content.decode("utf-8-sig"), dump_events(Event.objects.all()))

        expected = list(Event.objects.values("title", "type", "dates", "url", "source", "status"))
        Event.objects.all().delete()
        with patch.object(sys, "stdin", TextIOWrapper(BytesIO(response.content))):
            call_command("import_events", "-", stdout=StringIO())
        self.assertEqual(list(Event.objects.values("title", "type", "dates", "url", "source", "status")), expected)

    def test_base_file(self):
        call_command("import_events", stdout=StringIO())
        self.assertEqual(Event.objects.get(title="Noël").dates, ["25/12"])
        self.assertIn("28/03/2027", Event.objects.get(title="Pâques").dates)
        # An event hidden in the administration remains hidden
        self.assertEqual(Event.objects.get(title="Pâques").status, Event.STATUS_HIDDEN)
        output = StringIO()
        call_command("import_events", stdout=output)
        self.assertIn("0 created, 0 updated", output.getvalue())

    def test_admin_form(self):
        self.client.login(username="admin", password="admin")
        url = reverse("admin:events_event_add")
        data = {"title": "Ascension", "type": Event.TYPE_FEAST, "status": Event.STATUS_VISIBLE}
        response = self.client.post(url, data | {"dates": "06/05/2027, 31/02"})
        self.assertContains(response, "« 31/02 » n&#x27;est pas une date")
        self.client.post(url, data | {"dates": "06/05/2027, 25/05/2028"})
        self.assertEqual(Event.objects.get(title="Ascension").dates, ["06/05/2027", "25/05/2028"])


class EventListTests(TestCase):
    fixtures = ["devel"]

    def setUp(self):
        Event.objects.create(title="Journée du thé", dates=["21/05"], url="https://example.org/the")
        Event.objects.create(title="Ascension", type=Event.TYPE_FEAST, dates=["06/05/2027", "25/05/2028"])
        Event.objects.create(title="Solstice", type=Event.TYPE_CALENDAR, dates=["21/05"])
        Event.objects.create(title="Masqué", dates=["21/05"], status=Event.STATUS_HIDDEN)
        Event.objects.create(title="29 février", dates=["29/02"])

    def days_of(self, year, month):
        days = self.client.get(reverse("event_list", args=[year, month])).context["day_list"]
        return [(date, [event.title for event in events]) for date, events in days]

    def test_visible_events_by_day(self):
        self.assertEqual(
            self.days_of(2027, 5),
            [
                (datetime.date(2027, 5, 6), ["Ascension"]),
                (datetime.date(2027, 5, 21), ["Solstice", "Journée du thé"]),
            ],
        )
        self.assertEqual(
            self.days_of(2028, 5),
            [(datetime.date(2028, 5, 21), ["Solstice", "Journée du thé"]), (datetime.date(2028, 5, 25), ["Ascension"])],
        )
        self.assertEqual(self.days_of(2027, 2), [])
        self.assertEqual(self.days_of(2028, 2), [(datetime.date(2028, 2, 29), ["29 février"])])

    def test_page(self):
        url = reverse("event_list", args=[2027, 5])
        response = self.client.get(url)
        self.assertContains(response, "<h3>Mai 2027</h3>", html=True)
        self.assertContains(response, '<a href="https://example.org/the">Journée du thé</a>', html=True)
        # Only the events whose date changes show the year
        self.assertContains(response, '<li>Ascension <small class="text-muted">2027</small></li>', html=True)
        self.assertContains(response, '<small class="text-muted">2027</small>', count=1, html=True)
        for year, month in ((2028, 5), (2027, 1), (2027, 12)):
            self.assertContains(response, f'href="{reverse("event_list", args=[year, month])}"')
        self.assertNotContains(response, "event-form")
        self.client.login(username="user1", password="user1")
        self.assertContains(self.client.get(url), "event-form")

    def test_years(self):
        Event.objects.create(title="Éclipse", dates=["11/08/1999"])
        Event.objects.create(title="Concert", dates=["01/07/2019", "01/07/2040"])
        Event.objects.create(title="Secret", dates=["01/07/2020"], status=Event.STATUS_PROPOSED)

        # The past years that have events of their own, the next three ones, and the displayed one
        for displayed, others in ((2027, []), (2012, [2012]), (2035, [2035])):
            with self.subTest(displayed=displayed), patch("events.views.today", return_value=datetime.date(2027, 6, 1)):
                response = self.client.get(reverse("event_list", args=[displayed, 5]))
                self.assertEqual(
                    [date.year for date in response.context["year_list"]],
                    sorted([1999, 2019, 2027, 2028, 2029, 2030, *others]),
                )

    def test_current_month_by_default(self):
        today = timezone.now().date()
        self.assertRedirects(
            self.client.get(reverse("event_list")), reverse("event_list", args=[today.year, today.month])
        )

    def test_invalid_month(self):
        for year, month in ((2027, 0), (2027, 13), (0, 1), (10000, 1)):
            with self.subTest(year=year, month=month):
                self.assertEqual(self.client.get(reverse("event_list", args=[year, month])).status_code, 404)

    def test_links(self):
        # In the menu and in the block of the sidebar, including for visitors
        with patch("events.templatetags.events.current_date", return_value=datetime.date(2027, 5, 21)):
            response = self.client.get(reverse("homepage"))
        self.assertContains(response, f'href="{reverse("event_list")}"', count=2)

    @override_settings(ALMANAC_ENABLED=False)
    def test_disabled(self):
        url = reverse("event_list")
        self.assertEqual(self.client.get(reverse("event_list", args=[2027, 5])).status_code, 404)
        self.client.login(username="user1", password="user1")
        self.assertNotContains(self.client.get(reverse("homepage")), f'href="{url}"')


class EventProposalTests(TestCase):
    fixtures = ["devel"]

    url = reverse_lazy("event_list", args=[2027, 5])

    def setUp(self):
        self.admin = User.objects.get(username="admin")
        self.admin.groups.add(Group.objects.create(name="EventTeam"))
        Notification.objects.all().delete()
        self.client.login(username="user1", password="user1")

    def propose(self, **fields):
        fields = {"dates": "15/10", "title": "Journée <b>test</b>", "source": "https://example.org/", **fields}
        return self.client.post(self.url, fields)

    def test_login_required(self):
        self.client.logout()
        self.assertRedirects(self.propose(), f"{reverse('auth_login')}?next={self.url}")
        self.assertFalse(Event.objects.exists())

    def test_proposal(self):
        self.assertRedirects(self.propose(), f"{self.url}#top")
        event = Event.objects.get()
        self.assertEqual((event.status, event.type), (Event.STATUS_PROPOSED, Event.TYPE_DAY))
        self.assertEqual(event.source, "Proposé par user1 : https://example.org/")

        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.admin)
        self.assertIn("<em>Journée &lt;b&gt;test&lt;/b&gt;</em> proposé par user1", notification.description)
        self.client.login(username="admin", password="admin")
        self.assertEqual(self.client.get(notification.action).context["original"], event)

    def test_help_links_to_the_team_by_seniority(self):
        self.assertContains(self.client.get(self.url), "envoyez un message à")
        older, newer = (User.objects.create_user(name) for name in ("zoe", "abel"))
        team = Group.objects.get(name="EventTeam")
        team.user_set.set([newer, older])
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["event_team"]), [older, newer])
        self.assertContains(response, reverse("messaging_create", args=["zoe"]))
        team.user_set.clear()
        self.assertNotContains(self.client.get(self.url), "envoyez un message à")

    def test_source_is_optional(self):
        self.propose(source="")
        self.assertEqual(Event.objects.get().source, "Proposé par user1")

    def test_members_cannot_choose_the_status(self):
        self.propose(status=Event.STATUS_VISIBLE, type=Event.TYPE_FEAST)
        self.assertEqual(Event.objects.visible().count(), 0)

    def test_invalid_proposals_keep_the_input(self):
        Event.objects.create(title="Déjà là", dates=["01/01"], status=Event.STATUS_HIDDEN)
        cases = [
            ({"dates": "31/02"}, "« 31/02 » n&#x27;est pas une date"),
            ({"dates": ""}, "Ce champ est obligatoire"),
            ({"title": "déjà là"}, "« déjà là » existe déjà, ou a déjà été proposé"),
            ({"source": "x" * 255}, "au plus 255 caractères"),
        ]
        for fields, error in cases:
            with self.subTest(fields=fields):
                response = self.propose(**fields)
                self.assertContains(response, error)
                self.assertContains(response, fields.get("source", 'value="https://example.org/"'))
        self.assertEqual(Event.objects.count(), 1)
        self.assertFalse(Notification.objects.exists())

    def test_notification_read_when_reviewed(self):
        self.propose()
        event = Event.objects.get()
        event.type = Event.TYPE_FEAST
        event.save()
        self.assertFalse(Notification.objects.get().is_read)
        event.status = Event.STATUS_VISIBLE
        event.save()
        self.assertTrue(Notification.objects.get().is_read)

    def test_notification_deleted_when_deleted(self):
        self.propose()
        Event.objects.get().delete()
        self.assertFalse(Notification.objects.exists())
