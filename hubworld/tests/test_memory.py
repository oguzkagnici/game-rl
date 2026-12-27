"""From hubworld: python tests/test_memory.py"""
import os
import sys
import tempfile
import unittest
import torch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import model
from hub.engine import NC, NXP
from paired import compare
from hub.engine import DECKS


class TestMemory(unittest.TestCase):
    def test_legacy(self):
        net = model.HubNet(dim=32, blocks=1, oracle=True, slots=True)
        state = net.state_dict()
        old = NXP - 3 * NC
        state["table.weight"] = state["table.weight"][:old].clone()
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "old.pt")
            torch.save(dict(dim=32, blocks=1, oracle=True, slots=True, state=state), path)
            loaded, ck = model.load(path)
        self.assertTrue(ck["_legacy_inputs"])
        torch.testing.assert_close(loaded.table.weight[:old], state["table.weight"])
        self.assertEqual(int(loaded.table.weight[old:].count_nonzero()), 0)
        with torch.no_grad():
            ids = torch.tensor([[1, old + 12, NXP + 14]])
            weights = torch.ones_like(ids, dtype=torch.float32)
            expected = loaded(ids, weights)[0]
            ids[0, 1:] = torch.tensor([NXP - 1, NXP + 15])
            torch.testing.assert_close(loaded(ids, weights)[0], expected)
            loaded.table.weight[old + 12, 0] = 5
            ids[0, 1] = old + 12
            self.assertFalse(torch.allclose(loaded(ids, weights)[0], expected))

    def test_paired(self):
        player = {"kind": "random"}
        self.assertTrue((compare(player, player, DECKS, 8, 43) == .5).all())


if __name__ == "__main__":
    unittest.main()
