"""
Notifications of the players and of the creator of the season. Their texts are in templates/aldp/notifications/: the
first line is the title, the next ones are the description (255 characters at most, in HTML).

There are three keys for each round, so that a notification can be removed as soon as it is no longer useful: "play"
and "results" for the players, "manage" for the creator of the season.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.urls import reverse
from helpers.dates import local_now
from notifications.models import Notification

DAY = timedelta(days=1)
TOLERANCE = timedelta(minutes=30)  # the scheduled task does not run at the exact same time every day


def _notify(users, kind, round, template, url):
    text = render_to_string(f"aldp/notifications/{template}.html", {"round": round}).strip()
    title, _, description = text.partition("\n")
    for user in users:
        Notification.objects.get_or_create(
            recipient=user, app="aldp", key=f"{kind}-{round.pk}", title=title, description=description, action=url
        )


def _clear(kind, round, **filters):
    """
    Get rid of the notifications that are no longer useful. This is the only place where they are deleted.
    """
    Notification.objects.filter(app="aldp", key=f"{kind}-{round.pk}", **filters).delete()


def _members(players):
    return User.objects.filter(is_active=True, pk__in=players.values("user"))


def _creator(season):
    return [season.creator] if season.creator else []


def round_launched(round):
    for previous in round.season.rounds.published():
        _clear("manage", previous)
    _notify(_members(round.season.players), "play", round, "round_start", reverse("aldp_play"))


def deadline_extended(round):
    # The notification of the last day is wrong, there will be another one
    if round.date_reminded:
        _clear("play", round)


def round_published(round):
    _clear("play", round)
    _clear("manage", round)
    url = round.summary.get_absolute_url()
    _notify(_members(round.season.players), "results", round, "round_published", url)
    if round.season.rounds.upcoming().exists():
        _notify(_creator(round.season), "manage", round, "next_round", reverse("aldp_round_prepare"))
    else:
        _notify(_creator(round.season), "manage", round, "season_end", reverse("aldp_season_end"))


def season_ended(season):
    for round in season.rounds.published():
        _clear("manage", round)


def answers_saved(round, player):
    if player.user:
        _clear("play", round, recipient=player.user)


def send_reminders(round):
    """
    Remind the players who did not answer every question, once, during the last day of a round. Then, remind the
    creator of the season to publish the results: as soon as the round is closed, then every day. Return
    True if a reminder is sent.
    """
    season, now, last = round.season, local_now(), round.date_reminded
    if round.is_open and last is None and round.deadline - now <= DAY:
        _clear("play", round)
        done = [player for player, count in round.answer_counts().items() if count == season.question_count]
        late = season.players.exclude(pk__in=done)
        _notify(_members(late), "play", round, "round_reminder", reverse("aldp_play"))
    elif round.is_closed and (last is None or last < round.deadline or now - last > DAY - TOLERANCE):
        _clear("play", round)
        _notify(_creator(season), "manage", round, "round_closed", reverse("aldp_round_end"))
    else:
        return False
    round.date_reminded = now
    round.save()
    return True
