import tempfile
import unittest
from pathlib import Path

import torch
import fixture
from train import Agent, advantages, evaluate, inputs, train


class Tests(unittest.TestCase):
    def test_bid_is_private(self):
        a, b = (fixture.Game(1, 0, True) for _ in range(2))
        a.step(0)
        b.step(4)
        self.assertEqual(a.observation(), b.observation())
        a.step(1)
        self.assertEqual(a.player, 1)

    def test_mask(self):
        net = Agent(fixture)
        for expanded in (False, True):
            game = fixture.Game(3, 0, expanded)
            obs, mask = inputs(game, fixture)
            self.assertEqual(int(mask.sum()), 5 if expanded else 3)
            logits, _ = net(obs, mask)
            self.assertEqual(float(logits.detach().softmax(0)[~mask].sum()), 0)

    def test_own_perspective(self):
        trajectory = [(None, None, 0, 0.0, 0.4), (None, None, 1, 0.0, -0.2)]
        for row in advantages(trajectory, -1.0, lam=1.0):
            self.assertAlmostEqual(row[-1], -1.0)

    def test_seat_swap(self):
        net = Agent(fixture)
        self.assertEqual(evaluate(fixture, net, net, 8, True)["score"], 0.5)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root) / "a.pt", Path(root) / "b.pt"
            train(fixture, a, 7, 8, 77, 2)
            train(fixture, b, 5, 8, 77, 2)
            train(fixture, b, 2, 8, 77, 2)
            original, resumed = (torch.load(f, weights_only=True) for f in (a, b))
            for key, value in original["state"].items():
                self.assertTrue(torch.equal(value, resumed["state"][key]))
            with self.assertRaises(ValueError):
                train(fixture, b, 2, 8, 78, 2)


if __name__ == "__main__":
    torch.set_num_threads(1)
    unittest.main()
