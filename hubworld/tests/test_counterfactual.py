"""Run from hubworld with python tests/test_counterfactual.py."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from counterfactual import FAMILIES, WINDOW, adjust, families
from hub.engine import A_COLLECT, A_FORGE, DECKS, NA, Pool, _xg


class CounterfactualTests(unittest.TestCase):
    def test_copy(self):
        source, forks = Pool(1), Pool(2)
        source.reset(0, DECKS[0], DECKS[1], 1, 199)
        original = source.view(0)
        for j in range(2):
            forks.copy_game(j, source, 0)
        rng = np.random.default_rng(67)
        for _ in range(500):
            self.assertEqual(forks.view(0), forks.view(1))
            np.testing.assert_array_equal(forks.legal(0), forks.legal(1))
            action = rng.choice(np.flatnonzero(forks.legal(0)))
            result = forks.step(0, action)
            self.assertEqual(result, forks.step(1, action))
            if result >= 0:
                break
        self.assertEqual(original, source.view(0))
        with self.assertRaises(IndexError):
            forks.copy_game(2, source, 0)

    def test_scope_and_slots(self):
        idx = np.array([[WINDOW, _xg+4, _xg+7, _xg+12],
                        [WINDOW, _xg+5, _xg+7, _xg+12],
                        [WINDOW+1, _xg+4, _xg+7, _xg+12],
                        [WINDOW, _xg+4, _xg+9, _xg+10]])
        tags = families(idx)
        self.assertEqual(FAMILIES[tags[0, A_FORGE + 5]], "forge_here")
        self.assertEqual(FAMILIES[tags[0, A_COLLECT + 5]], "collect_here")
        self.assertEqual(FAMILIES[tags[3, A_COLLECT + 9]], "collect_seeker")
        bias = dict.fromkeys(FAMILIES, 0.)
        bias["forge_here"] = 1.
        actual = adjust(idx, np.zeros((4, NA)), bias)
        self.assertEqual(actual[0, A_FORGE + 5], 1.)
        self.assertEqual(np.count_nonzero(actual), 1)


if __name__ == "__main__":
    unittest.main()
