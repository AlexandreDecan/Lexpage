from django.test import SimpleTestCase

from aldp import scoring
from aldp.counting import normalize
from aldp.scoring import Standing


class ScoringTests(SimpleTestCase):
    def test_round_points(self):
        questions = [
            [(["ann", "bob", "cid"], False), (["dan"], False)],
            [(["ann", "bob"], False), (["cid", "dan"], True)],
        ]
        self.assertEqual(scoring.round_points(questions), {"ann": 5, "bob": 5, "cid": 3, "dan": 1})

    def test_player_with_only_discarded_answers_has_no_point(self):
        self.assertEqual(scoring.round_points([[(["ann"], True)]]), {"ann": 0})

    def test_absent_points(self):
        self.assertEqual(scoring.absent_points({"ann": 9, "bob": 4}), 3)
        self.assertEqual(scoring.absent_points({"ann": 9, "bob": 0}), 0)
        self.assertEqual(scoring.absent_points({}), 0)

    def test_rank_skips_places_after_a_tie(self):
        self.assertEqual(scoring.rank({"a": 5, "b": 9, "c": 9, "d": 1}), {"b": 1, "c": 1, "a": 3, "d": 4})

    def test_standings_with_a_late_player(self):
        # Cid only plays the second round: he has 1 point less than the worst score of the first one
        first, second = scoring.standings([{"ann": 6, "bob": 3}, {"ann": 2, "cid": 9}], ["ann", "bob", "cid"])
        self.assertEqual(
            first, {"ann": Standing(6, 6, 1, True), "bob": Standing(3, 3, 2, True), "cid": Standing(2, 2, 3, False)}
        )
        self.assertEqual(
            second, {"ann": Standing(2, 8, 2, True), "bob": Standing(1, 4, 3, False), "cid": Standing(9, 11, 1, True)}
        )

    def test_standings_when_nobody_played(self):
        self.assertEqual(
            scoring.standings([{}], ["ann", "bob"]),
            [{"ann": Standing(0, 0, 1, False), "bob": Standing(0, 0, 1, False)}],
        )

    def test_leaders(self):
        self.assertEqual(scoring.leaders({"ann": 3, "bob": 5, "cid": 5}), ["bob", "cid"])
        self.assertEqual(scoring.leaders({"ann": 0}), [])
        self.assertEqual(scoring.leaders({}), [])

    def test_best_climb(self):
        self.assertEqual(scoring.best_climb([12, 8, 4]), 8)
        self.assertEqual(scoring.best_climb([12, 3, 8]), 9)
        self.assertEqual(scoring.best_climb([1, 5, 9]), 0)
        self.assertEqual(scoring.best_climb([]), 0)

    def test_normalize(self):
        for text in ("Épinards", "epinards", "ÉPINARDS ", "épi nards"):
            self.assertEqual(normalize(text), "epinards")
        self.assertEqual(normalize("L’œuf"), normalize("l'œuf"))
        self.assertNotEqual(normalize("Les épinards"), normalize("Épinards"))
