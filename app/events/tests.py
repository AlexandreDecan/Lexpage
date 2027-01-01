import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from events.templatetags.events import birthdays, registration_anniversaries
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
