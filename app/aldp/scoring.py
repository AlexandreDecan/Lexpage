"""
Points, totals and ranks. These functions know nothing about the database: a player can be any hashable object.
"""

from collections import Counter
from typing import NamedTuple


class Standing(NamedTuple):
    """
    Situation of a player after a round.
    """

    points: int
    total: int
    rank: int
    played: bool


def round_points(questions):
    """
    Return the points of the players who played a round. Each question is a list of (players, is_trash) groups: an
    answer is worth the number of players of its group, or nothing in the trash.
    """
    points = Counter()
    for groups in questions:
        for players, is_trash in groups:
            points.update(dict.fromkeys(players, 0 if is_trash else len(players)))
    return dict(points)


def absent_points(points):
    """
    Return the points of the players who did not play: one less than the worst score, but at least 0.
    """
    return max(min(points.values(), default=0) - 1, 0)


def rank(scores):
    """
    Return the rank of each player. Players with the same score share their rank, and the next ranks are skipped.
    """
    ordered = sorted(scores.values(), reverse=True)
    return {player: ordered.index(score) + 1 for player, score in scores.items()}


def standings(rounds, players):
    """
    Return the {player: Standing} after each round, given the points of those who played it. The players who joined
    the season later are considered as absent from the previous rounds.
    """
    totals = dict.fromkeys(players, 0)
    result = []
    for points in rounds:
        absent = absent_points(points)
        totals = {player: total + points.get(player, absent) for player, total in totals.items()}
        ranks = rank(totals)
        result.append(
            {
                player: Standing(points.get(player, absent), totals[player], ranks[player], player in points)
                for player in players
            }
        )
    return result


def leaders(scores):
    """
    Return the players with the best score. There is none if nobody has any point.
    """
    best = max(scores.values(), default=0)
    return [player for player, score in scores.items() if score == best > 0]


def best_climb(ranks):
    """
    Return the largest gain between a rank and a better one obtained later (e.g., 9 places for 12, 3, 8).
    """
    worst = gain = 0
    for value in ranks:
        worst = max(worst, value)
        gain = max(gain, worst - value)
    return gain
