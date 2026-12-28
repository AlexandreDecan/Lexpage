"""
Messages posted on the forum. Their texts are in templates/aldp/forum/, this module only prepares what they need.
`site` is the scheme and the domain of the site, for the links.
"""

import re

from django.template.loader import render_to_string

from . import scoring
from .results import Results
from .templatetags.aldp import names

TOP_SIZE = 5  # more in case of a tie with the last one


def _render(name, **context):
    text = render_to_string(f"aldp/forum/{name}.txt", context)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _top(scores):
    ranks = scoring.rank(scores)
    lines = [(ranks[player], player, score) for player, score in scores.items() if ranks[player] <= TOP_SIZE]
    return sorted(lines, key=lambda line: line[0])


def _best(gains):
    """
    Return the players with the largest gain and this gain, or None if there is none.
    """
    players = scoring.leaders(gains)
    return (players, gains[players[0]]) if players else None


def season_start(season, previous, site):
    winners = Results(previous).winners() if previous else []
    return _render("season_start", season=season, winners=winners, site=site)


def round_start(round, site):
    return _render("round_start", season=round.season, round=round, site=site)


def round_summary(results, site):
    """
    Summary of the last round of given results.
    """
    *previous, round = results.rounds
    questions = round.questions.all()
    for question in questions:
        groups = [group for group in question.results if not group.is_trash]
        question.first = [group for group in groups if group.is_first]
        question.others = [group for group in groups if group.points > 1 and not group.is_first]
        question.alone = [group for group in groups if group.points == 1]
        question.discarded = [player for group in question.results if group.is_trash for player in group.players]

    climbs = {}
    if previous:
        before, after = previous[-1].standings, round.standings
        climbs = {player: before[player].rank - after[player].rank for player in results.players}

    return _render(
        "round_summary",
        site=site,
        season=results.season,
        round=round,
        questions=questions,
        consensus=scoring.leaders({question: question.first[0].points for question in questions if question.first}),
        top=_top(round.points),
        worst=[player for player, points in round.points.items() if points <= results.season.question_count],
        overall=_top(results.totals()),
        climb=_best(climbs),
        fall=_best({player: -places for player, places in climbs.items()}),
        **results.participation(),
    )


def season_end(results, site):
    rounds, players = results.rounds, results.players
    wins = {player: [round.number for round in rounds if player in round.winners] for player in players}
    shared = {
        group: (round, question)
        for round in rounds
        for question in round.questions.all()
        for group in question.results
        if group.is_first
    }
    return _render(
        "season_end",
        site=site,
        season=results.season,
        rounds=rounds,
        winners=results.winners(),
        total=max(results.totals().values(), default=0),
        top=_top(results.totals()),
        several_wins=[f"{player} (manches {names(won)})" for player, won in wins.items() if len(won) > 1],
        single_wins=[f"{player} (manche {won[0]})" for player, won in wins.items() if len(won) == 1],
        climb=_best(
            {player: scoring.best_climb(round.standings[player].rank for round in rounds) for player in players}
        ),
        regulars=[player for player in players if rounds and all(player in round.points for round in rounds)],
        shared=[(group, *shared[group]) for group in scoring.leaders({group: group.points for group in shared})],
        player_count=len(players),
        answer_count=sum(
            len(group.players) for round in rounds for question in round.questions.all() for group in question.results
        ),
    )
