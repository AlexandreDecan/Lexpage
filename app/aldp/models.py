import datetime
import secrets

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse

from board.models import Message, Thread
from helpers.dates import local_now, today


def default_first_round_date():
    return today() + datetime.timedelta(days=7)


class SeasonManager(models.Manager):
    def current(self):
        """
        Return the season in progress, or None. There is at most one.
        """
        return self.filter(date_ended__isnull=True).first()

    def lock_current(self):
        """
        Same as current(), but the season is locked until the end of the transaction. Everything that changes a season,
        including the answers of the players, starts with this lock: two changes are never concurrent.
        """
        return self.select_for_update().filter(date_ended__isnull=True).first()


class Season(models.Model):
    number = models.PositiveSmallIntegerField(verbose_name="Numéro", unique=True, editable=False)
    title = models.CharField(verbose_name="Titre", max_length=60)
    description = models.TextField(
        verbose_name="Description", help_text="Affichée sur la page « Jouer » et reprise sur le forum."
    )
    creator = models.ForeignKey(
        User, verbose_name="Créateur", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )
    round_count = models.PositiveSmallIntegerField(
        verbose_name="Manches", default=6, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    question_count = models.PositiveSmallIntegerField(
        verbose_name="Questions par manche", default=6, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    round_days = models.PositiveSmallIntegerField(
        verbose_name="Jours par manche", default=4, validators=[MinValueValidator(1), MaxValueValidator(60)]
    )
    first_round_date = models.DateField(
        verbose_name="Première manche prévue le",
        default=default_first_round_date,
        help_text="À titre indicatif : la manche est lancée à la main.",
    )
    date_created = models.DateTimeField(verbose_name="Création", auto_now_add=True)
    date_ended = models.DateTimeField(verbose_name="Fin", blank=True, null=True)
    date_reminded = models.DateTimeField(
        verbose_name="Rappel de la première manche", blank=True, null=True, editable=False
    )
    thread = models.ForeignKey(
        Thread, verbose_name="Discussion", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )
    closing_message = models.ForeignKey(
        Message, verbose_name="Mot de la fin", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )

    objects = SeasonManager()

    class Meta:
        ordering = ["number"]
        verbose_name = "Saison"
        permissions = (("can_create", "Peut débuter une saison"), ("can_manage", "Peut animer les saisons"))
        constraints = [
            models.UniqueConstraint(
                fields=["date_ended"],
                condition=models.Q(date_ended__isnull=True),
                nulls_distinct=False,
                name="aldp_season_single_current",
                violation_error_message="Une saison est déjà en cours.",
            )
        ]

    def __str__(self):
        return f"Saison {self.number} : {self.title}"

    def get_absolute_url(self):
        return reverse("aldp_ranking", kwargs={"season": self.number})

    @property
    def start(self):
        """
        Date of the launch of the first round, or None. The season was created before, to announce it.
        """
        return next((round.date_launched for round in self.rounds.all()), None)

    def default_deadline(self):
        """
        Return the suggested deadline of a round that is launched today: at the same time as the previous round of the
        season or, for the first one, at midnight.
        """
        previous = self.rounds.exclude(deadline=None).last()
        time = previous.deadline.time() if previous else datetime.time()
        return datetime.datetime.combine(today() + datetime.timedelta(days=self.round_days), time)


class RoundQuerySet(models.QuerySet):
    def upcoming(self):
        return self.filter(date_launched__isnull=True)

    def running(self):
        """
        Rounds that are launched but whose results are not published yet: at most one for each season.
        """
        return self.filter(date_launched__isnull=False, date_published__isnull=True)

    def published(self):
        return self.filter(date_published__isnull=False)


class Round(models.Model):
    """
    The state of a round is deduced from its dates: upcoming, open until the deadline, closed, then published.
    """

    season = models.ForeignKey(Season, verbose_name="Saison", related_name="rounds", on_delete=models.CASCADE)
    number = models.PositiveSmallIntegerField(verbose_name="Numéro")
    introduction = models.TextField(verbose_name="Introduction", blank=True)
    date_launched = models.DateTimeField(verbose_name="Lancement", blank=True, null=True)
    deadline = models.DateTimeField(verbose_name="Clôture", blank=True, null=True)
    date_published = models.DateTimeField(verbose_name="Publication", blank=True, null=True)
    summary = models.ForeignKey(
        Message, verbose_name="Résumé", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )
    date_reminded = models.DateTimeField(verbose_name="Dernier rappel", blank=True, null=True, editable=False)

    objects = RoundQuerySet.as_manager()

    class Meta:
        ordering = ["season", "number"]
        verbose_name = "Manche"
        constraints = [models.UniqueConstraint(fields=["season", "number"], name="aldp_round_number")]

    def __str__(self):
        return f"Manche {self.number}"

    def get_absolute_url(self):
        return reverse("aldp_round", kwargs={"season": self.season.number, "number": self.number})

    @property
    def is_open(self):
        return self.date_launched is not None and self.date_published is None and local_now() < self.deadline

    @property
    def is_closed(self):
        return self.date_launched is not None and self.date_published is None and local_now() >= self.deadline

    def answer_counts(self):
        """
        Return {primary key of the player: number of answers}, without the players who did not answer at all.
        """
        return dict(Answer.objects.filter(question__round=self).values_list("player").annotate(models.Count("pk")))


class Question(models.Model):
    round = models.ForeignKey(Round, verbose_name="Manche", related_name="questions", on_delete=models.CASCADE)
    position = models.PositiveSmallIntegerField(verbose_name="Position")
    text = models.CharField(verbose_name="Question", max_length=150, blank=True)
    is_counted = models.BooleanField(verbose_name="Dépouillée ?", default=False, editable=False)

    class Meta:
        ordering = ["round", "position"]
        verbose_name = "Question"
        constraints = [models.UniqueConstraint(fields=["round", "position"], name="aldp_question_position")]

    def __str__(self):
        return self.text


class Player(models.Model):
    """
    A player is either a member of the site, or a guest who plays with a personal link (that is, with a key). When the
    account of a member is deleted, the player remains, with the name and without any key.
    """

    season = models.ForeignKey(Season, verbose_name="Saison", related_name="players", on_delete=models.CASCADE)
    name = models.CharField(verbose_name="Nom", max_length=150)
    user = models.ForeignKey(
        User, verbose_name="Compte", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )
    key = models.CharField(verbose_name="Clé du lien", max_length=32, blank=True, editable=False)
    invited_by = models.ForeignKey(
        User, verbose_name="Lien créé par", related_name="+", blank=True, null=True, on_delete=models.SET_NULL
    )
    date_joined = models.DateTimeField(verbose_name="Inscription", auto_now_add=True)

    class Meta:
        ordering = ["season", "name"]
        verbose_name = "Joueur"
        constraints = [
            models.UniqueConstraint(
                fields=["season", "user"],
                name="aldp_player_user",
                violation_error_message="Ce compte joue déjà dans cette saison.",
            ),
            models.UniqueConstraint(
                "season",
                Lower("name"),
                name="aldp_player_name",
                violation_error_message="Ce nom est déjà pris dans cette saison.",
            ),
            models.UniqueConstraint(fields=["key"], condition=~models.Q(key=""), name="aldp_player_key"),
        ]

    def __str__(self):
        # An account can be renamed: the name of the player is only used for the guests and the deleted accounts
        return self.user.get_username() if self.user else self.name

    def save(self, *args, **kwargs):
        # A guest who is linked to an account plays with it: the personal link is no longer valid
        if self.user:
            self.key = ""
        return super().save(*args, **kwargs)

    def can_leave(self):
        """
        Only the members who never answered can leave the season. A guest is managed by those who run it.
        """
        return bool(self.user) and not self.answers.exists()

    @property
    def is_guest(self):
        return bool(self.key)

    def renew_key(self):
        self.key = secrets.token_urlsafe(16)


class AnswerGroup(models.Model):
    """
    Equivalent answers to a question. The answers of the trash (at most one group for each question) are worth 0.
    """

    question = models.ForeignKey(Question, verbose_name="Question", related_name="groups", on_delete=models.CASCADE)
    label = models.CharField(verbose_name="Réponse affichée", max_length=100, blank=True)
    is_trash = models.BooleanField(verbose_name="Réponses écartées ?", default=False)

    class Meta:
        verbose_name = "Groupe de réponses"
        verbose_name_plural = "Groupes de réponses"
        constraints = [
            models.UniqueConstraint(fields=["question"], condition=models.Q(is_trash=True), name="aldp_group_trash")
        ]

    def __str__(self):
        return "Réponses écartées" if self.is_trash else self.label


class Answer(models.Model):
    question = models.ForeignKey(Question, verbose_name="Question", related_name="answers", on_delete=models.CASCADE)
    # A player with answers cannot be deleted, unless the whole season is: the scores of the others would change
    player = models.ForeignKey(Player, verbose_name="Joueur", related_name="answers", on_delete=models.RESTRICT)
    text = models.CharField(verbose_name="Réponse", max_length=100)
    group = models.ForeignKey(
        AnswerGroup, verbose_name="Groupe", related_name="answers", blank=True, null=True, on_delete=models.SET_NULL
    )

    class Meta:
        verbose_name = "Réponse"
        constraints = [models.UniqueConstraint(fields=["question", "player"], name="aldp_answer_player")]

    def __str__(self):
        return self.text
