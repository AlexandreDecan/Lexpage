from django.db.models import prefetch_related_objects

from . import scoring
from .counting import normalize

# What the results need, loaded with a single query for each model, whatever the number of rounds and of seasons
PREFETCH = ("players__user__profile", "rounds__questions__groups__answers")


class Results:
    """
    Results of a season after its published rounds and, to preview its results, after given closed round.

    The rounds are annotated with the `points` of those who played, the `best` ones and the `winners`, and the
    `standings` of every player. Their questions are annotated with `results`: the groups of answers, which are
    themselves annotated with their `points` and their `players` (`members` and `guests`), always sorted by name.
    """

    def __init__(self, season, preview=None):
        prefetch_related_objects([season], *PREFETCH)
        self.season = season
        self.players = sorted(season.players.all(), key=lambda player: normalize(str(player)))
        self.rounds = [round for round in season.rounds.all() if round.date_published or round == preview]

        for round in self.rounds:
            for question in round.questions.all():
                self._annotate_question(question)
            points = scoring.round_points(
                [(group.players, group.is_trash) for group in question.results] for question in round.questions.all()
            )
            round.points = {player: points[player] for player in self.players if player in points}
            round.best = max(round.points.values(), default=0)
            round.winners = scoring.leaders(round.points)

        standings = scoring.standings([round.points for round in self.rounds], self.players)
        for round, round_standings in zip(self.rounds, standings, strict=True):
            round.standings = round_standings

    def _annotate_question(self, question):
        groups = question.groups.all()
        for group in groups:
            texts = {answer.player_id: answer.text for answer in group.answers.all()}
            group.players = [player for player in self.players if player.pk in texts]
            group.members = [player for player in group.players if not player.is_guest]
            group.guests = [player for player in group.players if player.is_guest]
            group.texts = [(player, texts[player.pk]) for player in group.players]
            group.points = 0 if group.is_trash else len(group.players)
        best = max((group.points for group in groups), default=0)
        for group in groups:
            group.is_first = group.points == best > 1
        question.results = sorted(groups, key=lambda group: (group.is_trash, -group.points, normalize(group.label)))

    def totals(self):
        """
        Return the {player: total} of the season.
        """
        return {player: standing.total for player, standing in self.rounds[-1].standings.items()} if self.rounds else {}

    def winners(self):
        return scoring.leaders(self.totals())

    def ranking(self, order="season"):
        """
        Return the (player, total, standings) rows of the ranking, from the last round to the first one. They are
        sorted by total or, if the order is "round", by points in the last round.
        """
        rows = [
            (player, total, [round.standings[player] for round in reversed(self.rounds)])
            for player, total in self.totals().items()
        ]
        rows.sort(key=lambda row: -row[1])
        if order == "round":
            rows.sort(key=lambda row: -row[2][0].points)
        return rows

    def participation(self):
        """
        Return who played the last round, with the `new` players among them, and the `others`: those who already played
        are `absent`, and the remaining ones `never` played.
        """
        *previous, last = self.rounds
        veterans = {player for round in previous for player in round.points}
        others = [player for player in self.players if player not in last.points]
        return {
            "played": list(last.points),
            "new": [player for player in last.points if player not in veterans] if previous else [],
            "others": others,
            "absent": [player for player in others if player in veterans],
            "never": [player for player in others if player not in veterans],
        }
