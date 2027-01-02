"""
Life of a season. Each function locks the season in progress, checks that the change is allowed, applies it, posts on
the forum and notifies the players, all of this in a single transaction. `site` is the scheme and the domain of the
site, for the links of the messages.
"""

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils.html import format_html

from board.models import Message, Thread
from helpers.dates import local_now

from . import notify, texts
from .counting import group_answers
from .models import Answer, Player, Question, Round, Season


class Refused(Exception):
    """
    The change is not allowed. The message is displayed to the user.
    """


def _lock_season():
    season = Season.objects.lock_current()
    if season is None:
        raise Refused("Aucune saison n'est en cours.")
    return season


def lock_idle_season():
    """
    Lock and return the season in progress, which must not have any round in progress. To be called in a transaction.
    """
    season = _lock_season()
    if season.rounds.running().exists():
        raise Refused("Une manche est en cours : ses résultats doivent d'abord être publiés.")
    return season


def lock_closed_round():
    """
    Lock the season in progress and return its closed round, whose identical answers are grouped. To be called in a
    transaction.
    """
    round = _lock_season().rounds.running().first()
    if round is None or not round.is_closed:
        raise Refused("Aucune manche n'est à dépouiller.")
    group_answers(round)
    return round


def _post(season, user, text):
    """
    Post a message in the thread of the season. The thread is created by the first message, or if it was deleted.
    """
    if season.thread is None:
        season.thread = Thread.objects.create(title=f"ALDP, saison {season.number} : {season.title}")
        season.save()
    return Message.objects.create(author=user, thread=season.thread, text=text)


# Players


@transaction.atomic
def join(user):
    """
    Return the player of given user, who joins the season if needed.
    """
    season = _lock_season()
    player = season.players.filter(user=user).first()
    if player is None:
        name = user.get_username()
        if season.players.filter(name__iexact=name).exists():
            where = "dans la discussion de la saison"
            if season.thread:
                # Single quotes, because _messages.html inserts this text in a JavaScript string with double quotes
                where = format_html("<a class='alert-link' href='{}'>{}</a>", season.thread.get_absolute_url(), where)
            raise Refused(
                format_html(
                    "Un invité s'appelle déjà {} dans cette saison. Si c'est vous, continuez avec votre lien "
                    "personnel, ou demandez {} qu'il soit rattaché à votre compte. N'y copiez pas votre lien "
                    "personnel.",
                    name,
                    where,
                )
            )
        player = season.players.create(user=user, name=name)
    return player


@transaction.atomic
def leave(player):
    """
    Remove from the season a member who never answered: the scores of the others do not change.
    """
    season = _lock_season()
    if not player.can_leave():
        raise Refused("Vous avez déjà répondu : vous ne pouvez plus quitter la partie.")
    notify.player_left(season, player.user)
    player.delete()


@transaction.atomic
def save_answers(player, answers):
    """
    Save the answers of a player to the open round, given as {primary key of the question: text}. An empty answer is
    deleted.
    """
    round = _lock_season().rounds.running().first()
    questions = round.questions.filter(pk__in=answers) if round and round.is_open else []
    if not questions:
        raise Refused("La manche est close : vos réponses n'ont pas été enregistrées.")
    for question in questions:
        text = " ".join(answers[question.pk].split())
        if text:
            Answer.objects.update_or_create(question=question, player=player, defaults={"text": text})
        else:
            Answer.objects.filter(question=question, player=player).delete()
    notify.answers_saved(round, player)


@transaction.atomic
def invite(name, user):
    """
    Create a guest, who plays with a personal link, and return this player.
    """
    season = _lock_season()
    name = " ".join(name.split())
    if User.objects.filter(username__iexact=name).exists() or season.players.filter(name__iexact=name).exists():
        raise Refused(f"Un lexpagien ou un joueur s'appelle déjà {name} : choisissez un autre pseudonyme.")
    player = Player(season=season, name=name, invited_by=user)
    player.renew_key()
    player.save()
    return player


# Season and rounds


@transaction.atomic
def start_season(season, user, site):
    """
    Start given season, which is not saved yet, with its rounds. Return the message posted on the forum.
    """
    previous = Season.objects.last()
    season.number = previous.number + 1 if previous else 1
    season.creator = user
    try:
        with transaction.atomic():
            season.save()
    except IntegrityError as error:
        raise Refused("Une saison est déjà en cours.") from error

    rounds = Round.objects.bulk_create(
        Round(season=season, number=number) for number in range(1, season.round_count + 1)
    )
    Question.objects.bulk_create(
        Question(round=round, position=position) for round in rounds for position in range(1, season.question_count + 1)
    )
    return _post(season, user, texts.season_start(season, site))


@transaction.atomic
def prepare_round(number, introduction, questions):
    """
    Save the introduction and the questions, given as {primary key: text}, of a round that is not launched yet.
    """
    round = _lock_season().rounds.upcoming().filter(number=number).first()
    if round is None:
        raise Refused("Cette manche est déjà lancée : elle n'est plus modifiable.")
    round.introduction = introduction
    round.save()
    for question in round.questions.filter(pk__in=questions):
        question.text = questions[question.pk]
        question.save()


@transaction.atomic
def launch_round(number, deadline, user, site):
    """
    Launch a round. Return the message posted on the forum.
    """
    season = lock_idle_season()
    round = season.rounds.upcoming().first()
    if round is None or round.number != number:
        raise Refused("Cette manche ne peut pas être lancée maintenant.")
    if not round.introduction.strip() or round.questions.filter(text="").exists():
        raise Refused("Il manque l'introduction ou des questions : la manche n'a pas été lancée.")
    if deadline <= local_now():
        raise Refused("La clôture est déjà passée : la manche n'a pas été lancée.")

    round.date_launched = local_now()
    round.deadline = deadline
    round.save()
    message = _post(season, user, texts.round_start(round, site))
    notify.round_launched(round, user)
    return message


@transaction.atomic
def extend_round(deadline):
    round = _lock_season().rounds.running().first()
    if round is None or not round.is_open:
        raise Refused("La manche est close : elle ne peut plus être prolongée.")
    if deadline <= round.deadline:
        raise Refused("La nouvelle clôture doit être après la clôture actuelle.")
    notify.deadline_extended(round)
    round.deadline = deadline
    round.date_reminded = None
    round.save()


@transaction.atomic
def publish_round(text, user):
    """
    Publish the results of the closed round, with given summary. Return the message posted on the forum.
    """
    round = lock_closed_round()
    if round.questions.filter(is_counted=False).exists():
        raise Refused("Il reste des questions à dépouiller.")
    round.date_published = local_now()
    round.summary = _post(round.season, user, text)
    round.save()
    notify.round_published(round, user)
    return round.summary


@transaction.atomic
def end_season(text, user):
    """
    End the season, with given closing message. Return this message.
    """
    season = lock_idle_season()
    season.closing_message = _post(season, user, text)
    season.date_ended = local_now()
    season.save()
    notify.season_ended(season, user)
    return season.closing_message
