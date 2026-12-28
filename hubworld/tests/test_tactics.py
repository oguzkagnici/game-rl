"""Regression tests for the tactical curriculum."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tactics import E, puzzle, signals, ACTION


class TacticalTests(unittest.TestCase):
    def test_verified_examples(self):
        rng = np.random.default_rng(343)
        pool, fork = E.Pool(1), E.Pool(1)
        for mode, feature in (
            ("grid", "grid"),
            ("known_top", "network"),
            ("known_archives", "archives"),
            ("barrier", "grid"),
            ("block", "block"),
        ):
            for _ in range(50):
                line = puzzle(pool, fork, rng, E.DECKS, mode)
                if line:
                    break
            self.assertTrue(line, mode)
            idx, val, _, target = line[0]
            self.assertIn((target, feature), list(signals(idx, val)))
            self.assertEqual(pool.info(0)["winner"], pool.view(0)["first"])
            if mode == "block":
                self.assertNotEqual(fork.info(0)["winner"], pool.info(0)["winner"])
            for ids, values, legal, chosen in line:
                self.assertTrue(legal[chosen])
                stripped = np.where(ids < E.NXP, ids, 0)
                self.assertEqual(list(signals(ids, values)), list(signals(stripped, values)))

    def test_unseen_top(self):
        p = E.Pool(1)
        p.reset(0, E.DECKS[0], E.DECKS[1], 0, 61)
        p.step(0, E.A_PASS)
        p.step(0, E.A_PASS)
        p.setv(0, 0, acted=1, shards=9)
        p.put(0, 1, 15, "top")
        p.step(0, E.A_PASS)
        self.assertEqual(p.info(0)["kind"], ACTION)
        self.assertEqual(list(signals(*p.features(0))), [])
        p.put(0, 1, 15, "known_top")
        self.assertEqual(list(signals(*p.features(0))), [(E.A_DELVE + 2, "network")])

    def test_score_setup(self):
        p = E.Pool(1)
        p.reset(0, E.DECKS[0], E.DECKS[1], 0, 61)
        p.put(0, 0, 9, "secured")
        p.put(0, 0, 10, "secured")
        self.assertEqual(len(p.view(0)["players"][1]["score"]), 2)
        self.assertEqual(p.info(0)["check"], 0)
        with self.assertRaises(AssertionError):
            p.put(0, 0, 11, "secured")


if __name__ == "__main__":
    unittest.main()
