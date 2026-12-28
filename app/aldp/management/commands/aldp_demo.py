import datetime
import json
import random
from pathlib import Path
from unittest import mock

from aldp import counting, game, texts
from aldp.models import Season
from aldp.results import Results
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from helpers.dates import local_now
from notifications.models import Notification

SITE = "http://127.0.0.1:8000"
PASSWORD = "demo"
TRASH = "???"

# Four rounds. The answers of a question are given as {text: names of the players}.
ROUNDS = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))

# {username: emoji and color of the avatar}. The first two run the seasons, and the last one does not play.
MEMBERS = {
    "Pixelle": "👾24303c",
    "Chouette": "🦉4a4270",
    "Barbule": "🧔c8693a",
    "Capucine": "🌼3d7a4a",
    "Mirabelle": "🍑8fc1de",
    "Ornicar": "🎺b23a4b",
    "Topinambour": "🥔e3cfa4",
    "Zébulon": "🌀f2c53d",
    "Zigomar": "🥸1f6f78",
    "Filou": "🦊d9e4ea",
}
GUESTS = ("Karim", "Nadia", "Sophie", "Tom")
AVATAR = (
    "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 9 9'>"
    "<path fill='%23{color}' d='M0 0h9v9H0z'/><text x='1.2' y='6.7' font-size='5.5'>{emoji}</text></svg>"
)


class Command(BaseCommand):
    help = "Create two past seasons of ALDP and one in progress, to try every page. For development only."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("The passwords and the links of this data are public: refusing to run in production.")
        if User.objects.filter(username__in=MEMBERS).exists() or Season.objects.current():
            raise CommandError("The demonstration data already exists, or a season is in progress.")

        self.now = local_now().replace(minute=0, second=0, microsecond=0)
        self.create_members()

        # Past seasons, with random answers
        rng = random.Random(1)
        questions = [question for round in ROUNDS for question in round["questions"]]
        for title, days in (("L'échauffement", 238), ("À table !", 112)):
            self.start_season(title, "Une saison de démonstration.", days, round_count=3)
            for number in (1, 2, 3):
                sample = [self.shuffle(rng, question) for question in rng.sample(questions, 6)]
                self.play_round(number, {"introduction": "", "questions": sample}, days - 14 * (number - 1))
            with self.days_ago(days - 42):
                results = Results(Season.objects.current())
                game.end_season(texts.season_end(results, SITE), self.creator)

        # Season in progress, whose last round is open
        description = "On reste dans le simple. Le gagnant choisira le thème de la saison suivante."
        self.start_season("Les grands classiques", description, 50, round_count=6)
        for number, (round, days) in enumerate(zip(ROUNDS, (49, 35, 21, 0), strict=True), 1):
            self.play_round(number, round, days)
        self.prepare_round(5, "Il fait froid dehors, restons au chaud.", ["Une boisson chaude", "Un sport d'hiver"])

        # Only the last notifications are relevant
        rounds = Season.objects.current().rounds
        keys = [f"results-{rounds.get(number=3).pk}", f"play-{rounds.get(number=4).pk}"]
        Notification.objects.filter(app="aldp").exclude(key__in=keys).delete()

        self.stdout.write(f"Accounts (password: {PASSWORD}): {', '.join(MEMBERS)}")
        for name in GUESTS:
            self.stdout.write(f"Guest: {SITE}/aldp/invite/demo-{name.lower()}/")

    def days_ago(self, days):
        """
        Travel in time, as most of the dates are set automatically.
        """
        return mock.patch("django.utils.timezone.now", return_value=self.now - datetime.timedelta(days=days))

    def create_members(self):
        team, _ = Group.objects.get_or_create(name="AldpTeam")
        team.permissions.set(Permission.objects.filter(codename__in=("can_create", "can_manage")))
        password = make_password(PASSWORD)
        for username, avatar in MEMBERS.items():
            user = User.objects.create(username=username, password=password)
            user.profile.avatar = AVATAR.format(emoji=avatar[0], color=avatar[1:])
            user.profile.save()
        self.creator, second = User.objects.filter(username__in=list(MEMBERS)[:2]).order_by("pk")
        team.user_set.add(self.creator, second)

    def start_season(self, title, description, days, round_count):
        season = Season(title=title, description=description, round_count=round_count, round_days=7)
        with self.days_ago(days):
            game.start_season(season, self.creator, SITE)
            for user in User.objects.filter(username__in=MEMBERS).exclude(username="Filou"):
                game.join(user)
            for name in GUESTS:
                guest = game.invite(name, self.creator)
                if round_count == 6:
                    guest.key = f"demo-{name.lower()}"
                    guest.save()

    def shuffle(self, rng, question):
        """
        Give the answers of a question to other players.
        """
        texts = [text for text, names in question["answers"].items() for _ in names.split()]
        answers = {}
        for name in rng.sample([*MEMBERS, *GUESTS][:-1], 11):
            answers.setdefault(rng.choice(texts), []).append(name)
        return {"text": question["text"], "answers": {text: " ".join(names) for text, names in answers.items()}}

    def prepare_round(self, number, introduction, questions):
        round = Season.objects.current().rounds.get(number=number)
        questions = dict(zip(round.questions.values_list("pk", flat=True), questions, strict=False))
        game.prepare_round(number, introduction, questions)
        return round

    def play_round(self, number, data, days):
        """
        Play a round that was launched some days ago, and publish its results if it is over.
        """
        with self.days_ago(days):
            round = self.prepare_round(
                number, data["introduction"], [question["text"] for question in data["questions"]]
            )
            deadline = (local_now() + datetime.timedelta(days=7)).replace(hour=0)
            game.launch_round(number, deadline, self.creator, SITE)
            answers = {}
            for question, item in zip(round.questions.all(), data["questions"], strict=True):
                for text, names in item["answers"].items():
                    for name in names.split():
                        answers.setdefault(name, {})[question.pk] = text
            for player in round.season.players.select_related("user"):
                # Something remains to be done with these two in the open round
                limit = {"Mirabelle": 3, "Sophie": 1}.get(str(player), 6) if days == 0 else 6
                if str(player) in answers:
                    game.save_answers(player, dict(list(answers[str(player)].items())[:limit]))

        if days:
            with self.days_ago(days - 8):
                round = game.lock_closed_round()
                for question in round.questions.all():
                    counting.discard(question, question.groups.filter(label=TRASH))
                    question.is_counted = True
                    question.save()
                results = Results(round.season, preview=round)
                game.publish_round(texts.round_summary(results, SITE), self.creator)
