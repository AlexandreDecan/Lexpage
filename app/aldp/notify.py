"""
Notifications of the players and of the creator of the season. Their texts are in templates/aldp/notifications/: the
first line is the title, the next ones are the description, in HTML.

The players have two kinds of notifications for each round: "play" and "results". The creator of the season has a
single one at a time, "manage": what remains to be done by those who run the season.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.urls import reverse

from helpers.dates import local_now
from notifications.models import Notification

DAY = timedelta(days=1)
TOLERANCE = timedelta(minutes=30)  # the scheduled task does not run at the exact same time every day


def _key(kind, target):
    return {"app": "aldp", "key": f"{kind}-{target.pk}"}


def _notify(users, key, template, url, **context):
    text = render_to_string(f"aldp/notifications/{template}.html", context).strip()
    title, _, description = text.partition("\n")
    for user in users:
        Notification.objects.get_or_create(recipient=user, **key, title=title, description=description, action=url)


def _notify_players(players, kind, round, template, url):
    users = User.objects.filter(is_active=True, pk__in=players.values("user"))
    _notify(users, _key(kind, round), template, url, round=round)


def _notify_creator(season, template, url, **context):
    if season.creator:
        _notify([season.creator], _key("manage", season), template, url, season=season, **context)


def _played(round, **filters):
    Notification.objects.filter(**_key("play", round), **filters).mark_read()


def _managed(season, user):
    """
    Something was done by given user. If someone else was expected to do it, this person has nothing left to read.
    """
    notifications = Notification.objects.filter(**_key("manage", season))
    notifications.filter(recipient=user).mark_read()
    notifications.unread().delete()


def round_launched(round, user):
    _managed(round.season, user)
    _notify_players(round.season.players, "play", round, "round_start", reverse("aldp_play"))


def answers_saved(round, player):
    if player.user:
        _played(round, recipient=player.user)


def player_left(season, user):
    keys = [_key("play", round)["key"] for round in season.rounds.all()]
    Notification.objects.filter(app="aldp", key__in=keys, recipient=user).unread().delete()


def deadline_extended(round):
    # The notification of the last day is wrong, there will be another one
    if round.date_reminded:
        Notification.objects.filter(**_key("play", round)).unread().delete()


def round_published(round, user):
    season = round.season
    _played(round)
    _managed(season, user)
    _notify_players(season.players, "results", round, "round_published", round.summary.get_absolute_url())
    if season.rounds.upcoming().exists():
        _notify_creator(season, "next_round", reverse("aldp_round_prepare"), round=round)
    else:
        _notify_creator(season, "season_end", reverse("aldp_season_end"))


def season_ended(season, user):
    _managed(season, user)


def send_reminders(season):
    """
    Send the reminders of the scheduled task, if it is time to. Return True if there was any.
    """
    round = season.rounds.exclude(date_launched=None).last()
    if round is None:
        return _remind_first_round(season)
    return round.date_published is None and _remind_round(round)


def _remind_first_round(season):
    """
    Remind the creator of the season, once, that it is the day on which the first round is expected.
    """
    now = local_now()
    if season.date_reminded or now.date() < season.first_round_date:
        return False
    _notify_creator(season, "first_round", reverse("aldp_round_prepare"))
    season.date_reminded = now
    season.save()
    return True


def _remind_round(round):
    """
    Remind the players who did not answer every question, once, during the last day of a round. Then, remind the
    creator of the season to publish the results: as soon as the round is closed, then every day.
    """
    season, now, last = round.season, local_now(), round.date_reminded
    if round.is_open and last is None and round.deadline - now <= DAY:
        _played(round)
        done = [player for player, count in round.answer_counts().items() if count == season.question_count]
        _notify_players(season.players.exclude(pk__in=done), "play", round, "round_reminder", reverse("aldp_play"))
    elif round.is_closed and (last is None or last < round.deadline or now - last > DAY - TOLERANCE):
        _played(round)
        _notify_creator(season, "round_closed", reverse("aldp_round_end"), round=round)
    else:
        return False
    round.date_reminded = now
    round.save()
    return True
